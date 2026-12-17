"""
Virtual CatCar Physics, Demo Mode Scenario Engine & 2.5D Road Renderer.
Allows full testing of the Digital Cockpit, Speed Sign Control, Obstacle Avoidance,
Gear Shifting, Ultrasonic Parking Radar, and Sounds WITHOUT any physical car or ESP32.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import cv2
import numpy as np

from obstacle_avoidance import ObstacleBox
from sign_reader import SignDetection, map_speed_to_percent


@dataclass
class VirtualObstacle:
    lane: float         # -1.0 (left) .. 0.0 (center) .. +1.0 (right)
    distance_m: float   # 0.2m .. 12.0m ahead
    label: str
    width: float = 0.42


@dataclass
class VirtualSign:
    speed: int
    distance_m: float   # 0.5m .. 12.0m ahead
    side: float = 0.85  # right roadside


class VirtualCarSimulator:
    """
    Lightweight real-time vehicle + road simulator for:
      - Demo Mode: scripted & looping speed signs + obstacles to showcase autonomous driving
      - Keyboard Virtual Drive Mode: drive with WASD / Arrows + Q/E gears without hardware
    """

    def __init__(self):
        self.gear: int = 0              # -1=R, 0=N, 1..3
        self.output_percent: float = 0.0  # -60..100
        self.steer_norm: float = 0.0    # -1..+1
        self.car_x: float = 0.0         # lateral road position -1.0..+1.0
        self.road_phase: float = 0.0    # scrolling road distance (meters)
        self.front_cm: int = 120
        self.rear_cm: int = 120
        self.manual_front_cm: Optional[int] = None
        self.manual_rear_cm: Optional[int] = None
        self.blocked: bool = False
        self.scenario: str = "mixed"    # mixed | highway | slalom | parking

        self.obstacles: List[VirtualObstacle] = []
        self.signs: List[VirtualSign] = []
        self._last_step = time.time()
        self._spawn_timer = 0.0
        self._sign_cycle_idx = 0
        self._sign_sequence = [30, 50, 80, 40, 20, 60]
        self._obs_cycle_idx = 0
        self._seed_scenario("mixed")

    def _seed_scenario(self, scenario: str) -> None:
        self.scenario = scenario
        self.obstacles.clear()
        self.signs.clear()
        self.car_x = 0.0
        self.blocked = False
        if scenario == "mixed":
            self.signs.append(VirtualSign(speed=50, distance_m=5.5))
            self.obstacles.append(VirtualObstacle(lane=0.0, distance_m=8.0, label="cone"))
        elif scenario == "slalom":
            self.signs.append(VirtualSign(speed=30, distance_m=4.5))
            self.obstacles.append(VirtualObstacle(lane=0.05, distance_m=6.0, label="box"))
            self.obstacles.append(VirtualObstacle(lane=-0.45, distance_m=10.5, label="chair"))
        elif scenario == "highway":
            self.signs.append(VirtualSign(speed=80, distance_m=4.5))
        elif scenario == "parking":
            self.gear = -1
            self.manual_rear_cm = 55

    def set_scenario(self, scenario: str) -> None:
        self._seed_scenario(scenario)

    def inject_sign(self, speed: int) -> None:
        self.signs.insert(0, VirtualSign(speed=int(speed), distance_m=3.6))

    def inject_obstacle(self, lane: float = 0.0, label: str = "box") -> None:
        self.obstacles.append(VirtualObstacle(lane=max(-0.85, min(0.85, lane)), distance_m=5.5, label=label))

    def shift_gear(self, delta: int) -> int:
        self.gear = max(-1, min(3, self.gear + delta))
        return self.gear

    def set_gear(self, gear: int) -> int:
        self.gear = max(-1, min(3, int(gear)))
        return self.gear

    def step(
        self,
        dt: float,
        auto_active: bool,
        demo_mode: bool,
        steer_cmd: float,
        throttle_pct: float,
        brake_pct: float,
        reverse_cmd: bool,
    ) -> Tuple[List[ObstacleBox], List[SignDetection], List[float]]:
        dt = max(0.005, min(0.1, dt))

        # Smooth steering response
        self.steer_norm += (max(-1.0, min(1.0, steer_cmd)) - self.steer_norm) * min(1.0, dt * 10.0)

        # Compute target motor output from gear / auto mode
        if brake_pct > 20.0:
            target_out = 0.0
        elif auto_active:
            self.gear = -1 if reverse_cmd else 1
            target_out = -throttle_pct if reverse_cmd else throttle_pct
        else:
            if self.gear == 0:
                target_out = 0.0
            elif self.gear == -1:
                target_out = -(20.0 + (throttle_pct / 100.0) * 40.0) if throttle_pct > 2.0 else 0.0
            else:
                g_min = [40.0, 60.0, 80.0][self.gear - 1]
                g_max = [60.0, 80.0, 100.0][self.gear - 1]
                target_out = g_min + (throttle_pct / 100.0) * (g_max - g_min) if throttle_pct > 2.0 else 0.0

        # Smooth acceleration, crisp braking
        if brake_pct > 20.0:
            rate = 180.0
        elif abs(target_out) > abs(self.output_percent):
            rate = 75.0
        else:
            rate = 110.0

        diff = target_out - self.output_percent
        step_amt = rate * dt
        if abs(diff) <= step_amt:
            self.output_percent = target_out
        else:
            self.output_percent += math.copysign(step_amt, diff)

        # Convert motor % to virtual speed (m/s)
        speed_mps = (self.output_percent / 100.0) * 4.2
        self.road_phase += speed_mps * dt

        # Lateral position drifts with steer while moving, softly recenters on empty road
        if abs(speed_mps) > 0.08:
            self.car_x += self.steer_norm * abs(speed_mps) * 0.42 * dt
        else:
            self.car_x *= (1.0 - min(1.0, dt * 0.5))
        self.car_x = max(-0.92, min(0.92, self.car_x))

        # Advance virtual signs & obstacles
        for ob in self.obstacles:
            ob.distance_m -= speed_mps * dt
        for sg in self.signs:
            sg.distance_m -= speed_mps * dt

        self.obstacles = [o for o in self.obstacles if -0.5 < o.distance_m < 18.0]
        self.signs = [s for s in self.signs if 0.3 < s.distance_m < 18.0]

        # Demo spawner keeps fresh signs and obstacles arriving smoothly
        if demo_mode and self.scenario != "parking":
            self._spawn_timer += dt
            if self._spawn_timer >= 2.6:
                self._spawn_timer = 0.0
                if len(self.signs) == 0:
                    spd = self._sign_sequence[self._sign_cycle_idx % len(self._sign_sequence)]
                    self._sign_cycle_idx += 1
                    self.signs.append(VirtualSign(speed=spd, distance_m=10.5))
                if self.scenario in ("mixed", "slalom") and len(self.obstacles) < 2:
                    lanes = [0.0, -0.35, 0.35, 0.1, -0.15]
                    labels = ["cone", "box", "chair", "bottle", "person"]
                    idx = self._obs_cycle_idx
                    self._obs_cycle_idx += 1
                    self.obstacles.append(
                        VirtualObstacle(
                            lane=lanes[idx % len(lanes)],
                            distance_m=10.0 + (idx % 3) * 1.2,
                            label=labels[idx % len(labels)],
                        )
                    )
        elif demo_mode and self.scenario == "parking":
            # Oscillate rear distance smoothly between 18cm and 80cm to demo all parking beep tiers
            wave = 0.5 + 0.5 * math.sin(time.time() * 0.9)
            self.rear_cm = int(16 + wave * 64)
            self.front_cm = 120

        # Project obstacles & signs into 640x480 camera boxes + compute ultrasonic front_cm
        w, h = 640, 480
        obs_boxes: List[ObstacleBox] = []
        sector_risks = [0.0] * 5
        closest_front_cm = 150

        for ob in self.obstacles:
            if ob.distance_m <= 0.25 or ob.distance_m > 11.0:
                continue
            rel_x = ob.lane - self.car_x
            # Perspective projection
            scale = 1.6 / max(0.45, ob.distance_m)
            cx = int(w * 0.5 + rel_x * w * 0.42 * min(1.8, scale * 1.4))
            bw = int(max(30, min(260, ob.width * 240 * scale)))
            bh = int(max(34, min(280, 0.65 * 240 * scale)))
            horizon_y = int(h * 0.40)
            y2 = int(min(h - 6, horizon_y + (h - horizon_y) * min(1.0, 1.35 / max(0.5, ob.distance_m))))
            y1 = max(20, y2 - bh)
            x1 = max(0, cx - bw // 2)
            x2 = min(w - 1, cx + bw // 2)

            danger = max(0.0, min(1.0, (1.0 - (ob.distance_m - 0.8) / 7.0)))
            obs_boxes.append(ObstacleBox(label=ob.label, confidence=0.92, bbox=(x1, y1, x2, y2), danger=danger))

            sec_w = w / 5.0
            s0 = max(0, min(4, int(x1 / sec_w)))
            s1 = max(0, min(4, int(x2 / sec_w)))
            for s in range(s0, s1 + 1):
                sector_risks[s] = max(sector_risks[s], danger)

            if abs(rel_x) < 0.32:
                cm = int(max(12, min(150, ob.distance_m * 35.0)))
                if cm < closest_front_cm:
                    closest_front_cm = cm

        sign_dets: List[SignDetection] = []
        for sg in self.signs:
            if 1.0 <= sg.distance_m <= 7.5:
                scale = 1.5 / max(0.7, sg.distance_m)
                cx = int(w * 0.5 + (sg.side - self.car_x * 0.6) * w * 0.36 * min(1.5, scale))
                sz = int(max(36, min(110, 68 * scale)))
                cy = int(h * 0.35 + (1.0 - min(1.0, sg.distance_m / 9.0)) * 35)
                x1, y1 = max(0, cx - sz // 2), max(10, cy - sz // 2)
                x2, y2 = min(w - 1, cx + sz // 2), min(h - 1, cy + sz // 2)
                sign_dets.append(SignDetection(speed=sg.speed, confidence=0.98, bbox=(x1, y1, x2, y2), raw_text=str(sg.speed)))

        if self.manual_front_cm is not None:
            self.front_cm = self.manual_front_cm
        elif self.scenario != "parking":
            self.front_cm = closest_front_cm if closest_front_cm <= 100 else -1

        if self.manual_rear_cm is not None:
            self.rear_cm = self.manual_rear_cm
        elif self.scenario != "parking":
            self.rear_cm = -1 if self.gear != -1 else 65

        self.blocked = (self.gear >= 1 and 0 < self.front_cm <= 20) or (self.gear == -1 and 0 < self.rear_cm <= 15)
        if self.blocked:
            self.output_percent = 0.0

        return obs_boxes, sign_dets, sector_risks

    def render_road_frame(self, obs_boxes: List[ObstacleBox], sign_dets: List[SignDetection]) -> np.ndarray:
        """Render a crisp, matte OEM-style 2.5D ADAS virtual road canvas (640x480 BGR)."""
        w, h = 640, 480
        horizon = int(h * 0.40)
        img = np.zeros((h, w, 3), dtype=np.uint8)

        # Subtle vertical dusk-graphite sky gradient
        for y in range(horizon):
            t = y / float(max(1, horizon))
            c_b = int(20 + t * 14)
            c_g = int(17 + t * 12)
            c_r = int(14 + t * 10)
            img[y, :] = (c_b, c_g, c_r)

        # Matte asphalt ground plane
        for y in range(horizon, h):
            t = (y - horizon) / float(max(1, h - horizon))
            c = int(22 + t * 14)
            img[y, :] = (c + 3, c + 1, c)

        # Horizon hairline
        cv2.line(img, (0, horizon), (w, horizon), (52, 58, 68), 1)

        # Perspective road polygon shifted by -car_x
        shift_px = int(-self.car_x * 165)
        vanish_x = w // 2 + int(self.steer_norm * 45)
        road_poly = np.array([
            [vanish_x - 38, horizon],
            [vanish_x + 38, horizon],
            [w // 2 + 290 + shift_px, h],
            [w // 2 - 290 + shift_px, h],
        ], dtype=np.int32)
        cv2.fillPoly(img, [road_poly], (34, 32, 30))

        # Road edge lines
        cv2.line(img, (vanish_x - 38, horizon), (w // 2 - 290 + shift_px, h), (105, 112, 124), 2, cv2.LINE_AA)
        cv2.line(img, (vanish_x + 38, horizon), (w // 2 + 290 + shift_px, h), (105, 112, 124), 2, cv2.LINE_AA)

        # Scrolling center dashed lane markers
        dash_spacing = 2.0
        offset = self.road_phase % dash_spacing
        for k in range(1, 10):
            d0 = k * dash_spacing - offset
            d1 = d0 + 0.85
            if d0 < 0.4:
                continue
            p0 = min(1.0, 1.35 / d0)
            p1 = min(1.0, 1.35 / d1)
            y0 = int(horizon + (h - horizon) * p0)
            y1 = int(horizon + (h - horizon) * p1)
            x0 = int(vanish_x + (w // 2 + shift_px - vanish_x) * p0)
            x1 = int(vanish_x + (w // 2 + shift_px - vanish_x) * p1)
            cv2.line(img, (x0, y0), (x1, y1), (72, 148, 215), max(1, int(p0 * 4)), cv2.LINE_AA)

        # Draw virtual roadside speed limit signs
        for sd in sign_dets:
            x1, y1, x2, y2 = sd.bbox
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            r = max(16, (x2 - x1) // 2)
            # Sign pole
            cv2.line(img, (cx, y2), (cx, min(h - 1, y2 + int(r * 2.2))), (110, 116, 126), 3, cv2.LINE_AA)
            # Clean printed white card with dark text
            cv2.rectangle(img, (x1, y1), (x2, y2), (242, 244, 248), -1)
            cv2.rectangle(img, (x1, y1), (x2, y2), (65, 72, 84), 2)
            font_scale = max(0.55, (x2 - x1) / 72.0)
            txt = str(sd.speed)
            (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 2)
            cv2.putText(img, txt, (cx - tw // 2, cy + th // 2), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (20, 22, 26), 2, cv2.LINE_AA)

        # Draw virtual 3D-style obstacles
        for ob in sorted(obs_boxes, key=lambda b: b.bbox[3]):
            x1, y1, x2, y2 = ob.bbox
            fill = (42, 68, 205) if ob.danger >= 0.70 else (45, 132, 215)
            cv2.rectangle(img, (x1, y1), (x2, y2), fill, -1)
            cv2.rectangle(img, (x1, y1), (x2, y2), (215, 222, 232), 2)

        return img
