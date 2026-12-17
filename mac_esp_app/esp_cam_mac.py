"""
CatCar ESP32-CAM Mac App (macOS Only)

ESP32-CAM에 아두이노 나노가 연결되어 있을 때와 없을 때(전원만 단독 연결) 모두
자율주행 기능이 자동으로 작동하는 맥용 통합 앱입니다.

동작 방식:
  - 아두이노 미연결 (ESP32 전원만 연결):
      -> 'STANDALONE (SIM)' 모드로 자동 표시
      -> 카메라 영상 수신 + 표지판 숫자 인식 + YOLO/5분할 장애물 회피 시뮬레이션 실시간 표시
  - 아두이노 연결됨 (J14 <-> J14-B 연결):
      -> 나노 텔레메트리 수신 시 자동으로 'NANO LIVE' 모드로 전환
      -> 50Hz로 14바이트 제어 패킷을 Wi-Fi UDP -> ESP32 -> 나노로 실시간 전송
      -> 나노 앞/뒤 초음파 거리(frontCm/rearCm)를 YOLO 장애물 회피에 자동 융합
      -> AUTO OFF 시 안전 중립(또는 T98 핸들 수동 주행), AUTO ON 시 실제 차체 자율주행!
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

APP_DIR = Path(__file__).resolve().parent
PC_DIR = APP_DIR.parent / "pc_controller"
if str(PC_DIR) not in sys.path:
    sys.path.insert(0, str(PC_DIR))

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
from transport import Esp32UdpTransport
from wheel_input import T98WheelReader, WheelState


@dataclass
class UiButton:
    key: str
    label: str
    rect: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    active: bool = False
    accent: Tuple[int, int, int] = (50, 180, 90)


def build_toolbar(width: int, height: int, flags: dict) -> List[UiButton]:
    specs = [
        ("auto", "AUTO", flags["auto"], (40, 200, 90)),
        ("sign", "SIGN", flags["sign"], (240, 190, 40)),
        ("yolo", "YOLO", flags["yolo"], (60, 150, 255)),
        ("led", "LED", flags["led"], (80, 210, 255)),
        ("flip", "FLIP", flags["flip"], (190, 120, 255)),
        ("reset", "RESET", False, (150, 150, 150)),
        ("snap", "SNAP", False, (150, 150, 150)),
        ("quit", "QUIT", False, (70, 70, 220)),
    ]
    n = len(specs)
    pad = 6
    btn_h = 34
    y2 = height - 8
    y1 = y2 - btn_h
    total_pad = pad * (n + 1)
    btn_w = max(56, (width - total_pad) // n)

    buttons: List[UiButton] = []
    for i, (key, label, active, accent) in enumerate(specs):
        x1 = pad + i * (btn_w + pad)
        x2 = min(width - pad, x1 + btn_w)
        buttons.append(UiButton(key=key, label=label, rect=(x1, y1, x2, y2), active=active, accent=accent))
    return buttons


def draw_app_ui(
    frame: Optional[np.ndarray],
    cam: CameraStream,
    sign_state: SignState,
    decision: Optional[AvoidanceDecision],
    telem: NanoTelemetry,
    nano_online: bool,
    wheel: WheelState,
    flags: dict,
    toast: str,
) -> Tuple[np.ndarray, List[UiButton]]:
    if frame is None:
        base = np.full((480, 640, 3), (24, 26, 32), dtype=np.uint8)
        cv2.putText(base, "ESP32-CAM Wi-Fi Waiting...", (145, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (235, 235, 235), 2)
        cv2.putText(base, "1. Connect MacBook Wi-Fi: CatCar-ESP32 (pw: catcar1234)", (60, 244), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (160, 210, 255), 1)
        cv2.putText(base, f"2. Stream: {cam.source} ({cam.status})", (60, 272), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (180, 180, 180), 1)
    else:
        base = cv2.resize(frame, (640, 480)) if (frame.shape[1], frame.shape[0]) != (640, 480) else frame.copy()

    W, H_TOP, H_VID, H_BOT = 640, 74, 480, 54
    canvas = np.full((H_TOP + H_VID + H_BOT, W, 3), (20, 22, 28), dtype=np.uint8)

    sx = W / float(frame.shape[1]) if frame is not None else 1.0
    sy = H_VID / float(frame.shape[0]) if frame is not None else 1.0

    # 1. YOLO obstacle boxes + 5-sector clearance bar + steering vector
    if flags["yolo"] and decision is not None:
        for ob in decision.obstacles:
            x1, y1, x2, y2 = (
                int(ob.bbox[0] * sx),
                int(ob.bbox[1] * sy),
                int(ob.bbox[2] * sx),
                int(ob.bbox[3] * sy),
            )
            col = (0, 65, 255) if ob.danger >= 0.70 else (0, 195, 255)
            cv2.rectangle(base, (x1, y1), (x2, y2), col, 2)
            cv2.putText(base, f"{ob.label} {ob.confidence:.2f}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2)

        bar_y1, bar_y2 = H_VID - 16, H_VID - 4
        sec_w = W // 5
        for i, risk in enumerate(decision.sector_risks):
            bx1 = i * sec_w + 3
            bx2 = (W - 3) if i == 4 else ((i + 1) * sec_w - 3)
            r = int(min(255, risk * 2 * 255))
            g = int(min(255, (1.0 - risk) * 2 * 255))
            cv2.rectangle(base, (bx1, bar_y1), (bx2, bar_y2), (30, g, r), -1)
            cv2.rectangle(base, (bx1, bar_y1), (bx2, bar_y2), (220, 220, 220), 1)

    if flags["auto"] and decision is not None:
        cx, cy = W // 2, H_VID - 28
        dx = int(decision.steer_norm * 130)
        dy = 45 if decision.reverse else -70
        acol = (0, 120, 255) if decision.reverse else (40, 240, 120)
        cv2.arrowedLine(base, (cx, cy), (cx + dx, cy + dy), acol, 4, tipLength=0.35)
        tag = "DRIVE" if nano_online else "SIM"
        cv2.putText(
            base,
            f"[{tag}] {decision.state}  CMD:{decision.throttle_percent:.0f}%",
            (14, H_VID - 26),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.58,
            acol,
            2,
        )

    # 2. Speed sign boxes
    if flags["sign"]:
        for sd in sign_state.detections:
            x1, y1, x2, y2 = (
                int(sd.bbox[0] * sx),
                int(sd.bbox[1] * sy),
                int(sd.bbox[2] * sx),
                int(sd.bbox[3] * sy),
            )
            cv2.rectangle(base, (x1, y1), (x2, y2), (255, 220, 0), 3)
            cv2.putText(base, f"SPEED {sd.speed}", (x1, max(22, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.70, (255, 220, 0), 2)

    if toast:
        cv2.rectangle(base, (12, 10), (W - 12, 38), (20, 20, 20), -1)
        cv2.putText(base, toast, (22, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (120, 255, 160), 1)

    canvas[H_TOP : H_TOP + H_VID, :] = base

    # 3. Header (3 compact lines)
    if flags["auto"]:
        mode_col = (60, 235, 120)
        mode_txt = "AUTO ON  [NANO LIVE]" if nano_online else "AUTO ON  [ESP32 SIM]"
    else:
        mode_col = (240, 190, 70)
        mode_txt = "MANUAL   [NANO LIVE]" if nano_online else "MONITOR  [ESP32 ONLY]"
    cv2.putText(canvas, mode_txt, (12, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.60, mode_col, 2)

    sign_txt = (
        f"SIGN: {sign_state.active_speed} -> {sign_state.target_percent:.0f}%"
        if sign_state.active_speed is not None
        else f"SIGN: -- ({sign_state.target_percent:.0f}%)"
    )
    cv2.putText(canvas, sign_txt, (W - 220, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 230, 90), 2)

    if nano_online:
        f_s = f"{telem.front_cm}cm" if telem.front_cm >= 0 else "---"
        r_s = f"{telem.rear_cm}cm" if telem.rear_cm >= 0 else "---"
        rdy = "READY" if telem.ready else "INIT"
        blk = " BLOCKED!" if telem.blocked else ""
        line2 = f"NANO: {rdy} | F:{f_s} R:{r_s} | OUT:{telem.output_percent:+d}%{blk}"
        l2_col = (90, 240, 170) if not telem.blocked else (80, 90, 255)
    else:
        line2 = "NANO: Not connected (ESP32 standalone — Auto runs in Vision SIM mode)"
        l2_col = (185, 200, 220)
    cv2.putText(canvas, line2, (12, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.43, l2_col, 1)

    t98_s = f"T98:OK(Btn{wheel.pressed_list})" if wheel.connected else "T98:None"
    line3 = f"{cam.status}  |  OCR:{sign_state.backend_name}  |  {t98_s}"
    cv2.putText(canvas, line3, (12, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (160, 185, 215), 1)

    # 4. Bottom clickable toolbar
    buttons = build_toolbar(W, canvas.shape[0], flags)
    for b in buttons:
        x1, y1, x2, y2 = b.rect
        bg = b.accent if b.active else (46, 50, 62)
        fg = (15, 15, 15) if b.active else (235, 235, 235)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), bg, -1)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (110, 118, 135), 1)
        (tw, th), _ = cv2.getTextSize(b.label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 2)
        tx = x1 + (x2 - x1 - tw) // 2
        ty = y1 + (y2 - y1 + th) // 2
        cv2.putText(canvas, b.label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.48, fg, 2)

    return canvas, buttons


def main() -> int:
    parser = argparse.ArgumentParser(description="CatCar ESP32-CAM Mac App (Standalone + Nano Auto)")
    parser.add_argument("--stream", type=str, default="http://192.168.4.1:81/stream", help="ESP32-CAM MJPEG URL or webcam index (0)")
    parser.add_argument("--esp-ip", type=str, default="192.168.4.1", help="ESP32-CAM IP address")
    parser.add_argument("--udp-port", type=int, default=4210, help="ESP32-CAM UDP control port")
    args = parser.parse_args()

    with open(PC_DIR / "config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    # 1. Start Wi-Fi UDP bridge (works seamlessly whether Nano is connected or not)
    transport = Esp32UdpTransport(
        ip=args.esp_ip,
        port=args.udp_port,
        control_base_url=f"http://{args.esp_ip}",
    )
    transport.start()

    # 2. Optional T98 wheel reader (if plugged in, supports manual drive & T98 Auto button too)
    wheel_reader = T98WheelReader(cfg["wheel"])
    brake_override_th = int(cfg["wheel"].get("brake_override_threshold", 6000))

    # 3. Start camera, sign OCR, and YOLO obstacle avoidance
    cam = CameraStream(source=args.stream, reconnect_delay=1.2)
    cam.start()

    sign_reader = SpeedSignReader(cfg["sign_reader"])
    sign_reader.start()

    planner = ObstacleAvoidancePlanner(cfg["obstacle_avoidance"])
    planner.start()

    flags = {
        "auto": False,  # Safe default: starts OFF so Nano initializes READY; click AUTO or press T98 button to engage
        "sign": True,
        "yolo": True,
        "led": False,
        "flip": False,
    }

    win_name = "CatCar ESP32-CAM (Mac)"
    cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(win_name, 760, 720)

    clicked_action = {"key": None}
    current_buttons: List[UiButton] = []

    def on_mouse(event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN:
            for b in current_buttons:
                x1, y1, x2, y2 = b.rect
                if x1 <= x <= x2 and y1 <= y <= y2:
                    clicked_action["key"] = b.key
                    break

    cv2.setMouseCallback(win_name, on_mouse)

    toast_msg = ""
    toast_until = 0.0
    last_fid = -1
    last_send = 0.0
    send_period = 1.0 / float(max(20, min(100, int(cfg["esp32"].get("send_hz", 50)))))
    snap_dir = APP_DIR / "snapshots"

    def show_toast(msg: str, sec: float = 2.0):
        nonlocal toast_msg, toast_until
        toast_msg = msg
        toast_until = time.time() + sec

    try:
        while True:
            now = time.time()
            wheel = wheel_reader.poll()
            telem = transport.get_telemetry()
            nano_online = (telem.timestamp > 0.0) and ((now - telem.timestamp) < 1.2)

            # T98 wheel Auto button also toggles AUTO ON/OFF
            if wheel.auto_toggle_edge:
                flags["auto"] = not flags["auto"]
                planner.reset()
                show_toast(f"T98 AUTO: {'ON' if flags['auto'] else 'OFF'}")

            frame, fid, _ = cam.get_latest()
            if frame is not None and fid != last_fid:
                last_fid = fid
                if flags["sign"]:
                    sign_reader.submit_frame(frame)
                if flags["yolo"]:
                    planner.submit_frame(frame)

            sign_state = sign_reader.get_state()
            decision: Optional[AvoidanceDecision] = None

            if flags["yolo"] or flags["auto"]:
                sign_boxes = [sd.bbox for sd in sign_state.detections] if flags["sign"] else []
                front_cm = telem.front_cm if nano_online else -1
                rear_cm = telem.rear_cm if nano_online else -1
                decision = planner.plan(
                    target_speed_percent=sign_state.target_percent,
                    front_cm=front_cm,
                    rear_cm=rear_cm,
                    sign_boxes=sign_boxes,
                )

            # Send 14-byte control packets at 50 Hz over UDP -> ESP32 -> Nano
            # (Harmless when Nano is disconnected; drives car immediately when Nano is connected)
            if now - last_send >= send_period:
                last_send = now
                if flags["auto"] and decision is not None:
                    # Wait for Nano READY handshake first if Nano is online and not yet ready
                    if nano_online and not telem.ready:
                        pkt = ControlPacket(steer=32768, brake=0, accel=0, buttons=0, pov=0xFFFF)
                    else:
                        manual_brake = wheel.connected and (wheel.brake > brake_override_th)
                        if manual_brake or decision.brake:
                            brake_val = 65535
                            accel_val = 0
                        else:
                            brake_val = 0
                            accel_val = percent_to_uint16(decision.throttle_percent)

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
                elif wheel.connected:
                    # Manual T98 pass-through
                    pkt = ControlPacket(
                        steer=wheel.steer,
                        brake=wheel.brake,
                        accel=wheel.accel,
                        buttons=wheel.buttons & T98_BUTTONS_MASK,
                        pov=wheel.pov,
                    )
                else:
                    # Safe neutral keep-alive so Nano finishes RELEASE PEDALS -> READY automatically
                    pkt = ControlPacket(steer=32768, brake=0, accel=0, buttons=0, pov=0xFFFF)

                transport.send(pkt)

            active_toast = toast_msg if now < toast_until else ""
            ui_img, current_buttons = draw_app_ui(
                frame=frame,
                cam=cam,
                sign_state=sign_state,
                decision=decision,
                telem=telem,
                nano_online=nano_online,
                wheel=wheel,
                flags=flags,
                toast=active_toast,
            )
            cv2.imshow(win_name, ui_img)

            action = clicked_action["key"]
            clicked_action["key"] = None

            k = cv2.waitKey(16) & 0xFF
            if k in (ord("q"), 27):
                action = "quit"
            elif k in (ord("a"), ord(" ")):
                action = "auto"
            elif k == ord("l"):
                action = "led"
            elif k == ord("r"):
                action = "reset"
            elif k == ord("f"):
                action = "flip"
            elif k == ord("s"):
                action = "snap"

            if action == "quit":
                break
            elif action == "auto":
                flags["auto"] = not flags["auto"]
                planner.reset()
                mode_str = "NANO LIVE DRIVE" if nano_online else "ESP32 VISION SIM"
                show_toast(f"AUTO {'ON' if flags['auto'] else 'OFF'} ({mode_str})")
            elif action == "sign":
                flags["sign"] = not flags["sign"]
                show_toast(f"SIGN OCR: {'ON' if flags['sign'] else 'OFF'}")
            elif action == "yolo":
                flags["yolo"] = not flags["yolo"]
                show_toast(f"YOLO OBSTACLE: {'ON' if flags['yolo'] else 'OFF'}")
            elif action == "led":
                flags["led"] = not flags["led"]
                ok = transport.set_flash_led(flags["led"])
                show_toast(f"ESP32 LED: {'ON' if flags['led'] else 'OFF'}" if ok else "ESP32 LED command failed")
            elif action == "flip":
                flags["flip"] = not flags["flip"]
                cam.flip_vertical = flags["flip"]
                cam.flip_horizontal = flags["flip"]
                show_toast(f"CAMERA FLIP 180: {'ON' if flags['flip'] else 'OFF'}")
            elif action == "reset":
                sign_reader.reset_active_speed()
                show_toast("Speed sign reset to default")
            elif action == "snap":
                snap_dir.mkdir(parents=True, exist_ok=True)
                out_path = snap_dir / f"catcar_{int(time.time())}.png"
                cv2.imwrite(str(out_path), ui_img)
                show_toast(f"Saved: {out_path.name}")

            if cv2.getWindowProperty(win_name, cv2.WND_PROP_VISIBLE) < 1:
                break

    except KeyboardInterrupt:
        pass
    finally:
        # Send neutral stop packets before exiting
        stop_pkt = ControlPacket(steer=32768, brake=65535, accel=0, buttons=0, pov=0xFFFF)
        for _ in range(3):
            transport.send(stop_pkt)
            time.sleep(0.02)
        planner.stop()
        sign_reader.stop()
        cam.stop()
        transport.stop()
        wheel_reader.close()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    sys.exit(main())
