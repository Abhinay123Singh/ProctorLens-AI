import csv
import time
from datetime import datetime
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO


from phone_views import SIZES, fallback, hand_regions, nearby, restore


class PhoneDetector:
    """One display-thread caller. Only the worker runs YOLO."""

    def __init__(self, variant="n", image_size=640, *, minimum=0.15,
                 confirm=0.35, higher=768, prompt_retry=False, model_path=None):
        if variant not in ("n", "s"):
            raise ValueError("Expected n or s")
        if image_size not in SIZES or higher not in (*SIZES, None):
            raise ValueError("Unsupported resolution")
        if not 0 <= minimum <= confirm <= 1:
            raise ValueError("Expected 0 <= minimum <= confirm <= 1")
        self.model_name = f"yolo11{variant}"
        path = (Path(model_path) if model_path is not None
                else Path(__file__).with_name(self.model_name + ".pt"))
        if not path.is_file():
            raise FileNotFoundError(path)
        self.model = YOLO(str(path))
        self.image_size = self.resolution = image_size
        self.higher = higher
        self.conf_threshold = minimum
        self.confirm_threshold = confirm
        self.source = "Waiting"
        self.tracking = "Idle"
        self._regions = []
        self._result = ("Full Frame", image_size, [])
        self.weak_log = deque(maxlen=500)
        self._last_sample = float("-inf")
        self._closed = False
        self.check_interval = 0.3
        self.last_check = float("-inf")
        self.max_age = 1.2
        self.hits = self.misses = 0
        self.confirmed = False
        self.confidence = 0
        self.status = "Waiting for detection"
        self.boxes = []
        self.events = []
        # Separate analytics so legacy event dictionaries keep their fields.
        self.event_spans = []
        # Preserve V4 confirmation spans and also track the initiating strong hit.
        self.first_hits = []
        self.confirmed_times = []
        self._discard_job = False
        self._hit_times = deque(maxlen=4)
        self.on_confirmation = None
        self._submitted = None
        self.total_latency_ms = 0.0
        self.history = deque(maxlen=4)
        self.clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job = None
        self._stamp = None
        self._anchor = None
        self._last_hit = float("-inf")
        self._cycle = 0
        self._retry = None
        self.prompt_retry = prompt_retry
        self._retry_next = False
        self._first = None
        self._count = 0
        self.inference_fps = self.latency_ms = 0.0

    def enhance_frame(self, frame):
        small = cv2.cvtColor(cv2.resize(frame, (96, 54)), cv2.COLOR_BGR2GRAY)
        low, high = np.percentile(small, (10, 90))
        center = small[9:45, 24:72].mean()
        dark = center < 85 or (high > 225 and center < 125)
        if not dark and high - low >= 75 and center < 195:
            return frame
        lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
        light = self.clahe.apply(lab[:, :, 0])
        gamma = 0.75 if dark else (1.3 if center >= 195 else 1)
        lut = np.rint(255 * (np.arange(256) / 255) ** gamma).astype(np.uint8)
        lab[:, :, 0] = cv2.LUT(light, lut)
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    def _infer(self, frame, cycle, anchor):
        start = time.monotonic()
        original = frame
        frame = self.enhance_frame(original)
        h, w = frame.shape[:2]

        def predict(view, size, offset=(0, 0), rotated=False):
            results = self.model(view, conf=self.conf_threshold, imgsz=size,
                                 classes=[67], device="cpu", verbose=False)
            found = []
            for result in results:
                for box in result.boxes:
                    coords = restore(box.xyxy[0].tolist(), w, h, offset, rotated)
                    if coords[0] < coords[2] and coords[1] < coords[3]:
                        found.append((coords, float(box.conf[0])))
            return sorted(found, key=lambda item: item[1], reverse=True)

        source, size = "Full Frame", self.image_size
        boxes = predict(frame, size)
        weak = [(source, score) for _, score in boxes if score < self.confirm_threshold]
        retry_now = self._retry_next
        self._retry_next = False
        if boxes and boxes[0][1] >= self.confirm_threshold:
            self._retry = None
            # If the next full-frame pass misses a small phone, search the
            # preceding location once while its anchor is still fresh.
            if self.prompt_retry and not retry_now:
                self._retry = ("previous", None)
                self._retry_next = True
        elif cycle % 3 == 0 or retry_now:
            view, label, resolution, offset, rotation, key = fallback(
                frame, original, cycle, anchor, self._regions, self._retry,
                self.image_size, self.higher)
            if label == "Hand ROI" and frame is original:
                view = self.enhance_frame(view)
            extra = predict(view, resolution, offset, rotation)
            weak.extend((label, score) for _, score in extra if score < self.confirm_threshold)
            self._retry = key if extra and extra[0][1] >= self.confirm_threshold else None
            # A fallback-only hit needs a second independent frame. In the
            # browser trial, give it one immediate retry before returning to
            # the regular three-sample fallback schedule.
            if self.prompt_retry and not retry_now and self._retry is not None:
                self._retry_next = True
            if extra and (not boxes or extra[0][1] > boxes[0][1]):
                boxes, source, size = extra, label, resolution
            elif not boxes:
                source, size = label, resolution
        # Published only after the single worker finishes this sample.
        self._result = source, size, weak
        return boxes, (time.monotonic() - start) * 1000

    def _observe(self, boxes, stamp, clock):
        if stamp <= self._last_sample:
            return
        self._last_sample = stamp
        self._expire(stamp)
        self._stamp = stamp
        self.boxes = boxes
        self.confidence = boxes[0][1] if boxes else 0
        strong = bool(boxes) and self.confidence >= self.confirm_threshold
        self.history.append(strong)
        self._hit_times.append(stamp if strong else None)
        if not strong:
            self.hits = 0
            self.misses += 1
            self.tracking = "History only" if self._anchor else "Idle"
            self.status = "Detection Uncertain"
            if boxes:
                self.status = "Weak candidate - verify"
            elif self.misses >= 3 and self._anchor is None:
                self.status = "No Phone Detected"
            return

        coords = boxes[0][0]
        self.tracking = "Fresh candidate"
        if self._anchor is None or not nearby(self._anchor, coords):
            # A different location needs its own confirmation and evidence.
            self.confirmed = False
            self.history.clear()
            self.history.append(True)
            self._hit_times.clear()
            self._hit_times.append(stamp)
            self.hits = 0
        self._anchor = coords
        self._last_hit = stamp
        self.hits += 1
        self.misses = 0
        self.status = "Possible Phone"
        if self.confirmed:
            self.event_spans[-1][1] = stamp
        if sum(self.history) >= 2:
            self.tracking = "Fresh match"
            self.status = "Phone Detected"
            if not self.confirmed:
                self.confirmed = True
                self.first_hits.append(next(t for t in self._hit_times if t is not None))
                self.event_spans.append([stamp, stamp])
                self.events.append({"event": self.status,
                                    "confidence": self.confidence,
                                    "time": clock})

    def _expire(self, now):
        if self._stamp is not None and now - self._stamp > self.max_age:
            self.boxes = []
            self.confidence = 0
            self.status = "Detection Uncertain"
            self._stamp = None
            self.tracking = "Expired"
        # A valid in-flight result can still bridge the interval on the frame clock.
        tracking_now = self.last_check if self._job is not None and now - self.last_check <= self.max_age else now
        self._expire_track(tracking_now)

    def _expire_track(self, frame_stamp):
        if frame_stamp - self._last_hit > 2.5:
            if self.tracking == "History only":
                self.tracking = "Idle"
            self.confirmed = False
            self._anchor = None
            self.history.clear()
            self._hit_times.clear()
            self.hits = 0

    def _collect(self):
        job, self._job = self._job, None
        submitted, self._submitted = self._submitted, None
        boxes, self.latency_ms = job.result()
        now = time.monotonic()
        self._count += 1
        self.total_latency_ms += self.latency_ms
        self.inference_fps = self._count / max(now - self._first, 1e-6)
        if self._discard_job:
            self._discard_job = False
            if self.prompt_retry:
                self._retry = None
                self._retry_next = False
            return
        if now - self.last_check <= self.max_age:
            self._expire_track(self.last_check)
            self.source, self.resolution, weak = self._result
            for label, score in weak:
                self.weak_log.append((self._clock, label, score))
            before = len(self.events)
            self._observe(boxes, self.last_check, self._clock)
            if len(self.events) > before:
                self.confirmed_times.append(now)
            if len(self.events) > before and self.on_confirmation and submitted is not None:
                self.on_confirmation(len(self.events), self.events[-1], submitted,
                                     self.last_check, self._captured, boxes[0][0])
        else:
            self._expire(now)
            self.status = "Detection Uncertain"

    @property
    def completed(self):
        return self._count

    def pause_tracking(self):
        """End temporal confirmation at the calibration boundary."""
        self._discard_job = self._job is not None
        if self.prompt_retry and not self._discard_job:
            self._retry = None
            self._retry_next = False
        self._expire(float("inf"))
        self.status = "Detection Uncertain"

    def detect_phone(self, frame, hands=None, *, captured_at=None, frame_stamp=None):
        if self._closed:
            raise RuntimeError("PhoneDetector closed")
        if self._job is not None and self._job.done():
            self._collect()
        now = time.monotonic()
        self._expire(now)
        stamp = now if frame_stamp is None else frame_stamp
        schedule_at = stamp if self.prompt_retry else now
        if self._job is None and schedule_at - self.last_check >= self.check_interval:
            self.last_check = stamp
            if self._first is None:
                self._first = now
            self._captured = captured_at or datetime.now().astimezone()
            self._clock = self._captured.astimezone().strftime("%H:%M:%S")
            self._cycle += 1
            self._regions = hand_regions(hands, frame.shape[1], frame.shape[0])
            snapshot = frame.copy()
            # Hold only this job's existing inference copy, never a later display frame.
            self._submitted = snapshot if self.on_confirmation else None
            self._job = self._pool.submit(self._infer, snapshot, self._cycle, self._anchor)
        return self.status, self.confidence

    def close(self):
        self._closed = True
        try:
            self._pool.shutdown(wait=True)
            if self._job is not None:
                self._collect()
        finally:
            # The endpoint is the last matching sample, never the shutdown time.
            self.confirmed = False
            self.model = None

    def save_diagnostics(self, folder=None):
        """Export the last 500 weak scores separately from review observations."""
        if not self.weak_log:
            return
        folder = folder if folder is not None else Path(__file__).parent / "reports"
        try:
            folder.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            path = folder / f"weak_phone_candidates_{stamp}.csv"
            with path.open("x", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                writer.writerow(["time", "source", "raw_confidence"])
                writer.writerows(self.weak_log)
            print("Weak phone diagnostics:", path)
        except OSError as error:
            print("Cannot save phone diagnostics:", error)

    def debug_lines(self, fps):
        score = f"{self.confidence:.2%}" if self.boxes else "--"
        return [
            f"{self.status} | YOLO: {score}",
            f"{self.source} | {self.tracking}",
            f"{self.model_name} {self.resolution}px | {self.latency_ms:.0f} ms",
            f"Webcam avg {fps:.1f} FPS | Inference {self.inference_fps:.2f} FPS",
        ]

    def draw_boxes(self, frame):
        self._expire(time.monotonic())

        for coords, confidence in self.boxes:

            x1, y1, x2, y2 = coords

            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                (0, 165, 255),
                2
            )

            cv2.putText(
                frame,
                f"Review: {confidence:.0%}",
                (x1, max(20, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 165, 255),
                2
            )

        return frame
