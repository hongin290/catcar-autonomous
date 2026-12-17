"""
Real-time obstacle detection & reactive avoidance planner (macOS + Windows).

Combines 3 complementary layers:
  1. YOLO object detection (ultralytics YOLOv8n/YOLO11n, async worker thread)
  2. OpenCV ground-plane 5-sector visual obstacle/edge density fallback
     (catches boxes, walls, cardboard obstacles that aren't COCO classes)
  3. Arduino Nano real-time front/rear ultrasonic sensor telemetry fusion
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

try:
    from ultralytics import YOLO
    import torch
    HAS_YOLO = True
except ImportError:
    HAS_YOLO = False


@dataclass
class ObstacleBox:
    label: str
    confidence: float
    bbox: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    danger: float                    # 0.0..1.0 proximity severity


@dataclass
class AvoidanceDecision:
    state: str = "CRUISE"            # CRUISE, AVOID_LEFT, AVOID_RIGHT, SLOW, STOP, REVERSE_ESCAPE
    steer_norm: float = 0.0          # -1.0 (full left) .. +1.0 (full right)
    throttle_percent: float = 0.0    # 0..100%
    brake: bool = False
    reverse: bool = False
    sector_risks: List[float] = field(default_factory=lambda: [0.0] * 5)
    obstacles: List[ObstacleBox] = field(default_factory=list)
    yolo_active: bool = False
    reason: str = "Clear"


def _box_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(area_a + area_b - inter)


class ObstacleAvoidancePlanner:
    NUM_SECTORS = 5  # [Far-Left, Left, Center, Right, Far-Right]

    def __init__(self, cfg: Dict):
        self.cfg = dict(cfg)
        self.enabled = bool(cfg.get("enabled", True))
        self.yolo_model_name = str(cfg.get("yolo_model", "yolov8n.pt"))
        self.yolo_conf = float(cfg.get("yolo_conf", 0.35))
        self.yolo_interval = float(cfg.get("yolo_interval_sec", 0.08))
        self.use_floor_fallback = bool(cfg.get("use_visual_floor_fallback", True))
        self.floor_edge_thresh = float(cfg.get("floor_edge_threshold", 0.14))

        self.min_ground_y = float(cfg.get("min_ground_y_ratio", 0.42))
        self.caution_y = float(cfg.get("caution_y_ratio", 0.58))
        self.danger_y = float(cfg.get("danger_y_ratio", 0.78))

        self.us_stop_cm = int(cfg.get("ultrasonic_stop_cm", 22))
        self.us_slow_cm = int(cfg.get("ultrasonic_slow_cm", 58))

        self.steer_gain = float(cfg.get("steer_gain", 0.85))
        self.steer_alpha = float(cfg.get("steer_smooth_alpha", 0.32))
        self.avoid_speed_scale = float(cfg.get("avoid_speed_scale", 0.75))
        self.caution_speed_scale = float(cfg.get("caution_speed_scale", 0.55))
        self.min_moving_pct = float(cfg.get("min_moving_percent", 40.0))

        self.allow_reverse_escape = bool(cfg.get("allow_reverse_escape", True))
        self.reverse_escape_pct = float(cfg.get("reverse_escape_percent", 32.0))
        self.reverse_escape_sec = float(cfg.get("reverse_escape_sec", 0.7))
        self.ignore_classes = set(str(c).lower() for c in cfg.get("ignore_classes", []))

        # Internal state
        self._lock = threading.Lock()
        self._pending_frame: Optional[np.ndarray] = None
        self._latest_boxes: List[ObstacleBox] = []
        self._latest_floor_risks: List[float] = [0.0] * self.NUM_SECTORS
        self._frame_shape: Tuple[int, int] = (480, 640)
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._smoothed_steer: float = 0.0
        self._preferred_side: int = 0  # -1 = left, +1 = right (hysteresis memory)
        self._reverse_until: float = 0.0
        self._reverse_steer: float = 0.0

        self._model = None
        self._device = "cpu"
        self.yolo_active = False

    def _load_yolo(self) -> None:
        if not HAS_YOLO:
            return
        try:
            if torch.cuda.is_available():
                self._device = "cuda"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                self._device = "mps"
            else:
                self._device = "cpu"
            model_path = Path(self.yolo_model_name)
            if not model_path.is_absolute():
                local_candidate = Path(__file__).resolve().parent / model_path
                if local_candidate.exists():
                    model_path = local_candidate
            self._model = YOLO(str(model_path))
            self.yolo_active = True
        except Exception:
            self._model = None
            self.yolo_active = False

    def start(self) -> None:
        if not self.enabled or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def reset(self) -> None:
        self._smoothed_steer = 0.0
        self._preferred_side = 0
        self._reverse_until = 0.0

    def submit_frame(self, frame_bgr: np.ndarray) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._pending_frame = frame_bgr.copy()
            self._frame_shape = frame_bgr.shape[:2]

    def _compute_floor_risks(self, frame_bgr: np.ndarray) -> List[float]:
        """
        Estimate obstacle clutter across 5 horizontal sectors in the lower driving corridor.
        Catches non-COCO obstacles like cardboard boxes, cones, walls, or furniture legs.
        """
        if not self.use_floor_fallback:
            return [0.0] * self.NUM_SECTORS
        h, w = frame_bgr.shape[:2]
        y1 = int(h * 0.54)
        y2 = int(h * 0.94)
        roi = frame_bgr[y1:y2, :]
        if roi.size == 0:
            return [0.0] * self.NUM_SECTORS

        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blur, 60, 140)

        sec_w = max(1, w // self.NUM_SECTORS)
        risks = []
        for i in range(self.NUM_SECTORS):
            x0 = i * sec_w
            x1 = w if i == self.NUM_SECTORS - 1 else (i + 1) * sec_w
            sec = edges[:, x0:x1]
            density = float(np.mean(sec > 0))
            # Map density above floor_edge_thresh to [0..0.75] risk
            if density <= self.floor_edge_thresh:
                risk = 0.0
            else:
                risk = min(0.75, (density - self.floor_edge_thresh) / max(0.05, self.floor_edge_thresh * 1.6))
            risks.append(risk)
        return risks

    def _run_detection_once(self, frame_bgr: np.ndarray) -> Tuple[List[ObstacleBox], List[float]]:
        h, w = frame_bgr.shape[:2]
        boxes: List[ObstacleBox] = []

        if self._model is not None:
            results = self._model.predict(
                frame_bgr,
                conf=self.yolo_conf,
                imgsz=320,
                device=self._device,
                verbose=False,
            )
            if results:
                r0 = results[0]
                names = r0.names or {}
                if r0.boxes is not None:
                    for b in r0.boxes:
                        cls_id = int(b.cls[0].item())
                        label = str(names.get(cls_id, cls_id))
                        if label.lower() in self.ignore_classes:
                            continue
                        conf = float(b.conf[0].item())
                        x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
                        x1, y1 = max(0, x1), max(0, y1)
                        x2, y2 = min(w - 1, x2), min(h - 1, y2)

                        # Ignore objects completely above the ground corridor (wall/ceiling)
                        y2_ratio = y2 / max(1.0, float(h))
                        if y2_ratio < self.min_ground_y:
                            continue

                        # Danger scales with how low (close) the bottom edge is and box width
                        prox = (y2_ratio - self.min_ground_y) / max(0.05, 1.0 - self.min_ground_y)
                        width_factor = min(1.0, (x2 - x1) / (w * 0.45))
                        danger = max(0.0, min(1.0, 0.75 * prox + 0.25 * width_factor))
                        boxes.append(ObstacleBox(label=label, confidence=conf, bbox=(x1, y1, x2, y2), danger=danger))

        floor_risks = self._compute_floor_risks(frame_bgr)
        return boxes, floor_risks

    def _worker(self) -> None:
        self._load_yolo()
        while self._running:
            t0 = time.time()
            frame = None
            with self._lock:
                if self._pending_frame is not None:
                    frame = self._pending_frame
                    self._pending_frame = None
            if frame is not None:
                try:
                    boxes, floor_risks = self._run_detection_once(frame)
                    with self._lock:
                        self._latest_boxes = boxes
                        self._latest_floor_risks = floor_risks
                except Exception:
                    pass
            elapsed = time.time() - t0
            time.sleep(max(0.01, self.yolo_interval - elapsed))

    def plan(
        self,
        target_speed_percent: float,
        front_cm: int = -1,
        rear_cm: int = -1,
        sign_boxes: Optional[List[Tuple[int, int, int, int]]] = None,
        override_boxes: Optional[List[ObstacleBox]] = None,
        override_floor_risks: Optional[List[float]] = None,
        frame_width: Optional[int] = None,
        now: Optional[float] = None,
    ) -> AvoidanceDecision:
        """
        Compute smooth steering & speed command from latest YOLO obstacles,
        visual floor clearance, and Nano ultrasonic distance.
        """
        ts = time.time() if now is None else now
        sign_boxes = sign_boxes or []

        with self._lock:
            boxes = list(self._latest_boxes) if override_boxes is None else list(override_boxes)
            floor_risks = list(self._latest_floor_risks) if override_floor_risks is None else list(override_floor_risks)
            w = frame_width if frame_width is not None else self._frame_shape[1]

        # Exclude boxes that strongly overlap a recognized speed sign (unless dangerously close)
        filtered_boxes: List[ObstacleBox] = []
        for ob in boxes:
            is_sign = any(_box_iou(ob.bbox, sb) > 0.45 for sb in sign_boxes)
            if is_sign and ob.danger < 0.85:
                continue
            filtered_boxes.append(ob)

        # Project obstacles onto 5 horizontal sectors
        sector_risks = list(floor_risks)
        sec_w = max(1.0, float(w) / self.NUM_SECTORS)
        for ob in filtered_boxes:
            s0 = max(0, min(self.NUM_SECTORS - 1, int(ob.bbox[0] / sec_w)))
            s1 = max(0, min(self.NUM_SECTORS - 1, int(ob.bbox[2] / sec_w)))
            for s in range(s0, s1 + 1):
                sector_risks[s] = max(sector_risks[s], ob.danger)

        # Handle active reverse escape maneuver
        if ts < self._reverse_until:
            if rear_cm > 0 and rear_cm <= 18:
                # Rear blocked -> stop immediately
                self._reverse_until = 0.0
                return AvoidanceDecision(
                    state="STOP",
                    steer_norm=0.0,
                    throttle_percent=0.0,
                    brake=True,
                    reverse=False,
                    sector_risks=sector_risks,
                    obstacles=filtered_boxes,
                    yolo_active=self.yolo_active,
                    reason=f"Front & Rear blocked (R:{rear_cm}cm)",
                )
            return AvoidanceDecision(
                state="REVERSE_ESCAPE",
                steer_norm=self._reverse_steer,
                throttle_percent=self.reverse_escape_pct,
                brake=False,
                reverse=True,
                sector_risks=sector_risks,
                obstacles=filtered_boxes,
                yolo_active=self.yolo_active,
                reason="Backing up to clear obstacle",
            )

        # Compute left / center / right risks
        left_risk = 0.65 * sector_risks[1] + 0.35 * sector_risks[0]
        center_risk = max(sector_risks[2], 0.55 * max(sector_risks[1], sector_risks[3]))
        right_risk = 0.65 * sector_risks[3] + 0.35 * sector_risks[4]

        # Fuse ultrasonic proximity
        us_blocked = (0 < front_cm <= self.us_stop_cm)
        us_slow_factor = 1.0
        if 0 < front_cm < self.us_slow_cm:
            us_slow_factor = max(
                0.0,
                (front_cm - self.us_stop_cm) / float(max(1, self.us_slow_cm - self.us_stop_cm)),
            )

        # Completely blocked: ultrasonic emergency OR all 3 front sectors severely occupied
        vis_blocked = (center_risk >= 0.88 and left_risk >= 0.72 and right_risk >= 0.72)
        if us_blocked or vis_blocked:
            # Choose clearer side for potential reverse escape
            turn_side = -1.0 if left_risk <= right_risk else 1.0
            if self.allow_reverse_escape and (rear_cm < 0 or rear_cm > 25):
                self._reverse_until = ts + self.reverse_escape_sec
                # When backing up, steer opposite to desired forward turn so nose swings toward open space
                self._reverse_steer = -turn_side * 0.75
                return AvoidanceDecision(
                    state="REVERSE_ESCAPE",
                    steer_norm=self._reverse_steer,
                    throttle_percent=self.reverse_escape_pct,
                    brake=False,
                    reverse=True,
                    sector_risks=sector_risks,
                    obstacles=filtered_boxes,
                    yolo_active=self.yolo_active,
                    reason=f"Blocked (F:{front_cm}cm) -> Escape",
                )

            self._smoothed_steer = 0.0
            return AvoidanceDecision(
                state="STOP",
                steer_norm=0.0,
                throttle_percent=0.0,
                brake=True,
                reverse=False,
                sector_risks=sector_risks,
                obstacles=filtered_boxes,
                yolo_active=self.yolo_active,
                reason=f"Emergency Stop (F:{front_cm}cm)",
            )

        # Reactive steering avoidance
        desired_steer = 0.0
        speed_scale = 1.0
        state = "CRUISE"
        reason = "Path clear"

        need_avoid = (center_risk >= 0.30) or (0 < front_cm < self.us_slow_cm)
        if need_avoid:
            # Apply slight hysteresis so car commits to one side instead of wobbling
            hyst = 0.08
            if self._preferred_side == -1 and left_risk <= right_risk + hyst:
                side = -1
            elif self._preferred_side == 1 and right_risk <= left_risk + hyst:
                side = 1
            else:
                side = -1 if left_risk <= right_risk else 1
            self._preferred_side = side

            severity = max(center_risk, 1.0 - us_slow_factor)
            magnitude = min(1.0, (0.45 + 0.55 * severity) * self.steer_gain)
            desired_steer = side * magnitude

            state = "AVOID_LEFT" if side < 0 else "AVOID_RIGHT"
            speed_scale = self.caution_speed_scale if severity >= 0.65 else self.avoid_speed_scale
            reason = f"Avoiding -> {'LEFT' if side < 0 else 'RIGHT'} (risk {severity:.2f})"
        else:
            # Mild centering nudge if side obstacle is very close
            if sector_risks[1] > 0.55 and sector_risks[3] < 0.30:
                desired_steer = 0.30
                state = "AVOID_RIGHT"
                reason = "Side clearance right"
            elif sector_risks[3] > 0.55 and sector_risks[1] < 0.30:
                desired_steer = -0.30
                state = "AVOID_LEFT"
                reason = "Side clearance left"
            else:
                self._preferred_side = 0

        # Smooth steering with EMA filter to avoid servo twitching
        self._smoothed_steer = (
            self.steer_alpha * desired_steer + (1.0 - self.steer_alpha) * self._smoothed_steer
        )
        if abs(self._smoothed_steer) < 0.03 and desired_steer == 0.0:
            self._smoothed_steer = 0.0

        # Combine speed sign target with avoidance & ultrasonic slowdown
        if target_speed_percent <= 0.0:
            throttle = 0.0
            brake = True
            state = "STOP"
            reason = "Speed sign 0 / STOP"
        else:
            raw_throttle = target_speed_percent * min(speed_scale, max(0.45, us_slow_factor))
            throttle = max(self.min_moving_pct, min(100.0, raw_throttle))
            brake = False

        return AvoidanceDecision(
            state=state,
            steer_norm=max(-1.0, min(1.0, self._smoothed_steer)),
            throttle_percent=throttle,
            brake=brake,
            reverse=False,
            sector_risks=sector_risks,
            obstacles=filtered_boxes,
            yolo_active=self.yolo_active,
            reason=reason,
        )
