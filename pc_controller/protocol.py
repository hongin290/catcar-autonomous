"""
Binary packet protocol compatible with:
  - WCL-INU/NRF24L01_T98_Arduino_Wireless_Communication (14-byte T98 frame)
  - CatCar Arduino Nano (nano_catcar_auto.ino) + ESP32-CAM bridge (esp32_cam_bridge.ino)
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional

CTRL_START = b"\xAA\x55"
CTRL_END = b"\x55\xAA"
CTRL_PACKET_SIZE = 14

TELEM_START = b"\xBB\x66"
TELEM_END = b"\x66\xBB"
TELEM_PACKET_SIZE = 10

# Unused upper bits in the 16-bit T98 button bitmask (buttons 1..13 use bits 0..12)
AUTO_MODE_MASK = 0x8000
AUTO_REV_MASK = 0x4000
T98_BUTTONS_MASK = 0x1FFF


@dataclass
class ControlPacket:
    steer: int = 32768        # 0..65535 (32768 = center)
    brake: int = 0            # 0..65535
    accel: int = 0            # 0..65535
    buttons: int = 0          # bit 0..12 = T98 btn 1..13; bit 15 = AUTO; bit 14 = AUTO_REV
    pov: int = 0xFFFF         # 0xFFFF neutral (in AUTO mode: recognized sign speed for LCD)

    def encode(self) -> bytes:
        steer = max(0, min(65535, int(self.steer)))
        brake = max(0, min(65535, int(self.brake)))
        accel = max(0, min(65535, int(self.accel)))
        buttons = max(0, min(65535, int(self.buttons)))
        pov = max(0, min(65535, int(self.pov)))
        return CTRL_START + struct.pack("<5H", steer, brake, accel, buttons, pov) + CTRL_END

    @classmethod
    def decode(cls, data: bytes) -> Optional["ControlPacket"]:
        if len(data) != CTRL_PACKET_SIZE:
            return None
        if data[:2] != CTRL_START or data[12:14] != CTRL_END:
            return None
        steer, brake, accel, buttons, pov = struct.unpack("<5H", data[2:12])
        return cls(steer=steer, brake=brake, accel=accel, buttons=buttons, pov=pov)


@dataclass
class NanoTelemetry:
    front_cm: int = -1        # -1 if no echo / rear mode
    rear_cm: int = -1         # -1 if no echo / forward mode
    output_percent: int = 0   # -100..100
    gear: int = 0             # -1=R, 0=N, 1..3
    ready: bool = False
    blocked: bool = False
    auto_mode: bool = False
    cruise_on: bool = False
    touch_wagging: bool = False
    timestamp: float = 0.0

    @classmethod
    def decode(cls, data: bytes, timestamp: float = 0.0) -> Optional["NanoTelemetry"]:
        if len(data) != TELEM_PACKET_SIZE:
            return None
        if data[:2] != TELEM_START or data[8:10] != TELEM_END:
            return None
        front_cm, rear_cm, output_pct, flags = struct.unpack("<hhbB", data[2:8])
        gear_code = (flags >> 4) & 0x07
        gear = gear_code - 1  # 0->-1(R), 1->0(N), 2->1, 3->2, 4->3
        return cls(
            front_cm=front_cm,
            rear_cm=rear_cm,
            output_percent=output_pct,
            gear=gear,
            ready=bool(flags & (1 << 0)),
            blocked=bool(flags & (1 << 1)),
            auto_mode=bool(flags & (1 << 2)),
            cruise_on=bool(flags & (1 << 3)),
            touch_wagging=bool(flags & (1 << 7)),
            timestamp=timestamp,
        )


def percent_to_uint16(percent: float) -> int:
    """Convert 0..100% throttle to 0..65535 uint16."""
    clamped = max(0.0, min(100.0, float(percent)))
    return int(round(clamped * 65535.0 / 100.0))


def steer_norm_to_uint16(steer_norm: float) -> int:
    """
    Convert normalized steering (-1.0 = full left, 0.0 = center, +1.0 = full right)
    to raw uint16 (0..65535). Note that Nano applies STEER_REVERSED internally
    matching the T98 wheel convention (0=left, 65535=right).
    """
    clamped = max(-1.0, min(1.0, float(steer_norm)))
    return int(round((clamped + 1.0) * 0.5 * 65535.0))
