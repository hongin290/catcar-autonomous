"""
Color-agnostic printed speed card recognizer (macOS + Windows).

Detects printed numeric speed cards (e.g. 20, 30, 50, 80, 100) regardless of border color:
  - macOS primary backend  : Apple Vision Framework (VNRecognizeTextRequest) — native & ultra-fast
  - Windows / cross-platform: RapidOCR (rapidocr-onnxruntime) — lightweight pure-ONNX OCR
  - Offline fallback       : OpenCV high-contrast card ROI + normalized font template matcher

Applies temporal voting across frames so single-frame blur never causes false speed jumps.
"""

from __future__ import annotations

import platform
import re
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

# Optional macOS Apple Vision backend
HAS_APPLE_VISION = False
if platform.system() == "Darwin":
    try:
        import Quartz
        import Vision
        from Foundation import NSData
        HAS_APPLE_VISION = True
    except ImportError:
        HAS_APPLE_VISION = False

# Optional cross-platform RapidOCR backend (recommended for Windows)
HAS_RAPIDOCR = False
try:
    from rapidocr_onnxruntime import RapidOCR
    HAS_RAPIDOCR = True
except ImportError:
    HAS_RAPIDOCR = False


@dataclass
class SignDetection:
    speed: int
    confidence: float
    bbox: Tuple[int, int, int, int]  # (x1, y1, x2, y2)
    raw_text: str


@dataclass
class SignState:
    active_speed: Optional[int] = None      # Confirmed speed sign value (e.g. 30, 50, 80)
    target_percent: float = 48.0            # Mapped car throttle % (0..100)
    last_confirmed_ts: float = 0.0
    detections: List[SignDetection] = field(default_factory=list)
    backend_name: str = "init"


def map_speed_to_percent(speed: int, speed_map: Dict[int, float], min_pct: float = 40.0, max_pct: float = 100.0) -> float:
    """Map recognized sign speed to car motor output %, with linear interpolation."""
    if speed <= 0:
        return 0.0
    if speed in speed_map:
        return float(speed_map[speed])
    keys = sorted(speed_map.keys())
    if not keys:
        return max(min_pct, min(max_pct, float(speed)))
    if speed <= keys[0]:
        return float(speed_map[keys[0]])
    if speed >= keys[-1]:
        return float(speed_map[keys[-1]])
    for i in range(len(keys) - 1):
        k0, k1 = keys[i], keys[i + 1]
        if k0 <= speed <= k1:
            t = (speed - k0) / float(k1 - k0)
            v0, v1 = speed_map[k0], speed_map[k1]
            return max(min_pct, min(max_pct, v0 + t * (v1 - v0)))
    return max(min_pct, min(max_pct, float(speed)))


