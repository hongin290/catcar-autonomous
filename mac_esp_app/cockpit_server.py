"""
CatCar Automotive Digital Cockpit Backend (macOS)

Features:
  - Dual Hardware Transport: Auto Wi-Fi UDP (ESP32-CAM) <-> Direct USB Serial (Arduino Nano)
  - Native macOS IOKit HID Thrustmaster T98 Ferrari 296 GTB wheel reader (zero SDL2/pygame)
  - Keyboard Drive Mode (WASD / Arrows / Q-E gears) — drives real Nano OR virtual car!
  - Demo Mode & 2.5D Virtual ADAS Road Simulator — test everything without a physical car!
  - Live switchable camera source: ESP32-CAM Wi-Fi | MacBook Webcam (0) | Virtual Demo Road
  - Full live Settings API (GET/POST /api/settings) persisted to config.json
  - CoreAudio Sound Engine with all 13 CatCar MP3 sound effects
"""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple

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
from sign_reader import SignState, SpeedSignReader, map_speed_to_percent
from sound_engine import CatCarSoundEngine
from transport import Esp32UdpTransport
from virtual_sim import VirtualCarSimulator
from wheel_input import WheelState

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


class HybridNanoTransport:
    """Dual transport: ESP32 Wi-Fi UDP + Direct Arduino Nano USB Serial (auto / wifi / usb / virtual)."""

    def __init__(self, esp_ip: str = "192.168.4.1", udp_port: int = 4210, pref: str = "auto"):
        self.pref = pref  # auto | wifi | usb | virtual
        self.udp = Esp32UdpTransport(ip=esp_ip, port=udp_port, control_base_url=f"http://{esp_ip}")
        self._lock = threading.Lock()
        self._ser = None
        self._ser_port: str = ""
        self._ser_buf = bytearray()
        self._ser_telem = NanoTelemetry()
        self._last_scan = 0.0
        self.ser_tx_count = 0
        self.ser_rx_count = 0

    def reconfigure(self, esp_ip: str, udp_port: int, pref: str) -> None:
        self.pref = pref
        if self.udp.ip != esp_ip or self.udp.port != int(udp_port):
            self.udp.ip = esp_ip
            self.udp.port = int(udp_port)
            self.udp.control_base_url = f"http://{esp_ip}"
        if pref in ("wifi", "virtual"):
            self._close_serial()

    def start(self) -> None:
        self.udp.start()

    def stop(self) -> None:
        self._close_serial()
        self.udp.stop()

    def _close_serial(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
            self._ser_port = ""
            self._ser_buf.clear()

    @staticmethod
    def _find_nano_usb_port() -> Optional[str]:
        if not HAS_SERIAL:
            return None
        for p in serial.tools.list_ports.comports():
            vid = getattr(p, "vid", None)
            desc = (p.description or "").lower()
            if vid in (0x0403, 0x2341, 0x2A03) or "ft232" in desc or "arduino" in desc:
                return p.device
        return None

    def _ensure_serial(self, now: float) -> None:
        if self._ser is not None or now - self._last_scan < 1.5:
            return
        self._last_scan = now
        port = self._find_nano_usb_port()
        if not port:
            return
        try:
            self._ser = serial.Serial(port, 115200, timeout=0.0, write_timeout=0.05)
            self._ser_port = port
            self._ser_buf.clear()
        except Exception:
            self._ser = None
            self._ser_port = ""

    def _poll_serial_rx(self, now: float) -> None:
        if self._ser is None:
            return
        try:
            waiting = self._ser.in_waiting
            if waiting > 0:
                data = self._ser.read(min(waiting, 512))
                if data:
                    self._ser_buf.extend(data)
        except Exception:
            self._close_serial()
            return

        buf = self._ser_buf
        while len(buf) >= 10:
            if len(buf) >= 14 and buf[0] == 0xAA and buf[1] == 0x55 and buf[12] == 0x55 and buf[13] == 0xAA:
                del buf[:14]
            elif buf[0] == 0xBB and buf[1] == 0x66 and buf[8] == 0x66 and buf[9] == 0xBB:
                t = NanoTelemetry.decode(bytes(buf[:10]), timestamp=now)
                if t is not None:
                    with self._lock:
                        self._ser_telem = t
                        self.ser_rx_count += 1
                del buf[:10]
            else:
                del buf[:1]
        if len(buf) > 256:
            buf.clear()

    def send(self, packet: ControlPacket) -> bool:
        if self.pref == "virtual":
            return False
        now = time.time()
        udp_t = self.udp.get_telemetry()
        udp_online = (udp_t.timestamp > 0.0) and ((now - udp_t.timestamp) < 1.2)

        ok_udp = False
        if self.pref in ("auto", "wifi"):
            ok_udp = self.udp.send(packet)

        if self.pref == "wifi" or (self.pref == "auto" and udp_online):
            if self._ser is not None:
                self._close_serial()
            return ok_udp

        self._ensure_serial(now)
        if self._ser is not None:
            try:
                self._ser.write(packet.encode())
                self.ser_tx_count += 1
            except Exception:
                self._close_serial()
            self._poll_serial_rx(now)
        return ok_udp or (self._ser is not None)

    def get_telemetry(self) -> Tuple[NanoTelemetry, str]:
        if self.pref == "virtual":
            return NanoTelemetry(), "VIRTUAL"
        now = time.time()
        udp_t = self.udp.get_telemetry()
        if self.pref in ("auto", "wifi") and udp_t.timestamp > 0.0 and (now - udp_t.timestamp) < 1.2:
            return udp_t, "WIFI"
        with self._lock:
            st = self._ser_telem
        if self.pref in ("auto", "usb") and st.timestamp > 0.0 and (now - st.timestamp) < 1.2:
            return st, "USB"
        if self._ser is not None:
            return st, "USB_INIT"
        return NanoTelemetry(), "NONE"

    def set_flash_led(self, on: bool) -> bool:
        return self.udp.set_flash_led(on)

    def configure_camera(self, res: Optional[str] = None, quality: Optional[int] = None) -> bool:
        return self.udp.configure_camera(res=res, quality=quality)

    @property
    def tx_count(self) -> int:
        return self.udp.tx_count + self.ser_tx_count

    @property
    def rx_count(self) -> int:
        return self.udp.rx_count + self.ser_rx_count

    @property
    def usb_port(self) -> str:
        return self._ser_port


class NativeMacT98Reader:
    """Reads Thrustmaster T98 Ferrari 296 GTB directly via macOS IOKit HID helper."""

    def __init__(self, wheel_cfg: Dict, helper_bin: Path):
        self.auto_button = int(wheel_cfg.get("auto_button", 3))
        self.steer_invert = bool(wheel_cfg.get("steer_invert", False))
        self.helper_bin = helper_bin
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._running = False
        self._latest = WheelState()
        self._prev_auto_pressed = False

        if self.helper_bin.exists():
            self._start()

    def _start(self) -> None:
        self._running = True
        try:
            self._proc = subprocess.Popen(
                [str(self.helper_bin)],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
            self._thread = threading.Thread(target=self._read_loop, daemon=True)
            self._thread.start()
        except Exception:
            self._proc = None

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        for line in self._proc.stdout:
            if not self._running:
                break
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                pressed = [int(x) for x in d.get("pressed", [])]
                raw_steer = int(d.get("steer", 32768))
                if self.steer_invert:
                    raw_steer = 65535 - raw_steer
                st = WheelState(
                    connected=bool(d.get("connected", False)),
                    name=str(d.get("name", "Not Connected")),
                    steer=raw_steer,
                    brake=int(d.get("brake", 0)),
                    accel=int(d.get("accel", 0)),
                    buttons=int(d.get("buttons", 0)),
                    pov=int(d.get("pov", 0xFFFF)),
                    pressed_list=pressed,
                )
                with self._lock:
                    self._latest = st
            except Exception:
                continue

    def poll(self) -> WheelState:
        with self._lock:
            st = WheelState(
                connected=self._latest.connected,
                name=self._latest.name,
                steer=self._latest.steer,
                brake=self._latest.brake,
                accel=self._latest.accel,
                buttons=self._latest.buttons,
                pov=self._latest.pov,
                pressed_list=list(self._latest.pressed_list),
            )
        auto_pressed = st.connected and (self.auto_button in st.pressed_list)
        st.auto_toggle_edge = auto_pressed and not self._prev_auto_pressed
        self._prev_auto_pressed = auto_pressed
        return st

    def close(self) -> None:
        self._running = False
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=0.5)
            except Exception:
                pass
        self._proc = None


class CatCarEngine:
    def __init__(self, stream_url: str, esp_ip: str, udp_port: int):
        self.config_path = PC_DIR / "config.json"
        with open(self.config_path, "r", encoding="utf-8") as f:
            self.cfg = json.load(f)
        self._default_cfg = copy.deepcopy(self.cfg)

        self.esp_ip = esp_ip
        self.udp_port = udp_port
        self.stream_url = stream_url
        self.camera_source = "esp32"       # esp32 | webcam | demo
        self.transport_pref = "auto"       # auto | wifi | usb | virtual
        self.control_source = "auto"       # auto | keyboard | wheel
        self.esp_res = "cif"
        self.esp_quality = 20

        self.transport = HybridNanoTransport(esp_ip=esp_ip, udp_port=udp_port, pref=self.transport_pref)
        self.wheel_reader = NativeMacT98Reader(self.cfg["wheel"], APP_DIR / "t98_hid_reader")
        self.brake_override_th = int(self.cfg["wheel"].get("brake_override_threshold", 6000))

        self.cam = CameraStream(
            source=stream_url,
            flip_vertical=bool(self.cfg["camera"].get("flip_vertical", False)),
            flip_horizontal=bool(self.cfg["camera"].get("flip_horizontal", False)),
            rotate_deg=int(self.cfg["camera"].get("rotate_deg", 0)) % 360,
            reconnect_delay=1.0,
        )
        self.sign_reader = SpeedSignReader(self.cfg["sign_reader"])
        self.planner = ObstacleAvoidancePlanner(self.cfg["obstacle_avoidance"])
        self.sim = VirtualCarSimulator()
        self.sound = CatCarSoundEngine(APP_DIR / "sounds", volume=0.85)

        self.flags = {
            "auto": False,
            "demo": False,
            "keyboard": False,
            "virtual_car": False,
            "sign": True,
            "yolo": True,
            "led": False,
            "flip_v": bool(self.cfg["camera"].get("flip_vertical", False)),
            "flip_h": bool(self.cfg["camera"].get("flip_horizontal", False)),
            "rotate_deg": int(self.cfg["camera"].get("rotate_deg", 0)) % 360,
            "sound": True,
        }

        # Live keyboard control inputs
        self._kb = {
            "up": False,
            "down": False,
            "left": False,
            "right": False,
            "steer_smooth": 0.0,
            "shift_pulse_btn": 0,       # 1=down, 2=up (pulsed to real Nano)
            "shift_pulse_until": 0.0,
            "last_update": 0.0,
        }

        self._lock = threading.Lock()
        self._running = False
        self._demo_jpeg: Optional[bytes] = None
        self._demo_jpeg_id: int = 0
        self._placeholder_jpeg: Optional[bytes] = None
        self._frame_wh: Tuple[int, int] = (480, 320)
        self._latest_state: Dict = {}
        self._toast_msg: str = ""
        self._toast_until: float = 0.0
        self._snap_dir = APP_DIR / "snapshots"

        # Edge detectors for sounds & cat mood
        self._prev_horn_btn = False
        self._prev_blocked = False
        self._prev_cruise = False
        self._prev_nano_ready = False
        self._prev_gear = 0
        self._prev_avoid_stop = False
        self._prev_touch_hw = False

        # Original CatCar expression state (=^.^= NYAA~)
        self._cat_face = "=^.^="
        self._cat_text = "CAT CAR"
        self._cat_mood = "idle"
        self._cat_override_until = 0.0

        # Active sign override from demo/manual injection
        self._sim_active_speed: Optional[int] = None

    def start(self) -> None:
        self.transport.start()
        self.cam.start()
        self.sign_reader.start()
        self.planner.start()
        self.sound.play("ready", min_gap_sec=0.5)
        self._running = True

    def run_main_loop(self) -> None:
        self._loop()

    def stop(self) -> None:
        self._running = False
        stop_pkt = ControlPacket(steer=32768, brake=65535, accel=0, buttons=0, pov=0xFFFF)
        for _ in range(3):
            self.transport.send(stop_pkt)
            time.sleep(0.02)
        self.sound.stop_all()
        self.planner.stop()
        self.sign_reader.stop()
        self.cam.stop()
        self.transport.stop()
        self.wheel_reader.close()

    def set_toast(self, msg: str, sec: float = 2.4) -> None:
        with self._lock:
            self._toast_msg = msg
            self._toast_until = time.time() + sec

    def set_cat_mood(self, face: str, text: str, mood: str, duration: float = 2.5) -> None:
        with self._lock:
            self._cat_face = face
            self._cat_text = text
            self._cat_mood = mood
            self._cat_override_until = time.time() + duration

    def _apply_esp_cam_profile(self) -> None:
        """Auto-apply low-latency resolution/quality on ESP32-CAM upon stream connect."""
        if self.camera_source == "esp32":
            self.transport.configure_camera(res=self.esp_res, quality=self.esp_quality)

    def switch_camera_source(self, source_kind: str) -> None:
        if source_kind == self.camera_source:
            return
        self.camera_source = source_kind
        self.cam.stop()
        if source_kind == "webcam":
            new_src = 0
            on_conn = None
        elif source_kind == "esp32":
            new_src = f"http://{self.esp_ip}:81/stream"
            on_conn = None
        else:
            self.cam = CameraStream(source=f"http://{self.esp_ip}:81/stream", reconnect_delay=2.0)
            return
        self.cam = CameraStream(
            source=new_src,
            flip_vertical=self.flags["flip_v"],
            flip_horizontal=self.flags["flip_h"],
            rotate_deg=self.flags["rotate_deg"],
            reconnect_delay=1.0,
            on_connect=on_conn,
        )
        self.cam.start()

    def get_settings(self) -> Dict:
        with self._lock:
            flags = dict(self.flags)
        return {
            "drive": {
                "demo": flags["demo"],
                "demo_scenario": self.sim.scenario,
                "keyboard": flags["keyboard"],
                "virtual_car": flags["virtual_car"],
                "control_source": self.control_source,
                "manual_front_cm": self.sim.manual_front_cm if self.sim.manual_front_cm is not None else -1,
                "manual_rear_cm": self.sim.manual_rear_cm if self.sim.manual_rear_cm is not None else -1,
            },
            "ai": {
                "default_auto_speed_percent": self.sign_reader.default_auto_pct,
                "speed_to_percent": {str(k): int(round(v)) for k, v in sorted(self.sign_reader.speed_map.items())},
                "confirm_hits": self.sign_reader.confirm_hits,
                "yolo_conf": self.planner.yolo_conf,
                "steer_gain": self.planner.steer_gain,
                "steer_smooth_alpha": self.planner.steer_alpha,
                "ultrasonic_stop_cm": self.planner.us_stop_cm,
                "ultrasonic_slow_cm": self.planner.us_slow_cm,
                "allow_reverse_escape": self.planner.allow_reverse_escape,
                "use_visual_floor_fallback": self.planner.use_floor_fallback,
            },
            "connection": {
                "camera_source": self.camera_source,
                "esp_ip": self.esp_ip,
                "udp_port": self.udp_port,
                "send_hz": int(self.cfg["esp32"].get("send_hz", 50)),
                "transport_pref": self.transport_pref,
                "flip_v": flags["flip_v"],
                "flip_h": flags["flip_h"],
                "rotate_deg": int(flags.get("rotate_deg", 0)) % 360,
                "esp_res": self.esp_res,
                "esp_quality": self.esp_quality,
            },
            "wheel_audio": {
                "auto_button": self.wheel_reader.auto_button,
                "steer_invert": self.wheel_reader.steer_invert,
                "brake_override_threshold": self.brake_override_th,
                "volume": int(round(self.sound.volume * 100)),
                "muted": self.sound.muted,
            },
        }

    def apply_settings(self, data: Dict, persist: bool = False) -> Dict:
        drv = data.get("drive", {})
        if "demo" in drv:
            was_demo = self.flags["demo"]
            self.flags["demo"] = bool(drv["demo"])
            if self.flags["demo"] and not was_demo:
                self.flags["virtual_car"] = True
                self.flags["auto"] = True
                self.switch_camera_source("demo")
                self.sound.play("cruise_on", min_gap_sec=0.1)
            elif not self.flags["demo"] and was_demo:
                self.flags["auto"] = False
                self.flags["virtual_car"] = False
                self._sim_active_speed = None
                if self.camera_source == "demo":
                    self.switch_camera_source("esp32")
                self.sound.play("cruise_off", min_gap_sec=0.1)
        if "demo_scenario" in drv:
            self.sim.set_scenario(str(drv["demo_scenario"]))
            self._sim_active_speed = None
        if "keyboard" in drv:
            self.flags["keyboard"] = bool(drv["keyboard"])
            if self.flags["keyboard"]:
                self.flags["demo"] = False
        if "virtual_car" in drv:
            self.flags["virtual_car"] = bool(drv["virtual_car"])
        if "control_source" in drv:
            self.control_source = str(drv["control_source"])
        if "manual_front_cm" in drv:
            v = int(drv["manual_front_cm"])
            self.sim.manual_front_cm = None if v < 0 else max(5, min(120, v))
        if "manual_rear_cm" in drv:
            v = int(drv["manual_rear_cm"])
            self.sim.manual_rear_cm = None if v < 0 else max(5, min(120, v))

        ai = data.get("ai", {})
        if "default_auto_speed_percent" in ai:
            val = float(ai["default_auto_speed_percent"])
            self.sign_reader.default_auto_pct = val
            self.cfg["sign_reader"]["default_auto_speed_percent"] = val
            if self.sign_reader.get_state().active_speed is None:
                self.sign_reader.reset_active_speed()
        if "speed_to_percent" in ai and isinstance(ai["speed_to_percent"], dict):
            new_map = {}
            for k, v in ai["speed_to_percent"].items():
                new_map[int(k)] = max(35.0, min(100.0, float(v)))
            self.sign_reader.speed_map = new_map
            self.cfg["sign_reader"]["speed_to_percent"] = {str(k): int(round(v)) for k, v in sorted(new_map.items())}
        if "confirm_hits" in ai:
            v = max(1, min(5, int(ai["confirm_hits"])))
            self.sign_reader.confirm_hits = v
            self.cfg["sign_reader"]["confirm_hits"] = v
        if "yolo_conf" in ai:
            v = max(0.15, min(0.85, float(ai["yolo_conf"])))
            self.planner.yolo_conf = v
            self.cfg["obstacle_avoidance"]["yolo_conf"] = round(v, 2)
        if "steer_gain" in ai:
            v = max(0.3, min(1.3, float(ai["steer_gain"])))
            self.planner.steer_gain = v
            self.cfg["obstacle_avoidance"]["steer_gain"] = round(v, 2)
        if "steer_smooth_alpha" in ai:
            v = max(0.1, min(0.85, float(ai["steer_smooth_alpha"])))
            self.planner.steer_alpha = v
            self.cfg["obstacle_avoidance"]["steer_smooth_alpha"] = round(v, 2)
        if "ultrasonic_stop_cm" in ai:
            v = max(10, min(45, int(ai["ultrasonic_stop_cm"])))
            self.planner.us_stop_cm = v
            self.cfg["obstacle_avoidance"]["ultrasonic_stop_cm"] = v
        if "ultrasonic_slow_cm" in ai:
            v = max(25, min(110, int(ai["ultrasonic_slow_cm"])))
            self.planner.us_slow_cm = v
            self.cfg["obstacle_avoidance"]["ultrasonic_slow_cm"] = v
        if "allow_reverse_escape" in ai:
            v = bool(ai["allow_reverse_escape"])
            self.planner.allow_reverse_escape = v
            self.cfg["obstacle_avoidance"]["allow_reverse_escape"] = v
        if "use_visual_floor_fallback" in ai:
            v = bool(ai["use_visual_floor_fallback"])
            self.planner.use_floor_fallback = v
            self.cfg["obstacle_avoidance"]["use_visual_floor_fallback"] = v

        conn = data.get("connection", {})
        if "esp_ip" in conn:
            self.esp_ip = str(conn["esp_ip"]).strip() or "192.168.4.1"
            self.cfg["esp32"]["ip"] = self.esp_ip
            self.cfg["esp32"]["stream_url"] = f"http://{self.esp_ip}:81/stream"
            self.cfg["esp32"]["control_base_url"] = f"http://{self.esp_ip}"
        if "udp_port" in conn:
            self.udp_port = int(conn["udp_port"])
            self.cfg["esp32"]["udp_port"] = self.udp_port
        if "send_hz" in conn:
            self.cfg["esp32"]["send_hz"] = max(20, min(100, int(conn["send_hz"])))
        if "transport_pref" in conn:
            self.transport_pref = str(conn["transport_pref"])
        self.transport.reconfigure(self.esp_ip, self.udp_port, self.transport_pref)

        if "camera_source" in conn:
            self.switch_camera_source(str(conn["camera_source"]))
        if "flip_v" in conn:
            self.flags["flip_v"] = bool(conn["flip_v"])
            self.cam.flip_vertical = self.flags["flip_v"]
            self.cfg["camera"]["flip_vertical"] = self.flags["flip_v"]
        if "flip_h" in conn:
            self.flags["flip_h"] = bool(conn["flip_h"])
            self.cam.flip_horizontal = self.flags["flip_h"]
            self.cfg["camera"]["flip_horizontal"] = self.flags["flip_h"]
        if "rotate_deg" in conn:
            deg = (int(conn["rotate_deg"]) // 90 * 90) % 360
            self.flags["rotate_deg"] = deg
            self.cam.rotate_deg = deg
            self.cfg["camera"]["rotate_deg"] = deg
        if "esp_res" in conn or "esp_quality" in conn:
            if "esp_res" in conn:
                self.esp_res = str(conn["esp_res"])
            if "esp_quality" in conn:
                self.esp_quality = max(10, min(35, int(conn["esp_quality"])))
            self.transport.configure_camera(res=self.esp_res, quality=self.esp_quality)

        wa = data.get("wheel_audio", {})
        if "auto_button" in wa:
            btn = int(wa["auto_button"])
            if btn not in (1, 2, 9, 10) and 1 <= btn <= 13:
                self.wheel_reader.auto_button = btn
                self.cfg["wheel"]["auto_button"] = btn
        if "steer_invert" in wa:
            self.wheel_reader.steer_invert = bool(wa["steer_invert"])
            self.cfg["wheel"]["steer_invert"] = self.wheel_reader.steer_invert
        if "brake_override_threshold" in wa:
            v = max(1000, min(30000, int(wa["brake_override_threshold"])))
            self.brake_override_th = v
            self.cfg["wheel"]["brake_override_threshold"] = v
        if "volume" in wa:
            self.sound.set_volume(float(wa["volume"]) / 100.0)
        if "muted" in wa:
            muted = self.sound.set_muted(bool(wa["muted"]))
            self.flags["sound"] = not muted

        if persist:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, indent=2, ensure_ascii=False)
            self.set_toast("설정이 저장되었습니다")
        return {"ok": True, "settings": self.get_settings()}

    def handle_keyboard(self, data: Dict) -> Dict:
        now = time.time()
        with self._lock:
            for k in ("up", "down", "left", "right"):
                if k in data:
                    self._kb[k] = bool(data[k])
            self._kb["last_update"] = now

            if data.get("gear_up"):
                self.sim.shift_gear(+1)
                self._kb["shift_pulse_btn"] = 2
                self._kb["shift_pulse_until"] = now + 0.14
            elif data.get("gear_down"):
                self.sim.shift_gear(-1)
                self._kb["shift_pulse_btn"] = 1
                self._kb["shift_pulse_until"] = now + 0.14
            elif "set_gear" in data:
                self.sim.set_gear(int(data["set_gear"]))
        return {"ok": True, "gear": self.sim.gear}

    def handle_action(self, action: str, payload: Optional[Dict] = None) -> Dict:
        payload = payload or {}
        _, link_kind = self.transport.get_telemetry()
        nano_online = link_kind in ("WIFI", "USB")

        if action == "toggle_auto":
            with self._lock:
                self.flags["auto"] = not self.flags["auto"]
                val = self.flags["auto"]
            self.planner.reset()
            self.sound.play("cruise_on" if val else "cruise_off", min_gap_sec=0.1)
            self.set_toast(f"자율주행 {'켜짐' if val else '꺼짐'}")
        elif action == "toggle_demo":
            new_val = not self.flags["demo"]
            self.apply_settings({"drive": {"demo": new_val}})
            self.set_toast("데모 모드 시작 (가상 도로 자율주행)" if new_val else "데모 모드 종료")
        elif action == "toggle_keyboard":
            new_val = not self.flags["keyboard"]
            self.flags["keyboard"] = new_val
            if new_val:
                self.flags["demo"] = False
                if not nano_online:
                    self.flags["virtual_car"] = True
                    if not self.cam.connected:
                        self.switch_camera_source("demo")
                    if self.sim.gear == 0:
                        self.sim.set_gear(1)
                self.set_toast("키보드 주행 켜짐 (W/S 가속·브레이크, A/D 조향, Q/E 기어)")
            else:
                self.set_toast("키보드 주행 꺼짐")
        elif action == "toggle_sound":
            muted = self.sound.toggle_mute()
            with self._lock:
                self.flags["sound"] = not muted
            self.set_toast("음소거" if muted else "사운드 켜짐")
        elif action == "horn":
            self.sound.play("horn", min_gap_sec=0.15)
            self.set_cat_mood("=^.^=", "HONK!", "happy", 1.5)
            self.set_toast("경적 (빵빵)")
        elif action == "pet_cat":
            msg = self.sound.trigger_pet()
            if "골골" in msg:
                self.set_cat_mood("=^.^=", "PURR~", "purr", 5.0)
            else:
                self.set_cat_mood("=^.^=", "NYAA~", "happy", 2.5)
            self.set_toast(msg)
        elif action == "toggle_sign":
            with self._lock:
                self.flags["sign"] = not self.flags["sign"]
                val = self.flags["sign"]
            self.set_toast(f"표지판 인식 {'켜짐' if val else '꺼짐'}")
        elif action == "toggle_yolo":
            with self._lock:
                self.flags["yolo"] = not self.flags["yolo"]
                val = self.flags["yolo"]
            self.set_toast(f"장애물 인식 {'켜짐' if val else '꺼짐'}")
        elif action == "toggle_led":
            with self._lock:
                self.flags["led"] = not self.flags["led"]
                val = self.flags["led"]
            ok = self.transport.set_flash_led(val)
            self.set_toast(f"전조등 LED {'켜짐' if val else '꺼짐'}" if ok else "ESP32 연결 필요")
        elif action == "toggle_flip":
            with self._lock:
                nv = not self.flags["flip_v"]
                self.flags["flip_v"] = nv
                self.flags["flip_h"] = nv
            self.cam.flip_vertical = nv
            self.cam.flip_horizontal = nv
            self.set_toast(f"화면 180° 반전 {'켜짐' if nv else '꺼짐'}")
        elif action == "rotate_90":
            with self._lock:
                deg = (int(self.flags.get("rotate_deg", 0)) + 90) % 360
                self.flags["rotate_deg"] = deg
            self.cam.rotate_deg = deg
            self.cfg["camera"]["rotate_deg"] = deg
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(self.cfg, f, indent=2, ensure_ascii=False)
            except Exception:
                pass
            self.set_toast(f"카메라 회전 {deg}°")
        elif action == "reset_sign":
            self.sign_reader.reset_active_speed()
            self._sim_active_speed = None
            self.set_toast("표지판 속도 초기화")
        elif action == "snapshot":
            jpg = self.get_jpeg()
            if jpg:
                self._snap_dir.mkdir(parents=True, exist_ok=True)
                out = self._snap_dir / f"catcar_{int(time.time())}.jpg"
                out.write_bytes(jpg)
                self.set_toast(f"스냅샷 저장됨: {out.name}")
        elif action == "inject_sign":
            spd = int(payload.get("speed", 50))
            self.sim.inject_sign(spd)
            self._sim_active_speed = spd
            self.set_toast(f"가상 속도 표지판 {spd} 투입")
        elif action == "inject_obstacle":
            lane = float(payload.get("lane", 0.0))
            self.sim.inject_obstacle(lane=lane, label=str(payload.get("label", "box")))
            self.set_toast("가상 장애물 배치됨")
        elif action == "sound_test":
            track = str(payload.get("track", "ready"))
            self.sound.play(track, min_gap_sec=0.1, interrupt=True)
            self.set_toast(f"사운드 테스트: {track}")
        elif action == "reset_defaults":
            self.cfg = copy.deepcopy(self._default_cfg)
            self.apply_settings({
                "ai": self.cfg["sign_reader"] | self.cfg["obstacle_avoidance"],
                "wheel_audio": {
                    "auto_button": self.cfg["wheel"]["auto_button"],
                    "steer_invert": self.cfg["wheel"]["steer_invert"],
                    "brake_override_threshold": self.cfg["wheel"]["brake_override_threshold"],
                    "volume": 85,
                    "muted": False,
                },
            }, persist=True)
            self.set_toast("설정을 기본값으로 복원했습니다")
        return {"ok": True, "flags": dict(self.flags)}

    def get_state(self) -> Dict:
        with self._lock:
            return dict(self._latest_state)

    def get_placeholder_jpeg(self) -> bytes:
        if self._placeholder_jpeg is None:
            img = np.full((360, 640, 3), (12, 14, 18), dtype=np.uint8)
            cv2.line(img, (48, 180), (592, 180), (30, 34, 42), 1)
            ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
            self._placeholder_jpeg = buf.tobytes() if ok else b""
        return self._placeholder_jpeg

    def get_jpeg(self) -> Optional[bytes]:
        if self.is_demo_camera_active():
            with self._lock:
                return self._demo_jpeg or self.get_placeholder_jpeg()
        raw, _ = self.cam.get_latest_jpeg()
        return raw if raw else self.get_placeholder_jpeg()

    def is_demo_camera_active(self) -> bool:
        return (self.camera_source == "demo") or (self.flags.get("demo", False) and not self.cam.connected)

    def _encode_demo_frame(self, frame: np.ndarray) -> bytes:
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 76])
        return buf.tobytes() if ok else b""

    def _loop(self) -> None:
        render_period = 1.0 / 24.0
        vision_period = 0.10  # Lazy-decode for YOLO/OCR at 10 Hz max (saves 80%+ CPU!)
        last_send = 0.0
        last_render = 0.0
        last_vision = 0.0
        last_tick = time.time()
        last_fid = -1

        while self._running:
            now = time.time()
            dt = now - last_tick
            last_tick = now

            send_hz = max(20, min(100, int(self.cfg["esp32"].get("send_hz", 50))))
            send_period = 1.0 / float(send_hz)

            wheel: WheelState = self.wheel_reader.poll()
            telem, link_kind = self.transport.get_telemetry()
            nano_online = link_kind in ("WIFI", "USB")

            if wheel.auto_toggle_edge:
                self.handle_action("toggle_auto")

            with self._lock:
                flags = dict(self.flags)
                kb = dict(self._kb)

            # Smooth keyboard steering spring (-1..+1)
            kb_target_steer = (-1.0 if kb["left"] else 0.0) + (1.0 if kb["right"] else 0.0)
            if kb_target_steer != 0.0:
                self._kb["steer_smooth"] += (kb_target_steer - self._kb["steer_smooth"]) * min(1.0, dt * 11.0)
            else:
                self._kb["steer_smooth"] *= max(0.0, 1.0 - dt * 12.0)
                if abs(self._kb["steer_smooth"]) < 0.02:
                    self._kb["steer_smooth"] = 0.0
            kb_steer = self._kb["steer_smooth"]
            kb_accel = 100.0 if kb["up"] else 0.0
            kb_brake = 100.0 if kb["down"] else 0.0

            use_virtual = flags["demo"] or flags["virtual_car"] or (self.transport_pref == "virtual")
            use_demo_cam = (self.camera_source == "demo") or (flags["demo"] and not self.cam.connected)

            # Lazy-decode camera frames ONLY at vision_period (10 Hz) for YOLO/OCR!
            # Live video display uses raw zero-copy JPEG directly from CameraStream!
            frame = None
            if not use_demo_cam:
                if (flags["sign"] or flags["yolo"]) and (now - last_vision >= vision_period):
                    _, cur_jid = self.cam.get_latest_jpeg()
                    if cur_jid != last_fid and cur_jid > 0:
                        last_vision = now
                        dec_frame, fid, _ = self.cam.get_latest()
                        if dec_frame is not None:
                            last_fid = fid
                            self._frame_wh = (dec_frame.shape[1], dec_frame.shape[0])
                            if flags["sign"]:
                                self.sign_reader.submit_frame(dec_frame)
                            if flags["yolo"]:
                                self.planner.submit_frame(dec_frame)

            # Compute active sign state (virtual or real OCR)
            sign_state = self.sign_reader.get_state()
            active_sign_speed = sign_state.active_speed
            active_target_pct = sign_state.target_percent
            active_sign_dets = list(sign_state.detections)

            # If virtual / demo mode is active, run simulator step & project objects
            sim_obs_boxes = []
            sim_sector_risks = None
            if use_virtual or use_demo_cam:
                # First compute preliminary plan using current sim objects (projected from last frame)
                pass

            # Determine manual/auto command cleanly
            decision: Optional[AvoidanceDecision] = None
            if use_demo_cam:
                # Step virtual road using previous cycle's output, then plan for next cycle
                pre_steer = self.sim.steer_norm
                pre_th = abs(self.sim.output_percent)
                pre_bk = 0.0
                pre_rev = self.sim.gear == -1
                if not flags["auto"] and flags["keyboard"]:
                    pre_steer = kb_steer
                    pre_th = kb_accel
                    pre_bk = kb_brake
                    pre_rev = (self.sim.gear == -1)
                elif not flags["auto"] and wheel.connected:
                    pre_steer = (wheel.steer / 65535.0) * 2.0 - 1.0
                    pre_th = (wheel.accel / 65535.0) * 100.0
                    pre_bk = (wheel.brake / 65535.0) * 100.0
                sim_obs_boxes, sim_sign_dets, sim_sector_risks = self.sim.step(
                    dt=dt,
                    auto_active=flags["auto"],
                    demo_mode=flags["demo"],
                    steer_cmd=pre_steer,
                    throttle_pct=pre_th,
                    brake_pct=pre_bk,
                    reverse_cmd=pre_rev,
                )
                if flags["sign"] and sim_sign_dets:
                    self._sim_active_speed = sim_sign_dets[0].speed
                    active_sign_dets = sim_sign_dets
                if self._sim_active_speed is not None:
                    active_sign_speed = self._sim_active_speed
                    active_target_pct = map_speed_to_percent(self._sim_active_speed, self.sign_reader.speed_map)
                self._frame_wh = (640, 480)
                if now - last_render >= render_period:
                    last_render = now
                    demo_img = self.sim.render_road_frame(sim_obs_boxes, sim_sign_dets)
                    jpg = self._encode_demo_frame(demo_img)
                    if jpg:
                        with self._lock:
                            self._demo_jpeg = jpg
                            self._demo_jpeg_id += 1

            # Obstacle avoidance decision
            if flags["yolo"] or flags["auto"]:
                sign_boxes = [sd.bbox for sd in active_sign_dets] if flags["sign"] else []
                f_cm = self.sim.front_cm if use_virtual else (telem.front_cm if nano_online else -1)
                r_cm = self.sim.rear_cm if use_virtual else (telem.rear_cm if nano_online else -1)
                decision = self.planner.plan(
                    target_speed_percent=active_target_pct,
                    front_cm=f_cm,
                    rear_cm=r_cm,
                    sign_boxes=sign_boxes,
                    override_boxes=sim_obs_boxes if use_demo_cam else None,
                    override_floor_risks=sim_sector_risks if use_demo_cam else None,
                    frame_width=640 if use_demo_cam else None,
                )

            # Final driving command arbitration (Auto > Keyboard/Wheel)
            cmd_steer_norm = 0.0
            cmd_throttle_pct = 0.0
            cmd_brake_pct = 0.0
            cmd_reverse = False
            kb_shift_btn = kb["shift_pulse_btn"] if now < kb["shift_pulse_until"] else 0

            if flags["auto"] and decision is not None:
                manual_brake = (wheel.connected and wheel.brake > self.brake_override_th) or (flags["keyboard"] and kb_brake > 50)
                cmd_steer_norm = decision.steer_norm
                if manual_brake or decision.brake:
                    cmd_throttle_pct = 0.0
                    cmd_brake_pct = 100.0
                else:
                    cmd_throttle_pct = decision.throttle_percent
                    cmd_brake_pct = 0.0
                    cmd_reverse = decision.reverse
                if use_demo_cam:
                    # Feed autonomous decision directly into simulator physics
                    self.sim.steer_norm += (cmd_steer_norm - self.sim.steer_norm) * min(1.0, dt * 10.0)
                    target_o = (-cmd_throttle_pct if cmd_reverse else cmd_throttle_pct) if cmd_brake_pct < 50 else 0.0
                    self.sim.output_percent += (target_o - self.sim.output_percent) * min(1.0, dt * 5.0)
                    self.sim.gear = -1 if cmd_reverse else 1
            elif flags["keyboard"] and self.control_source in ("auto", "keyboard"):
                cmd_steer_norm = kb_steer
                cmd_throttle_pct = kb_accel
                cmd_brake_pct = kb_brake
                if use_virtual and not use_demo_cam:
                    self.sim.step(dt, False, False, cmd_steer_norm, cmd_throttle_pct, cmd_brake_pct, self.sim.gear == -1)
            elif wheel.connected and self.control_source in ("auto", "wheel"):
                cmd_steer_norm = (wheel.steer / 65535.0) * 2.0 - 1.0
                cmd_throttle_pct = (wheel.accel / 65535.0) * 100.0
                cmd_brake_pct = (wheel.brake / 65535.0) * 100.0
                if use_virtual and not use_demo_cam:
                    self.sim.step(dt, False, False, cmd_steer_norm, cmd_throttle_pct, cmd_brake_pct, self.sim.gear == -1)

            # 50 Hz Hardware Packet Send (when not in virtual-only mode)
            if now - last_send >= send_period:
                last_send = now
                if flags["auto"] and decision is not None:
                    if nano_online and not telem.ready:
                        pkt = ControlPacket(steer=32768, brake=0, accel=0, buttons=0, pov=0xFFFF)
                    else:
                        btn_mask = (wheel.buttons & T98_BUTTONS_MASK) | AUTO_MODE_MASK
                        if cmd_reverse:
                            btn_mask |= AUTO_REV_MASK
                        pov_val = int(active_sign_speed) if active_sign_speed is not None else 0xFFFF
                        pkt = ControlPacket(
                            steer=steer_norm_to_uint16(cmd_steer_norm),
                            brake=65535 if cmd_brake_pct > 50 else 0,
                            accel=percent_to_uint16(cmd_throttle_pct),
                            buttons=btn_mask,
                            pov=pov_val,
                        )
                elif flags["keyboard"] and self.control_source in ("auto", "keyboard"):
                    kb_btn_mask = (1 << (kb_shift_btn - 1)) if kb_shift_btn in (1, 2) else 0
                    pkt = ControlPacket(
                        steer=steer_norm_to_uint16(cmd_steer_norm),
                        brake=percent_to_uint16(cmd_brake_pct),
                        accel=percent_to_uint16(cmd_throttle_pct),
                        buttons=kb_btn_mask,
                        pov=0xFFFF,
                    )
                elif wheel.connected and self.control_source in ("auto", "wheel"):
                    pkt = ControlPacket(
                        steer=wheel.steer,
                        brake=wheel.brake,
                        accel=wheel.accel,
                        buttons=wheel.buttons & T98_BUTTONS_MASK,
                        pov=wheel.pov,
                    )
                else:
                    pkt = ControlPacket(steer=32768, brake=0, accel=0, buttons=0, pov=0xFFFF)
                self.transport.send(pkt)

            # Display telemetry arbitration
            if nano_online and not use_virtual:
                disp_gear = telem.gear
                disp_output = telem.output_percent
                disp_front = telem.front_cm
                disp_rear = telem.rear_cm
                disp_blocked = telem.blocked
                disp_link = link_kind
            elif use_virtual:
                disp_gear = self.sim.gear
                disp_output = int(round(self.sim.output_percent))
                disp_front = self.sim.front_cm
                disp_rear = self.sim.rear_cm
                disp_blocked = self.sim.blocked
                disp_link = "DEMO" if flags["demo"] else "VIRTUAL"
            else:
                disp_gear = -1 if cmd_reverse else (1 if flags["auto"] else 0)
                disp_output = int(round(-cmd_throttle_pct if cmd_reverse else cmd_throttle_pct)) if flags["auto"] else 0
                disp_front = -1
                disp_rear = -1
                disp_blocked = False
                disp_link = link_kind

            if cmd_steer_norm < -0.16:
                blinker = -1
            elif cmd_steer_norm > 0.16:
                blinker = 1
            else:
                blinker = 0

            brake_on = (cmd_brake_pct > 15.0) or disp_blocked

            # Sound events
            if nano_online and telem.ready and not self._prev_nano_ready:
                self.sound.play("ready", min_gap_sec=1.0)
            self._prev_nano_ready = nano_online and telem.ready

            horn_btn = 10 in wheel.pressed_list
            if horn_btn and not self._prev_horn_btn:
                self.sound.play("horn", min_gap_sec=0.15)
                self.set_cat_mood("=^.^=", "HONK!", "happy", 1.5)
            self._prev_horn_btn = horn_btn

            hw_touch = nano_online and telem.touch_wagging
            if hw_touch and not self._prev_touch_hw:
                msg = self.sound.trigger_pet()
                self.set_cat_mood("=^.^=", "PURR~" if "골골" in msg else "NYAA~", "purr" if "골골" in msg else "happy", 4.0)
            self._prev_touch_hw = hw_touch

            cur_cruise = nano_online and telem.cruise_on
            if cur_cruise != self._prev_cruise:
                self.sound.play("cruise_on" if cur_cruise else "cruise_off", min_gap_sec=0.2)
            self._prev_cruise = cur_cruise

            cur_avoid_stop = flags["auto"] and decision is not None and decision.state in ("STOP", "REVERSE_ESCAPE")
            if (disp_blocked and not self._prev_blocked) or (cur_avoid_stop and not self._prev_avoid_stop):
                self.sound.play("obstacle", min_gap_sec=1.2)
                self.set_cat_mood("=^.^=", "STOP! OBSTACLE", "angry", 2.2)
            self._prev_blocked = disp_blocked
            self._prev_avoid_stop = cur_avoid_stop

            in_reverse = (disp_gear == -1)
            if in_reverse and self._prev_gear != -1:
                self.sound.play("reverse_entry", min_gap_sec=0.2, interrupt=False)
            self._prev_gear = disp_gear
            self.sound.update_rear_radar(in_reverse=in_reverse, rear_cm=disp_rear)

            # Original CatCar expression
            with self._lock:
                if now < self._cat_override_until:
                    cat_face, cat_text, cat_mood = self._cat_face, self._cat_text, self._cat_mood
                elif disp_blocked or cur_avoid_stop:
                    cat_face, cat_text, cat_mood = "=^.^=", "STOP! OBSTACLE", "angry"
                elif hw_touch:
                    cat_face, cat_text, cat_mood = "=^.^=", "NYAA~", "happy"
                elif in_reverse:
                    cat_face, cat_text, cat_mood = "=^.^=", "REVERSE", "warn"
                elif flags["auto"]:
                    cat_face, cat_text, cat_mood = "=^.^=", "AUTO", "auto"
                else:
                    cat_face, cat_text, cat_mood = "=^.^=", "CAT CAR", "idle"

                toast = self._toast_msg if now < self._toast_until else ""
                self._latest_state = {
                    "mode": "AUTO" if flags["auto"] else "MANUAL",
                    "cat_face": cat_face,
                    "cat_text": cat_text,
                    "cat_mood": cat_mood,
                    "nano_online": nano_online,
                    "nano_link": disp_link,
                    "nano_usb_port": self.transport.usb_port,
                    "nano_ready": telem.ready if nano_online else True,
                    "nano_blocked": disp_blocked,
                    "cruise_on": cur_cruise,
                    "gear": disp_gear,
                    "output_percent": disp_output,
                    "target_percent": round(active_target_pct, 1),
                    "sign_speed": active_sign_speed,
                    "ocr_backend": "virtual" if use_demo_cam else sign_state.backend_name,
                    "steer_norm": round(cmd_steer_norm, 3),
                    "steer_deg": int(round(cmd_steer_norm * 30)),
                    "blinker": blinker,
                    "brake_on": brake_on,
                    "accel_pct": int(round(cmd_throttle_pct)),
                    "brake_pct": int(round(cmd_brake_pct)),
                    "front_cm": disp_front,
                    "rear_cm": disp_rear,
                    "avoid_state": decision.state if decision else "STANDBY",
                    "avoid_reason": decision.reason if decision else "대기 중",
                    "sector_risks": [round(r, 3) for r in (decision.sector_risks if decision else [0.0] * 5)],
                    "obstacles": [
                        {
                            "label": ob.label,
                            "conf": round(ob.confidence, 2),
                            "danger": round(ob.danger, 2),
                            "bbox": [
                                round(ob.bbox[0] / max(1, self._frame_wh[0]), 4),
                                round(ob.bbox[1] / max(1, self._frame_wh[1]), 4),
                                round(ob.bbox[2] / max(1, self._frame_wh[0]), 4),
                                round(ob.bbox[3] / max(1, self._frame_wh[1]), 4),
                            ],
                        }
                        for ob in (decision.obstacles[:6] if decision else [])
                    ],
                    "sign_boxes": [
                        {
                            "speed": sd.speed,
                            "bbox": [
                                round(sd.bbox[0] / max(1, self._frame_wh[0]), 4),
                                round(sd.bbox[1] / max(1, self._frame_wh[1]), 4),
                                round(sd.bbox[2] / max(1, self._frame_wh[0]), 4),
                                round(sd.bbox[3] / max(1, self._frame_wh[1]), 4),
                            ],
                        }
                        for sd in active_sign_dets[:3]
                    ],
                    "yolo_active": self.planner.yolo_active or use_demo_cam,
                    "camera_source": "demo" if use_demo_cam else self.camera_source,
                    "cam_connected": True if use_demo_cam else self.cam.connected,
                    "cam_fps": 24.0 if use_demo_cam else round(self.cam.fps, 1),
                    "cam_kb": round(self.cam.last_kb, 1),
                    "cam_status": "가상 데모 도로" if use_demo_cam else self.cam.status,
                    "wheel_connected": wheel.connected,
                    "wheel_name": wheel.name,
                    "wheel_buttons": wheel.pressed_list,
                    "auto_button": self.wheel_reader.auto_button,
                    "udp_tx": self.transport.tx_count,
                    "udp_rx": self.transport.rx_count,
                    "flags": flags,
                    "toast": toast,
                }

            time.sleep(0.008)


