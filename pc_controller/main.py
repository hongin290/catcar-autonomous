"""
CatCar Autonomous & T98 Controller (macOS + Windows)

Features:
  - Connects to ESP32-CAM Wi-Fi AP (192.168.4.1) for live camera stream + UDP control/telemetry
    (or optional NRF24L01 T98_TX USB Serial transport via --transport serial)
  - Reads Thrustmaster T98 Racing Wheel (14-byte WCL-INU packet protocol)
  - Autonomous Mode toggled STRICTLY by the configured T98 wheel button (default: Button 3)
  - Color-agnostic printed speed card recognition -> changes car speed smoothly
  - Real-time YOLO + visual clearance + Nano ultrasonic obstacle avoidance
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, Optional

import cv2
import numpy as np

from camera_stream import CameraStream
from obstacle_avoidance import AvoidanceDecision, ObstacleAvoidancePlanner
from protocol import (
    AUTO_MODE_MASK,
    AUTO_REV_MASK,
    T98_BUTTONS_MASK,
    ControlPacket,
    NanoTelemetry,
    percent_to_uint16,
    steer_norm_to_uint16,
)
from sign_reader import SignState, SpeedSignReader
from transport import BaseTransport, Esp32UdpTransport, SerialTxTransport
from wheel_input import T98WheelReader, WheelState, run_calibration_wizard


def load_config(path: Path) -> Dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def draw_hud(
    frame: Optional[np.ndarray],
    auto_mode: bool,
    auto_button: int,
    wheel: WheelState,
    telem: NanoTelemetry,
    sign_state: SignState,
    decision: Optional[AvoidanceDecision],
    cam: CameraStream,
    transport: BaseTransport,
    flash_on: bool,
) -> np.ndarray:
    if frame is None:
        canvas = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(canvas, "Waiting for ESP32-CAM Video...", (115, 225), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (200, 200, 200), 2)
        cv2.putText(canvas, cam.status, (115, 265), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 180, 255), 1)
    else:
        canvas = frame.copy()

    h, w = canvas.shape[:2]

    # 1. Draw YOLO obstacle boxes
    if decision is not None:
        for ob in decision.obstacles:
            x1, y1, x2, y2 = ob.bbox
            color = (0, 60, 255) if ob.danger >= 0.70 else (0, 190, 255)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            txt = f"{ob.label} {ob.confidence:.2f} (D:{ob.danger:.2f})"
            cv2.putText(canvas, txt, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.48, color, 2)

        # Draw 5-sector visual clearance bar near bottom
        bar_y1, bar_y2 = h - 46, h - 32
        sec_w = w // 5
        for i, risk in enumerate(decision.sector_risks):
            sx1 = i * sec_w + 2
            sx2 = (w - 2) if i == 4 else ((i + 1) * sec_w - 2)
            # Green (clear) -> Yellow -> Red (blocked)
            r = int(min(255, risk * 2 * 255))
            g = int(min(255, (1.0 - risk) * 2 * 255))
            cv2.rectangle(canvas, (sx1, bar_y1), (sx2, bar_y2), (30, g, r), -1)
            cv2.rectangle(canvas, (sx1, bar_y1), (sx2, bar_y2), (220, 220, 220), 1)

        # Steering arrow in autonomous mode
        if auto_mode:
            cx, cy = w // 2, h - 58
            dx = int(decision.steer_norm * 120)
            dy = 55 if decision.reverse else -65
            arrow_color = (0, 120, 255) if decision.reverse else (0, 255, 120)
            cv2.arrowedLine(canvas, (cx, cy), (cx + dx, cy + dy), arrow_color, 4, tipLength=0.35)

    # 2. Draw detected speed sign boxes
    for sd in sign_state.detections:
        x1, y1, x2, y2 = sd.bbox
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (255, 220, 0), 3)
        cv2.putText(
            canvas,
            f"SIGN: {sd.speed} ({sd.confidence:.2f})",
            (x1, max(20, y1 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 220, 0),
            2,
        )

    # 3. Top status banner
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (w, 72), (18, 20, 26), -1)
    cv2.rectangle(overlay, (0, h - 28), (w, h), (18, 20, 26), -1)
    cv2.addWeighted(overlay, 0.72, canvas, 0.28, 0, canvas)

    mode_color = (0, 230, 110) if auto_mode else (255, 180, 60)
    mode_label = f"AUTO MODE  [T98 Btn {auto_button}]" if auto_mode else f"MANUAL MODE [T98 Btn {auto_button} -> AUTO]"
    cv2.putText(canvas, mode_label, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62, mode_color, 2)

    sign_txt = (
        f"SIGN: {sign_state.active_speed} -> {sign_state.target_percent:.0f}%"
        if sign_state.active_speed is not None
        else f"SIGN: -- (Default {sign_state.target_percent:.0f}%)"
    )
    cv2.putText(canvas, sign_txt, (w - 265, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 235, 100), 2)

    # Line 2: Ultrasonic + Nano + Avoidance State
    front_s = f"{telem.front_cm}cm" if telem.front_cm >= 0 else "---"
    rear_s = f"{telem.rear_cm}cm" if telem.rear_cm >= 0 else "---"
    nav_s = decision.state if (auto_mode and decision is not None) else ("READY" if telem.ready else "WAIT")
    info_line = f"F:{front_s}  R:{rear_s}  OUT:{telem.output_percent:+d}%  STATE:{nav_s}  OCR:{sign_state.backend_name}"
    cv2.putText(canvas, info_line, (12, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (230, 230, 230), 1)

    # Line 3: T98 Wheel + Transport
    btn_str = ",".join(str(b) for b in wheel.pressed_list) if wheel.pressed_list else "-"
    wheel_s = f"T98: {'OK' if wheel.connected else 'NONE'} Btn:[{btn_str}] | {transport.status_text}"
    cv2.putText(canvas, wheel_s, (12, 66), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (175, 205, 255), 1)

    # Bottom footer
    footer = f"{cam.status} | [L] Flash:{'ON' if flash_on else 'OFF'} | [R] Reset Sign | [Q] Quit"
    cv2.putText(canvas, footer, (12, h - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 200, 200), 1)

    return canvas


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="CatCar Autonomous & T98 Controller (macOS + Windows)")
    parser.add_argument("--config", type=Path, default=base_dir / "config.json", help="Path to config.json")
    parser.add_argument("--calibrate", action="store_true", help="Run interactive T98 wheel calibration wizard")
    parser.add_argument("--source", type=str, default=None, help="Override camera stream URL or webcam index (e.g. 0)")
    parser.add_argument("--transport", choices=["esp32_udp", "serial"], default=None, help="Override transport mode")
    parser.add_argument("--serial-port", type=str, default=None, help="Serial port for NRF24L01 T98_TX mode")
    parser.add_argument("--auto-button", type=int, default=None, help="Override T98 button number for Auto toggle")
    parser.add_argument("--no-gui", action="store_true", help="Run headless without OpenCV window")
    args = parser.parse_args()

    if args.calibrate:
        run_calibration_wizard(args.config)
        return 0

    cfg = load_config(args.config)
    if args.auto_button is not None:
        cfg["wheel"]["auto_button"] = int(args.auto_button)

    # 1. Initialize T98 Racing Wheel
    wheel_reader = T98WheelReader(cfg["wheel"])
    auto_button = wheel_reader.auto_button
    brake_override_th = int(cfg["wheel"].get("brake_override_threshold", 6000))

    # 2. Initialize Transport (ESP32 Wi-Fi UDP default, or NRF24L01 Serial TX)
    t_mode = args.transport or cfg["transport"].get("mode", "esp32_udp")
    if t_mode == "serial":
        transport: BaseTransport = SerialTxTransport(
            port=args.serial_port or cfg["transport"].get("serial_port", ""),
            baud=int(cfg["transport"].get("serial_baud", 115200)),
        )
    else:
        esp_cfg = cfg["esp32"]
        transport = Esp32UdpTransport(
            ip=esp_cfg.get("ip", "192.168.4.1"),
            port=int(esp_cfg.get("udp_port", 4210)),
            control_base_url=esp_cfg.get("control_base_url", "http://192.168.4.1"),
        )
    transport.start()

    # 3. Initialize ESP32-CAM Stream, Sign Reader, and Obstacle Avoidance Planner
    cam_src = args.source if args.source is not None else cfg["esp32"].get("stream_url", "http://192.168.4.1:81/stream")
    cam = CameraStream(
        source=cam_src,
        flip_vertical=bool(cfg["camera"].get("flip_vertical", False)),
        flip_horizontal=bool(cfg["camera"].get("flip_horizontal", False)),
        reconnect_delay=float(cfg["camera"].get("reconnect_delay_sec", 1.5)),
    )
    cam.start()

    sign_reader = SpeedSignReader(cfg["sign_reader"])
    sign_reader.start()

    planner = ObstacleAvoidancePlanner(cfg["obstacle_avoidance"])
    planner.start()

    send_hz = max(20, min(100, int(cfg["esp32"].get("send_hz", 50))))
    send_period = 1.0 / float(send_hz)
    last_send = 0.0
    last_submitted_fid = -1

    auto_mode = False
    flash_on = False

    print("============================================================")
    print("  CatCar Autonomous & T98 Controller Started")
    print(f"  Transport   : {t_mode} ({transport.status_text})")
    print(f"  Camera      : {cam_src}")
    print(f"  OCR Backend : {sign_reader.get_state().backend_name}")
    print(f"  Auto Toggle : T98 Wheel Button {auto_button} ONLY")
    print("============================================================")

    try:
        while True:
            now = time.time()
            wheel = wheel_reader.poll()
            telem = transport.get_telemetry()

            # STRICTLY toggle Autonomous Mode ONLY via the configured T98 wheel button
            if wheel.auto_toggle_edge:
                auto_mode = not auto_mode
                planner.reset()
                print(f"[MODE] T98 Button {auto_button} pressed -> {'AUTO ON' if auto_mode else 'MANUAL'}")

            frame, fid, _ = cam.get_latest()
            if frame is not None and fid != last_submitted_fid:
                last_submitted_fid = fid
                sign_reader.submit_frame(frame)
                planner.submit_frame(frame)

            sign_state = sign_reader.get_state()
            decision: Optional[AvoidanceDecision] = None

            if auto_mode:
                sign_bboxes = [sd.bbox for sd in sign_state.detections]
                decision = planner.plan(
                    target_speed_percent=sign_state.target_percent,
                    front_cm=telem.front_cm,
                    rear_cm=telem.rear_cm,
                    sign_boxes=sign_bboxes,
                )

            # Send 14-byte T98 packet at fixed rate (50 Hz default)
            if now - last_send >= send_period:
                last_send = now
                if auto_mode and decision is not None:
                    # Physical T98 brake pedal always acts as an immediate safety brake override
                    manual_brake = wheel.connected and (wheel.brake > brake_override_th)
                    if manual_brake or decision.brake:
                        brake_val = 65535
                        accel_val = 0
                    else:
                        brake_val = 0
                        accel_val = percent_to_uint16(decision.throttle_percent)

                    # Preserve horn button (10) & set AUTO bits
                    btn_mask = (wheel.buttons & T98_BUTTONS_MASK) | AUTO_MODE_MASK
                    if decision.reverse and not manual_brake:
                        btn_mask |= AUTO_REV_MASK

                    pov_val = int(sign_state.active_speed) if sign_state.active_speed is not None else 0xFFFF
                    pkt = ControlPacket(
                        steer=steer_norm_to_uint16(decision.steer_norm),
                        brake=brake_val,
                        accel=accel_val,
                        buttons=btn_mask,
                        pov=pov_val,
                    )
                else:
                    # Pure manual pass-through (exact T98 values)
                    pkt = ControlPacket(
                        steer=wheel.steer,
                        brake=wheel.brake,
                        accel=wheel.accel,
                        buttons=wheel.buttons & T98_BUTTONS_MASK,
                        pov=wheel.pov,
                    )
                transport.send(pkt)

            if not args.no_gui:
                hud = draw_hud(
                    frame=frame,
                    auto_mode=auto_mode,
                    auto_button=auto_button,
                    wheel=wheel,
                    telem=telem,
                    sign_state=sign_state,
                    decision=decision,
                    cam=cam,
                    transport=transport,
                    flash_on=flash_on,
                )
                cv2.imshow("CatCar Autonomous Controller", hud)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                elif key == ord("r"):
                    sign_reader.reset_active_speed()
                    print("[SIGN] Reset active speed sign to default.")
                elif key == ord("l") and isinstance(transport, Esp32UdpTransport):
                    flash_on = not flash_on
                    transport.set_flash_led(flash_on)
            else:
                time.sleep(0.005)

    except KeyboardInterrupt:
        pass
    finally:
        # Send neutral stop packets before exiting
        neutral_pkt = ControlPacket(steer=32768, brake=65535, accel=0, buttons=0, pov=0xFFFF)
        for _ in range(3):
            transport.send(neutral_pkt)
            time.sleep(0.02)
        planner.stop()
        sign_reader.stop()
        cam.stop()
        transport.stop()
        wheel_reader.close()
        if not args.no_gui:
            cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    sys.exit(main())