class _OpenCVDigitFallback:
    """
    Zero-dependency fallback recognizer for clean printed number cards when neither
    Apple Vision nor RapidOCR is installed. Finds high-contrast bright cards and
    matches segmented dark digits against synthetic bold sans-serif templates.
    """

    def __init__(self):
        self._templates: Dict[str, List[np.ndarray]] = {}
        fonts = [cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX]
        for d in range(10):
            imgs = []
            for font in fonts:
                for thickness in (2, 3, 4):
                    canvas = np.zeros((64, 48), dtype=np.uint8)
                    cv2.putText(canvas, str(d), (6, 52), font, 1.7, 255, thickness, cv2.LINE_AA)
                    ys, xs = np.where(canvas > 40)
                    if len(xs) > 0 and len(ys) > 0:
                        crop = canvas[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
                        imgs.append(cv2.resize(crop, (24, 36), interpolation=cv2.INTER_AREA))
            self._templates[str(d)] = imgs

    def _classify_digit(self, binary_crop: np.ndarray) -> Tuple[str, float]:
        norm = cv2.resize(binary_crop, (24, 36), interpolation=cv2.INTER_AREA)
        best_char = "?"
        best_score = -1.0
        for ch, tmpls in self._templates.items():
            for tmpl in tmpls:
                res = cv2.matchTemplate(norm, tmpl, cv2.TM_CCOEFF_NORMED)
                score = float(res[0, 0])
                if score > best_score:
                    best_score = score
                    best_char = ch
        return best_char, best_score

    def recognize(self, frame_bgr: np.ndarray) -> List[Tuple[str, float, Tuple[int, int, int, int]]]:
        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        # Find bright card-like contours (color-agnostic: works on white/yellow/any bright card)
        edges = cv2.Canny(blur, 50, 150)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        edges = cv2.dilate(edges, kernel, iterations=1)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        results: List[Tuple[str, float, Tuple[int, int, int, int]]] = []
        checked_boxes = []

        # Also test whole bright regions via adaptive Otsu if card fills view
        candidates = []
        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            area = cw * ch
            if area < (w * h) * 0.008 or area > (w * h) * 0.85:
                continue
            aspect = cw / max(1.0, float(ch))
            if 0.45 <= aspect <= 2.6:
                candidates.append((x, y, cw, ch))

        # Sort largest first, limit work
        candidates.sort(key=lambda b: b[2] * b[3], reverse=True)
        for (x, y, cw, ch) in candidates[:8]:
            if any(abs(x - ox) < 15 and abs(y - oy) < 15 for ox, oy, _, _ in checked_boxes):
                continue
            checked_boxes.append((x, y, cw, ch))

            # Trim outer 8% border (ignores any border line regardless of color)
            mx = max(2, int(cw * 0.08))
            my = max(2, int(ch * 0.08))
            roi = gray[y + my : y + ch - my, x + mx : x + cw - mx]
            if roi.size == 0 or roi.shape[0] < 16 or roi.shape[1] < 16:
                continue

            _, th = cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            # Filter out inverted dark backgrounds where >70% is white
            if float(np.mean(th > 0)) > 0.65:
                continue

            d_cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            rh, rw = th.shape[:2]
            digit_boxes = []
            for dc in d_cnts:
                dx, dy, dw, dh = cv2.boundingRect(dc)
                if dh < rh * 0.30 or dh > rh * 0.95:
                    continue
                if dw < rw * 0.06 or dw > rw * 0.70:
                    continue
                digit_boxes.append((dx, dy, dw, dh))

            if not (2 <= len(digit_boxes) <= 3):
                continue

            digit_boxes.sort(key=lambda b: b[0])
            chars = []
            scores = []
            for dx, dy, dw, dh in digit_boxes:
                ch_str, sc = self._classify_digit(th[dy : dy + dh, dx : dx + dw])
                chars.append(ch_str)
                scores.append(sc)

            avg_score = sum(scores) / len(scores)
            if avg_score >= 0.52 and all(c.isdigit() for c in chars):
                text = "".join(chars)
                results.append((text, avg_score, (x, y, x + cw, y + ch)))

        return results


class SpeedSignReader:
    """
    Async printed speed card recognizer.
    Submit frames at any rate; recognition runs on a background worker at configured interval.
    """

    SPEED_REGEX = re.compile(r"(?:^|[^0-9])(\d{2,3})(?:\s*(?:km/?h)?)?(?:$|[^0-9])", re.IGNORECASE)

    def __init__(self, cfg: Dict):
        self.cfg = dict(cfg)
        self.enabled = bool(cfg.get("enabled", True))
        self.interval_sec = float(cfg.get("interval_sec", 0.18))
        self.valid_speeds = set(int(x) for x in cfg.get("valid_speeds", [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]))
        self.confirm_hits = int(cfg.get("confirm_hits", 2))
        self.confirm_window = int(cfg.get("confirm_window", 4))
        self.min_conf = float(cfg.get("min_confidence", 0.45))
        self.min_box_h_ratio = float(cfg.get("min_box_height_ratio", 0.045))
        self.default_auto_pct = float(cfg.get("default_auto_speed_percent", 48.0))

        raw_map = cfg.get("speed_to_percent", {})
        self.speed_map: Dict[int, float] = {int(k): float(v) for k, v in raw_map.items()}

        self._history: deque = deque(maxlen=max(1, self.confirm_window))
        self._lock = threading.Lock()
        self._pending_frame: Optional[np.ndarray] = None
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._rapidocr = None
        self._fallback = _OpenCVDigitFallback()
        self._backend = self._select_backend(str(cfg.get("ocr_backend", "auto")).lower())

        self._state = SignState(
            active_speed=None,
            target_percent=self.default_auto_pct,
            backend_name=self._backend,
        )

    def _select_backend(self, pref: str) -> str:
        if pref in ("auto", "vision") and HAS_APPLE_VISION:
            return "apple_vision"
        if pref in ("auto", "rapidocr") and HAS_RAPIDOCR:
            self._rapidocr = RapidOCR()
            return "rapidocr"
        if pref == "auto" and HAS_APPLE_VISION:
            return "apple_vision"
        return "opencv_fallback"

    def start(self) -> None:
        if not self.enabled or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def reset_active_speed(self) -> None:
        with self._lock:
            self._history.clear()
            self._state.active_speed = None
            self._state.target_percent = self.default_auto_pct
            self._state.detections = []

    def submit_frame(self, frame_bgr: np.ndarray) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._pending_frame = frame_bgr.copy()

    def get_state(self) -> SignState:
        with self._lock:
            return SignState(
                active_speed=self._state.active_speed,
                target_percent=self._state.target_percent,
                last_confirmed_ts=self._state.last_confirmed_ts,
                detections=list(self._state.detections),
                backend_name=self._state.backend_name,
            )

    def _ocr_apple_vision(self, frame_bgr: np.ndarray) -> List[Tuple[str, float, Tuple[int, int, int, int]]]:
        h, w = frame_bgr.shape[:2]
        ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            return []
        ns_data = NSData.dataWithBytes_length_(buf.tobytes(), len(buf))
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(ns_data, None)
        req = Vision.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        req.setMinimumTextHeight_(max(0.03, self.min_box_h_ratio * 0.7))

        success, _ = handler.performRequests_error_([req], None)
        if not success:
            return []

        out = []
        observations = req.results() or []
        for obs in observations:
            cands = obs.topCandidates_(1)
            if not cands:
                continue
            cand = cands[0]
            text = str(cand.string()).strip()
            conf = float(cand.confidence())
            bb = obs.boundingBox()
            # Vision origin is bottom-left normalized [0..1]
            x1 = int(bb.origin.x * w)
            y2 = int((1.0 - bb.origin.y) * h)
            x2 = int((bb.origin.x + bb.size.width) * w)
            y1 = int((1.0 - (bb.origin.y + bb.size.height)) * h)
            out.append((text, conf, (max(0, x1), max(0, y1), min(w - 1, x2), min(h - 1, y2))))
        return out

    def _ocr_rapidocr(self, frame_bgr: np.ndarray) -> List[Tuple[str, float, Tuple[int, int, int, int]]]:
        if self._rapidocr is None:
            return []
        res, _ = self._rapidocr(frame_bgr)
        if not res:
            return []
        out = []
        for item in res:
            box_pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
            xs = [int(p[0]) for p in box_pts]
            ys = [int(p[1]) for p in box_pts]
            out.append((text, conf, (min(xs), min(ys), max(xs), max(ys))))
        return out

    def process_frame_sync(self, frame_bgr: np.ndarray) -> SignState:
        """Run recognition synchronously on one frame (used by worker and unit tests)."""
        h, _ = frame_bgr.shape[:2]
        if self._backend == "apple_vision":
            raw_items = self._ocr_apple_vision(frame_bgr)
        elif self._backend == "rapidocr":
            raw_items = self._ocr_rapidocr(frame_bgr)
        else:
            raw_items = self._fallback.recognize(frame_bgr)

        detections: List[SignDetection] = []
        for text, conf, bbox in raw_items:
            if conf < self.min_conf:
                continue
            box_h = bbox[3] - bbox[1]
            if box_h < h * self.min_box_h_ratio:
                continue

            # Clean common OCR lookalikes inside numeric cards (O->0, I/l->1, S->5)
            cleaned = text.upper().replace("O", "0").replace("I", "1").replace("L", "1")
            m = self.SPEED_REGEX.search(cleaned)
            if not m:
                continue
            val = int(m.group(1))
            if self.valid_speeds and val not in self.valid_speeds:
                continue
            detections.append(SignDetection(speed=val, confidence=conf, bbox=bbox, raw_text=text))

        # Prefer largest / highest-confidence detection
        detections.sort(key=lambda d: ((d.bbox[3] - d.bbox[1]) * d.confidence), reverse=True)
        best_speed = detections[0].speed if detections else None
        self._history.append(best_speed)

        confirmed_speed = None
        counts = Counter(s for s in self._history if s is not None)
        if counts:
            top_speed, top_hits = counts.most_common(1)[0]
            if top_hits >= self.confirm_hits:
                confirmed_speed = top_speed

        with self._lock:
            self._state.detections = detections
            if confirmed_speed is not None:
                self._state.active_speed = confirmed_speed
                self._state.target_percent = map_speed_to_percent(confirmed_speed, self.speed_map)
                self._state.last_confirmed_ts = time.time()
            return SignState(
                active_speed=self._state.active_speed,
                target_percent=self._state.target_percent,
                last_confirmed_ts=self._state.last_confirmed_ts,
                detections=list(self._state.detections),
                backend_name=self._state.backend_name,
            )

    def _worker(self) -> None:
        while self._running:
            t0 = time.time()
            frame = None
            with self._lock:
                if self._pending_frame is not None:
                    frame = self._pending_frame
                    self._pending_frame = None
            if frame is not None:
                try:
                    self.process_frame_sync(frame)
                except Exception:
                    pass
            elapsed = time.time() - t0
            sleep_for = max(0.02, self.interval_sec - elapsed)
            time.sleep(sleep_for)