def make_handler(engine: CatCarEngine, html_path: Path):
    class CockpitHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, obj: Dict) -> None:
            payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _read_json(self) -> Dict:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception:
                return {}

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                html_bytes = html_path.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/state":
                self._send_json(engine.get_state())
                return

            if path == "/api/settings":
                self._send_json(engine.get_settings())
                return

            if path == "/video_feed":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.end_headers()
                last_sent_id = -1
                last_sent_ts = 0.0
                try:
                    while True:
                        if engine.is_demo_camera_active():
                            jpg = engine.get_jpeg()
                            time.sleep(0.04)
                        else:
                            # Event-driven zero-copy raw JPEG push: sends the exact ms ESP32 delivers a frame!
                            raw, jid = engine.cam.wait_for_jpeg(last_sent_id, timeout=0.5)
                            if raw is not None and jid != last_sent_id:
                                jpg = raw
                                last_sent_id = jid
                            elif not engine.cam.connected and (time.time() - last_sent_ts > 1.5):
                                jpg = engine.get_placeholder_jpeg()
                            else:
                                continue

                        if jpg:
                            last_sent_ts = time.time()
                            part = (
                                b"--frame\r\n"
                                b"Content-Type: image/jpeg\r\n"
                                + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                                + jpg
                                + b"\r\n"
                            )
                            self.wfile.write(part)
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self):
            path = self.path.split("?")[0]
            body = self._read_json()
            if path == "/api/action":
                self._send_json(engine.handle_action(str(body.get("action", "")), body))
                return
            if path == "/api/settings":
                persist = bool(body.pop("persist", False))
                self._send_json(engine.apply_settings(body, persist=persist))
                return
            if path == "/api/keyboard":
                self._send_json(engine.handle_keyboard(body))
                return
            self.send_error(HTTPStatus.NOT_FOUND)

    return CockpitHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="CatCar Automotive Cockpit Server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--stream", type=str, default="http://192.168.4.1:81/stream")
    parser.add_argument("--esp-ip", type=str, default="192.168.4.1")
    parser.add_argument("--udp-port", type=int, default=4210)
    args = parser.parse_args()

    html_path = APP_DIR / "cockpit.html"
    engine = CatCarEngine(stream_url=args.stream, esp_ip=args.esp_ip, udp_port=args.udp_port)
    engine.start()

    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(engine, html_path))
    server.daemon_threads = True
    http_thread = threading.Thread(target=server.serve_forever, daemon=True)
    http_thread.start()
    print(f"COCKPIT_READY http://127.0.0.1:{args.port}", flush=True)

    try:
        engine.run_main_loop()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
