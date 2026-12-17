"""
CatCar macOS Sound Engine (CoreAudio via /usr/bin/afplay)

Reproduces all 13 CatCar speaker MP3 sound effects directly on MacBook speakers:
  - 01_ready.mp3                : Startup / Nano Ready (야옹~)
  - 02_touch_meow.mp3           : Petting reaction 1 (냐옹)
  - 03_reverse_beep.mp3         : Reverse entry beep (삐)
  - 04_obstacle.mp3             : Obstacle emergency stop (화난 야옹)
  - 05_cruise_on.mp3            : Auto / Cruise ON (띠링 ↑)
  - 06_cruise_off.mp3           : Auto / Cruise OFF (띠링 ↓)
  - 07_horn.mp3                 : Horn (빵빵)
  - 08_purr.mp3                 : 3x continuous pet purr (골골골)
  - 09_mrrp.mp3                 : Petting reaction 2 (야옹+으르렁)
  - 10_rear_beep_slow.mp3       : Rear radar >= 60cm (느린 삐)
  - 11_rear_beep_mid.mp3        : Rear radar 40~60cm (중간 삐)
  - 12_rear_beep_fast.mp3       : Rear radar 25~40cm (빠른 삐)
  - 13_rear_beep_continuous.mp3 : Rear radar < 25cm (연속 경고음)
"""

from __future__ import annotations

import random
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Optional


TRACK_FILES: Dict[str, str] = {
    "ready": "01_ready.mp3",
    "touch": "02_touch_meow.mp3",
    "reverse_entry": "03_reverse_beep.mp3",
    "obstacle": "04_obstacle.mp3",
    "cruise_on": "05_cruise_on.mp3",
    "cruise_off": "06_cruise_off.mp3",
    "horn": "07_horn.mp3",
    "purr": "08_purr.mp3",
    "mrrp": "09_mrrp.mp3",
    "rear_slow": "10_rear_beep_slow.mp3",
    "rear_mid": "11_rear_beep_mid.mp3",
    "rear_fast": "12_rear_beep_fast.mp3",
    "rear_close": "13_rear_beep_continuous.mp3",
}


class CatCarSoundEngine:
    def __init__(self, sounds_dir: Path, volume: float = 0.85):
        self.sounds_dir = sounds_dir
        self._volume = max(0.0, min(1.0, float(volume)))
        self._muted = False
        self._lock = threading.Lock()

        self._sfx_proc: Optional[subprocess.Popen] = None
        self._rear_proc: Optional[subprocess.Popen] = None
        self._rear_track: Optional[str] = None
        self._last_sfx_ts: Dict[str, float] = {}

        # Petting combo state (matches Nano PET_WINDOW_MS=3000, PET_COUNT_FOR_PURR=3)
        self._pet_count = 0
        self._last_pet_ts = 0.0

    @property
    def muted(self) -> bool:
        with self._lock:
            return self._muted

    @property
    def volume(self) -> float:
        with self._lock:
            return self._volume

    def set_muted(self, muted: bool) -> bool:
        with self._lock:
            self._muted = bool(muted)
            if self._muted:
                self._stop_proc_locked("sfx")
                self._stop_proc_locked("rear")
                self._rear_track = None
            return self._muted

    def toggle_mute(self) -> bool:
        with self._lock:
            self._muted = not self._muted
            if self._muted:
                self._stop_proc_locked("sfx")
                self._stop_proc_locked("rear")
                self._rear_track = None
            return self._muted

    def set_volume(self, vol: float) -> float:
        with self._lock:
            self._volume = max(0.0, min(1.0, float(vol)))
            return self._volume

    def _track_path(self, key: str) -> Optional[Path]:
        fname = TRACK_FILES.get(key)
        if not fname:
            return None
        p = self.sounds_dir / fname
        return p if p.exists() else None

    def _stop_proc_locked(self, channel: str) -> None:
        proc = self._sfx_proc if channel == "sfx" else self._rear_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        if channel == "sfx":
            self._sfx_proc = None
        else:
            self._rear_proc = None

    def _spawn_afplay(self, path: Path, volume: float) -> Optional[subprocess.Popen]:
        try:
            return subprocess.Popen(
                ["/usr/bin/afplay", "-v", f"{volume:.2f}", str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            return None

    def play(self, key: str, min_gap_sec: float = 0.15, interrupt: bool = True) -> bool:
        path = self._track_path(key)
        if path is None:
            return False
        now = time.time()
        with self._lock:
            if self._muted:
                return False
            last = self._last_sfx_ts.get(key, 0.0)
            if now - last < min_gap_sec:
                return False
            self._last_sfx_ts[key] = now
            if interrupt:
                self._stop_proc_locked("sfx")
            self._sfx_proc = self._spawn_afplay(path, self._volume)
            return self._sfx_proc is not None

    def trigger_pet(self) -> str:
        """Simulate petting the cat car (1~2x: meow/mrrp, 3x within 3s: purr!)."""
        now = time.time()
        if now - self._last_pet_ts <= 3.0:
            self._pet_count += 1
        else:
            self._pet_count = 1
        self._last_pet_ts = now

        if self._pet_count >= 3:
            self._pet_count = 0
            self.play("purr", min_gap_sec=0.3, interrupt=True)
            return "=^.^= 골골골~ (Purr)"
        else:
            choice = random.choice(["touch", "mrrp"])
            self.play(choice, min_gap_sec=0.25, interrupt=True)
            return "=^.^= 냐옹~"

    def update_rear_radar(self, in_reverse: bool, rear_cm: int) -> None:
        """
        Continuously manage rear parking sensor warning beeps while in R gear.
        Automatically selects slow/mid/fast/continuous track based on rear_cm,
        and stops immediately when leaving R gear.
        """
        with self._lock:
            if not in_reverse or self._muted:
                if self._rear_proc is not None:
                    self._stop_proc_locked("rear")
                self._rear_track = None
                return

            if rear_cm > 0 and rear_cm < 25:
                desired = "rear_close"
            elif rear_cm > 0 and rear_cm < 40:
                desired = "rear_fast"
            elif rear_cm > 0 and rear_cm < 60:
                desired = "rear_mid"
            else:
                desired = "rear_slow"

            proc_alive = (self._rear_proc is not None) and (self._rear_proc.poll() is None)
            if desired != self._rear_track or not proc_alive:
                self._stop_proc_locked("rear")
                path = self._track_path(desired)
                if path is not None:
                    self._rear_proc = self._spawn_afplay(path, self._volume * 0.85)
                    self._rear_track = desired

    def stop_all(self) -> None:
        with self._lock:
            self._stop_proc_locked("sfx")
            self._stop_proc_locked("rear")
            self._rear_track = None
