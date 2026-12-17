"""
Automated verification tests for CatCar Autonomous Controller (macOS + Windows).
Tests:
  1. WCL-INU 14-byte T98 packet compatibility & AUTO bitmask encoding
  2. 10-byte Arduino Nano telemetry decoding
  3. T98 reserved button safety guard (buttons 1, 2, 9, 10 cannot be used as Auto toggle)
  4. Color-agnostic printed speed card recognition (30, 50, 80 on varied border colors)
  5. Obstacle avoidance planner (cruise, dodge left/right, ignore sign box, ultrasonic stop/escape)
"""

from __future__ import annotations

import json
import struct
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obstacle_avoidance import ObstacleAvoidancePlanner, ObstacleBox
from protocol import (
    AUTO_MODE_MASK,
    AUTO_REV_MASK,
    ControlPacket,
    NanoTelemetry,
    percent_to_uint16,
    steer_norm_to_uint16,
)
from sign_reader import SpeedSignReader, map_speed_to_percent
from wheel_input import T98WheelReader


def make_printed_speed_card(
    number_str: str,
    bg_color=(245, 245, 245),
    border_color=(40, 40, 40),
    border_thickness=4,
    text_color=(15, 15, 15),
) -> np.ndarray:
    """Create a synthetic 640x480 camera frame with a printed number card of arbitrary border color."""
    frame = np.full((480, 640, 3), (120, 125, 130), dtype=np.uint8)
    x1, y1, x2, y2 = 210, 110, 430, 270
    cv2.rectangle(frame, (x1, y1), (x2, y2), bg_color, -1)
    if border_thickness > 0:
        cv2.rectangle(frame, (x1, y1), (x2, y2), border_color, border_thickness)

    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 3.2
    thickness = 7
    (tw, th), _ = cv2.getTextSize(number_str, font, scale, thickness)
    tx = (x1 + x2 - tw) // 2
    ty = (y1 + y2 + th) // 2
    cv2.putText(frame, number_str, (tx, ty), font, scale, text_color, thickness, cv2.LINE_AA)
    return frame


class TestProtocol(unittest.TestCase):
    def test_wcl_inu_exact_frame(self):
        # Exact example from WCL-INU README.md:
        # steer=0x1234 (4660), brake=0, accel=1000, button 1 pressed (0x0001), POV=0xFFFF
        pkt = ControlPacket(steer=0x1234, brake=0, accel=1000, buttons=0x0001, pov=0xFFFF)
        raw = pkt.encode()
        expected = bytes.fromhex("AA 55 34 12 00 00 E8 03 01 00 FF FF 55 AA")
        self.assertEqual(raw, expected)

        decoded = ControlPacket.decode(raw)
        self.assertEqual(decoded, pkt)

    def test_auto_bits_preserve_t98_buttons(self):
        pkt = ControlPacket(
            steer=steer_norm_to_uint16(0.5),
            brake=0,
            accel=percent_to_uint16(68.0),
            buttons=(1 << 9) | AUTO_MODE_MASK | AUTO_REV_MASK,
            pov=50,
        )
        decoded = ControlPacket.decode(pkt.encode())
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertTrue(decoded.buttons & AUTO_MODE_MASK)
        self.assertTrue(decoded.buttons & AUTO_REV_MASK)
        self.assertTrue(decoded.buttons & (1 << 9))  # Horn button 10 intact
        self.assertEqual(decoded.pov, 50)

    def test_nano_telemetry_decode(self):
        # front=42cm, rear=-1, out=65%, gear=1 (code=2), ready=1, blocked=0, auto=1, cruise=0
        flags = (1 << 0) | (1 << 2) | (2 << 4)
        raw = b"\xBB\x66" + struct.pack("<hhbB", 42, -1, 65, flags) + b"\x66\xBB"
        telem = NanoTelemetry.decode(raw, timestamp=123.4)
        self.assertIsNotNone(telem)
        assert telem is not None
        self.assertEqual(telem.front_cm, 42)
        self.assertEqual(telem.rear_cm, -1)
        self.assertEqual(telem.output_percent, 65)
        self.assertEqual(telem.gear, 1)
        self.assertTrue(telem.ready)
        self.assertFalse(telem.blocked)
        self.assertTrue(telem.auto_mode)
        self.assertFalse(telem.cruise_on)


class TestWheelValidation(unittest.TestCase):
    def test_rejects_reserved_nano_buttons(self):
        with open(ROOT / "config.json", "r", encoding="utf-8") as f:
            cfg = json.load(f)["wheel"]
        for bad_btn in (1, 2, 9, 10):
            bad_cfg = dict(cfg, auto_button=bad_btn)
            with self.assertRaises(ValueError):
                T98WheelReader(bad_cfg)


