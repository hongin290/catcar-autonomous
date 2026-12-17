"""
Cross-platform (macOS + Windows) T98 Racing Wheel input reader via pygame (SDL2).
Strictly handles Autonomous Mode toggle ONLY via the configured T98 wheel button.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Prevent SDL2 from spawning AudioQueue / Cocoa video threads that corrupt malloc on macOS 27+
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")

try:
    import pygame
    HAS_PYGAME = True
except ImportError:
    HAS_PYGAME = False


@dataclass
class WheelState:
    connected: bool = False
    name: str = "Not Connected"
    steer: int = 32768             # 0..65535
    brake: int = 0                 # 0..65535
    accel: int = 0                 # 0..65535
    buttons: int = 0               # bitmask (bits 0..12 = buttons 1..13)
    pov: int = 0xFFFF              # 0xFFFF neutral
    pressed_list: List[int] = field(default_factory=list)
    raw_axes: List[float] = field(default_factory=list)
    auto_toggle_edge: bool = False  # True ONLY on rising edge of configured T98 auto_button


class T98WheelReader:
    """Reads Thrustmaster T98 (or any HID racing wheel) via SDL2/pygame."""

    def __init__(self, wheel_cfg: Dict):
        self.cfg = dict(wheel_cfg)
        self.auto_button = int(self.cfg.get("auto_button", 3))
        reserved = set(int(x) for x in self.cfg.get("reserved_buttons", [1, 2, 9, 10]))
        if self.auto_button in reserved:
            raise ValueError(
                f"auto_button={self.auto_button} conflicts with Nano reserved buttons {sorted(reserved)}. "
                f"Pick an unused T98 button (e.g., 3, 4, 5, 6, 7, 8, 11, 12, 13)."
            )

        self._joy = None
        self._last_scan = 0.0
        self._prev_auto_pressed = False
        self._initialized = False

        if HAS_PYGAME:
            # Dummy video + dummy audio avoids SDL2 AudioQueue / Cocoa malloc corruption on macOS 27+
            pygame.display.init()
            pygame.joystick.init()
            self._initialized = True
            self._scan_joystick()

    def _scan_joystick(self) -> None:
        if not self._initialized:
            return
        # Never call joystick.quit()/init() repeatedly — SDL2 hotplug updates via event.pump()
        count = pygame.joystick.get_count()
        if count > 0:
            # Prefer a device with "T98", "Thrustmaster", or "Wheel" in its name
            chosen_idx = 0
            for idx in range(count):
                j = pygame.joystick.Joystick(idx)
                j.init()
                name_l = j.get_name().lower()
                if any(k in name_l for k in ("t98", "thrustmaster", "wheel", "racing")):
                    chosen_idx = idx
                    break
            self._joy = pygame.joystick.Joystick(chosen_idx)
            self._joy.init()
        else:
            self._joy = None

    @staticmethod
    def _axis_to_u16(val: float, invert: bool, resting_high: bool = False, is_steer: bool = False) -> int:
        # SDL2 joystick axis is in [-1.0, +1.0]
        v = max(-1.0, min(1.0, float(val)))
        if is_steer:
            if invert:
                v = -v
            return int(round((v + 1.0) * 0.5 * 65535.0))

        # Pedals: on many racing wheels, released is +1.0 and pressed is -1.0 (resting_high=True)
        # or released is -1.0 and pressed is +1.0 (resting_high=False)
        if resting_high:
            norm = (1.0 - v) * 0.5
        else:
            norm = (v + 1.0) * 0.5
        if invert and not resting_high:
            norm = 1.0 - norm
        return int(round(max(0.0, min(1.0, norm)) * 65535.0))

    @staticmethod
    def _hat_to_pov(hat_x: int, hat_y: int) -> int:
        # DirectInput-style POV hundredths of degree (0=Up, 9000=Right, 18000=Down, 27000=Left)
        mapping = {
            (0, 1): 0,
            (1, 1): 4500,
            (1, 0): 9000,
            (1, -1): 13500,
            (0, -1): 18000,
            (-1, -1): 22500,
            (-1, 0): 27000,
            (-1, 1): 31500,
        }
        return mapping.get((hat_x, hat_y), 0xFFFF)

    def poll(self) -> WheelState:
        state = WheelState()
        if not self._initialized:
            return state

        pygame.event.pump()

        now = time.time()
        if self._joy is None:
            if now - self._last_scan > 2.0:
                self._last_scan = now
                self._scan_joystick()
            self._prev_auto_pressed = False
            return state

        try:
            if not self._joy.get_init():
                self._joy = None
                return state

            num_axes = self._joy.get_numaxes()
            num_buttons = self._joy.get_numbuttons()
            num_hats = self._joy.get_numhats()

            raw_axes = [self._joy.get_axis(i) for i in range(num_axes)]
            state.connected = True
            state.name = self._joy.get_name()
            state.raw_axes = raw_axes

            steer_idx = int(self.cfg.get("steer_axis", 0))
            accel_idx = int(self.cfg.get("accel_axis", 1))
            brake_idx = int(self.cfg.get("brake_axis", 2))

            if steer_idx < num_axes:
                state.steer = self._axis_to_u16(
                    raw_axes[steer_idx],
                    invert=bool(self.cfg.get("steer_invert", False)),
                    is_steer=True,
                )

            if accel_idx < num_axes:
                state.accel = self._axis_to_u16(
                    raw_axes[accel_idx],
                    invert=bool(self.cfg.get("accel_invert", False)),
                    resting_high=bool(self.cfg.get("accel_resting_high", True)),
                )

            if brake_idx < num_axes:
                state.brake = self._axis_to_u16(
                    raw_axes[brake_idx],
                    invert=bool(self.cfg.get("brake_invert", False)),
                    resting_high=bool(self.cfg.get("brake_resting_high", True)),
                )

            buttons_mask = 0
            pressed_list: List[int] = []
            for idx in range(min(num_buttons, 13)):
                if self._joy.get_button(idx):
                    btn_num = idx + 1  # 1-indexed matching WCL-INU T98 convention
                    buttons_mask |= (1 << idx)
                    pressed_list.append(btn_num)
            state.buttons = buttons_mask
            state.pressed_list = pressed_list

            if num_hats > 0:
                hx, hy = self._joy.get_hat(0)
                state.pov = self._hat_to_pov(hx, hy)

            # Strictly detect rising edge of configured T98 Auto Mode button
            auto_pressed = self.auto_button in pressed_list
            state.auto_toggle_edge = auto_pressed and not self._prev_auto_pressed
            self._prev_auto_pressed = auto_pressed

        except Exception:
            self._joy = None
            self._prev_auto_pressed = False
            state.connected = False

        return state

    def close(self) -> None:
        if self._initialized:
            try:
                pygame.joystick.quit()
                pygame.quit()
            except Exception:
                pass
            self._initialized = False


def run_calibration_wizard(config_path: Path) -> None:
    """Interactive terminal calibration wizard for T98 wheel axes & Auto Mode button."""
    if not HAS_PYGAME:
        print("[ERROR] pygame is required for T98 calibration. Install requirements first.")
        return

    with open(config_path, "r", encoding="utf-8") as f:
        full_cfg = json.load(f)
    wcfg = full_cfg["wheel"]

    pygame.init()
    pygame.joystick.init()
    if pygame.joystick.get_count() == 0:
        print("[ERROR] T98 핸들이 연결되지 않았습니다. USB를 연결한 뒤 다시 실행하세요.")
        pygame.quit()
        return

    joy = pygame.joystick.Joystick(0)
    joy.init()
    print(f"\n=== T98 핸들 캘리브레이션 ({joy.get_name()}) ===")
    print(f"축 개수: {joy.get_numaxes()} / 버튼 개수: {joy.get_numbuttons()}\n")

    def sample_axes() -> List[float]:
        pygame.event.pump()
        return [joy.get_axis(i) for i in range(joy.get_numaxes())]

    input("1) 핸들을 중앙에 놓고 두 페달에서 발을 뗀 상태에서 [Enter]를 누르세요...")
    base = sample_axes()
    print("   기준 축 값:", [round(x, 3) for x in base])

    def detect_moved_axis(prompt: str):
        print(prompt)
        best_axis = None
        best_delta = 0.0
        best_val = 0.0
        t0 = time.time()
        while time.time() - t0 < 8.0:
            cur = sample_axes()
            for i, v in enumerate(cur):
                d = abs(v - base[i])
                if d > 0.35 and d > best_delta:
                    best_delta = d
                    best_axis = i
                    best_val = v
            if best_axis is not None and time.time() - t0 > 1.2:
                break
            time.sleep(0.03)
        return best_axis, best_val

    ax_s, val_s = detect_moved_axis("2) 핸들을 오른쪽 끝까지 돌리세요...")
    if ax_s is not None:
        wcfg["steer_axis"] = ax_s
        wcfg["steer_invert"] = (val_s < base[ax_s])
        print(f"   -> 조향 축: {ax_s}, invert={wcfg['steer_invert']}")

    input("   핸들을 중앙으로 되돌린 뒤 [Enter]...")
    base = sample_axes()

    ax_a, val_a = detect_moved_axis("3) 가속 페달을 끝까지 밟으세요...")
    if ax_a is not None:
        wcfg["accel_axis"] = ax_a
        wcfg["accel_resting_high"] = (base[ax_a] > val_a)
        wcfg["accel_invert"] = False
        print(f"   -> 가속 축: {ax_a}, resting_high={wcfg['accel_resting_high']}")

    input("   페달에서 발을 뗀 뒤 [Enter]...")
    base = sample_axes()

    ax_b, val_b = detect_moved_axis("4) 브레이크 페달을 끝까지 밟으세요...")
    if ax_b is not None:
        wcfg["brake_axis"] = ax_b
        wcfg["brake_resting_high"] = (base[ax_b] > val_b)
        wcfg["brake_invert"] = False
        print(f"   -> 브레이크 축: {ax_b}, resting_high={wcfg['brake_resting_high']}")

    reserved = set(int(x) for x in wcfg.get("reserved_buttons", [1, 2, 9, 10]))
    print(f"\n5) 자율주행 ON/OFF로 사용할 T98 버튼을 누르세요 (1, 2, 9, 10번 제외)...")
    chosen_btn = None
    t0 = time.time()
    while time.time() - t0 < 15.0:
        pygame.event.pump()
        for idx in range(min(joy.get_numbuttons(), 13)):
            if joy.get_button(idx):
                btn_num = idx + 1
                if btn_num in reserved:
                    print(f"   [주의] {btn_num}번 버튼은 기어/크루즈/경적에 사용 중입니다. 다른 버튼을 누르세요.")
                    time.sleep(0.4)
                else:
                    chosen_btn = btn_num
                    break
        if chosen_btn is not None:
            break
        time.sleep(0.02)

    if chosen_btn is not None:
        wcfg["auto_button"] = chosen_btn
        print(f"   -> 자율주행 토글 버튼: {chosen_btn}번")

    full_cfg["wheel"] = wcfg
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(full_cfg, f, indent=2, ensure_ascii=False)
    print(f"\n[완료] 설정이 저장되었습니다: {config_path}")
    pygame.quit()