class TestSignReader(unittest.TestCase):
    def setUp(self):
        with open(ROOT / "config.json", "r", encoding="utf-8") as f:
            self.cfg = json.load(f)["sign_reader"]

    def test_speed_mapping_interpolation(self):
        smap = {int(k): float(v) for k, v in self.cfg["speed_to_percent"].items()}
        self.assertAlmostEqual(map_speed_to_percent(30, smap), 52.0)
        self.assertAlmostEqual(map_speed_to_percent(50, smap), 68.0)
        self.assertAlmostEqual(map_speed_to_percent(40, smap), 60.0)
        self.assertAlmostEqual(map_speed_to_percent(35, smap), 56.0)

    def test_color_agnostic_printed_cards(self):
        reader = SpeedSignReader(self.cfg)
        cases = [
            ("30", (245, 245, 245), (20, 20, 20), 4),       # Black border white card
            ("50", (230, 250, 255), (210, 90, 20), 6),      # Blue border light card
            ("80", (245, 245, 245), (0, 0, 0), 0),          # Borderless plain paper card
        ]
        for text, bg, border, thick in cases:
            reader.reset_active_speed()
            frame = make_printed_speed_card(text, bg_color=bg, border_color=border, border_thickness=thick)
            # Temporal voting requires confirm_hits=2 frames
            reader.process_frame_sync(frame)
            state = reader.process_frame_sync(frame)
            self.assertEqual(
                state.active_speed,
                int(text),
                f"Failed to read speed '{text}' using backend '{state.backend_name}' (dets={state.detections})",
            )


class TestObstacleAvoidance(unittest.TestCase):
    def setUp(self):
        with open(ROOT / "config.json", "r", encoding="utf-8") as f:
            self.cfg = json.load(f)["obstacle_avoidance"]

    def test_cruise_when_clear(self):
        planner = ObstacleAvoidancePlanner(self.cfg)
        dec = planner.plan(
            target_speed_percent=68.0,
            front_cm=120,
            override_boxes=[],
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
        )
        self.assertEqual(dec.state, "CRUISE")
        self.assertAlmostEqual(dec.steer_norm, 0.0, places=3)
        self.assertAlmostEqual(dec.throttle_percent, 68.0, places=1)
        self.assertFalse(dec.brake)

    def test_dodges_toward_clearer_side(self):
        planner = ObstacleAvoidancePlanner(self.cfg)
        # Center + Right blocked -> should steer LEFT (negative)
        obs = [
            ObstacleBox(label="chair", confidence=0.88, bbox=(260, 200, 520, 440), danger=0.80),
        ]
        dec = planner.plan(
            target_speed_percent=70.0,
            front_cm=80,
            override_boxes=obs,
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
        )
        self.assertEqual(dec.state, "AVOID_LEFT")
        self.assertLess(dec.steer_norm, -0.1)
        self.assertFalse(dec.brake)

        # Now reset and block Left + Center -> should steer RIGHT (positive)
        planner.reset()
        obs_l = [
            ObstacleBox(label="box", confidence=0.85, bbox=(60, 200, 380, 440), danger=0.80),
        ]
        dec_r = planner.plan(
            target_speed_percent=70.0,
            front_cm=80,
            override_boxes=obs_l,
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
        )
        self.assertEqual(dec_r.state, "AVOID_RIGHT")
        self.assertGreater(dec_r.steer_norm, 0.1)

    def test_ignores_speed_sign_as_obstacle(self):
        planner = ObstacleAvoidancePlanner(self.cfg)
        sign_box = (240, 120, 400, 280)
        obs = [ObstacleBox(label="book", confidence=0.70, bbox=sign_box, danger=0.50)]
        dec = planner.plan(
            target_speed_percent=60.0,
            front_cm=100,
            sign_boxes=[sign_box],
            override_boxes=obs,
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
        )
        self.assertEqual(dec.state, "CRUISE")
        self.assertEqual(len(dec.obstacles), 0)

    def test_ultrasonic_emergency_escape_and_rear_stop(self):
        planner = ObstacleAvoidancePlanner(self.cfg)
        # Front blocked at 15cm, rear clear -> REVERSE_ESCAPE
        dec = planner.plan(
            target_speed_percent=60.0,
            front_cm=15,
            rear_cm=90,
            override_boxes=[],
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
            now=100.0,
        )
        self.assertEqual(dec.state, "REVERSE_ESCAPE")
        self.assertTrue(dec.reverse)

        # Next tick: rear suddenly blocked at 12cm -> STOP immediately
        dec2 = planner.plan(
            target_speed_percent=60.0,
            front_cm=15,
            rear_cm=12,
            override_boxes=[],
            override_floor_risks=[0, 0, 0, 0, 0],
            frame_width=640,
            now=100.1,
        )
        self.assertEqual(dec2.state, "STOP")
        self.assertTrue(dec2.brake)
        self.assertFalse(dec2.reverse)


if __name__ == "__main__":
    unittest.main(verbosity=2)
