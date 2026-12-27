"""Session-scoped WebRTC adapter for the shared monitoring pipeline."""
import time
from threading import BoundedSemaphore, Event, Lock, Thread
from uuid import uuid4

import av
import numpy as np

from monitoring_pipeline import MonitoringPipeline


# Bound model memory and CPU use across browser sessions on this process.
_browser_capacity = BoundedSemaphore(1)


class ExamVideoProcessor:
    """A single, consented synthetic examination, safe for callback threads.

    The UI owns this object for the lifetime of its unique WebRTC component.
    Callbacks never access Streamlit or the authenticated workspace.
    """

    def __init__(self, root, *, consent, minutes=3, cloud=False):
        if consent is not True:
            raise PermissionError("Camera consent is required.")
        if not isinstance(minutes, int) or not 1 <= minutes <= 10:
            raise ValueError("Choose a synthetic examination of 1–10 minutes.")
        if not _browser_capacity.acquire(blocking=False):
            raise RuntimeError("A browser examination is already active. Try again when it ends.")
        self.lock = Lock()
        self.control_lock = Lock()
        self.ended = Event()
        self.stopping = Event()
        self.media_ended = Event()
        self.wake = Event()
        self.stop_request = None
        self.calibration_requested = False
        self.key = uuid4().hex
        self.snapshot = {
            "candidate_id": "SYNTHETIC-" + self.key[:12],
            "candidate": "Synthetic Candidate",
            "institution": "Browser test workspace",
            "exam": "Browser webcam trial",
            "subject": "Synthetic monitoring",
            "minutes": minutes,
        }
        self.started = False
        self.summary = None
        self.error = None
        self.end_reason = None
        self.last_frame = None
        try:
            if cloud:
                from cloud_models import ensure_models
                ensure_models(root)
                import cv2
                import torch
                cv2.setNumThreads(2)
                torch.set_num_threads(2)
            self.pipeline = MonitoringPipeline(root, calibration_control="Calibrate", browser=True)
            self.created = time.monotonic()
            self._publish(self.created)
            Thread(target=self._watch, daemon=True, name="browser-monitor-watchdog").start()
        except BaseException:
            try:
                if hasattr(self, "pipeline"):
                    self.pipeline.close()
            finally:
                _browser_capacity.release()
            raise

    def _watch(self):
        # A stalled connection must release the session even if the UI disappears.
        while not self.ended.is_set():
            self.wake.wait(0.5)
            self.wake.clear()
            with self.lock:
                if self.ended.is_set():
                    return
                now = time.monotonic()
                if self.stopping.is_set():
                    self._finish(*self.stop_request, now=now)
                elif not self.started:
                    if now - self.created >= 45:
                        self._finish("Camera permission or connection timed out", now=now)
                elif self.pipeline.remaining(now) == 0:
                    self._finish("Time limit reached", now=now)
                elif now - self.last_frame >= 10:
                    self._finish("Camera frame unavailable", interrupted=True, now=now)
                else:
                    self._publish(now)

    def request_stop(self, reason="Ended by user", *, interrupted=False):
        """Signal shutdown immediately without waiting for model inference."""
        with self.control_lock:
            if self.stop_request is None:
                self.stop_request = (reason, interrupted)
                self.stopping.set()
                self.wake.set()

    def _finish(self, reason, interrupted=False, *, now):
        """Called under lock; finalize at most once and always release capacity."""
        if self.ended.is_set():
            return
        self.request_stop(reason, interrupted=interrupted)
        self.end_reason, interrupted = self.stop_request
        try:
            if self.started:
                self.summary = self.pipeline.finish(self.end_reason, now=now, interrupted=interrupted)
                self.summary["mysql_status"] = "local"
                self.summary["browser_camera_consent"] = True
                self.summary["synthetic"] = True
            else:
                self.pipeline.close()
        except Exception as error:
            self.error = f"Monitoring finalization failed ({type(error).__name__})."
        finally:
            _browser_capacity.release()
            self._publish(now, finished=True)

    def stop(self, reason="Ended by user", *, interrupted=False):
        self.request_stop(reason, interrupted=interrupted)
        with self.lock:
            self._finish(reason, interrupted=interrupted, now=time.monotonic())

    def on_ended(self):
        self.media_ended.set()
        self.request_stop("Browser camera disconnected", interrupted=True)

    def request_calibration(self):
        """Queue a UI request; the next frame owns the calibration boundary."""
        with self.control_lock:
            if self.stopping.is_set() or not self._published["can_calibrate"] or self.calibration_requested:
                return False
            self.calibration_requested = True
            return True

    def calibrate(self):
        with self.lock:
            if self.started and not self.stopping.is_set():
                result = self.pipeline.request_calibration()
                self._publish(time.monotonic())
                return result
            return False

    def _publish(self, now, *, finished=False):
        active = self.started and not finished and not self.ended.is_set()
        calibration = self.pipeline.calibration
        with self.control_lock:
            if finished:
                self.ended.set()
            self._published = {
                "started": self.started,
                "ended": self.ended.is_set(),
                "remaining": self.pipeline.remaining(now) if active else None,
                "end_reason": self.end_reason,
                "error": self.error,
                "summary": self.summary,
                "calibration_active": active and calibration.active,
                "calibration_message": calibration.message,
                "calibration_success": calibration.success,
                "calibration_progress": min(1.0, max(0.0, (now - calibration.started) / calibration.duration))
                if active and calibration.active else 0.0,
                "can_calibrate": active and not calibration.active and now >= self.pipeline.analytics.next_allowed,
            }

    def status(self):
        # The Streamlit thread reads a small snapshot rather than waiting for
        # MediaPipe or the final pending YOLO job to finish.
        with self.control_lock:
            return dict(self._published, stopping=self.stopping.is_set(),
                        media_ended=self.media_ended.is_set(),
                        calibration_pending=self.calibration_requested)

    def recv(self, frame):
        """Decode BGR, analyze one frame, and return the annotated preview."""
        with self.lock:
            now = time.monotonic()
            image = None
            if not self.stopping.is_set():
                try:
                    if not self.started:
                        self.pipeline.start(False, snapshot=self.snapshot)
                        self.started = True
                    now = time.monotonic()
                    if self.pipeline.remaining(now) == 0:
                        self._finish("Time limit reached", now=now)
                    else:
                        with self.control_lock:
                            calibrate = self.calibration_requested
                            self.calibration_requested = False
                        if calibrate:
                            self.pipeline.request_calibration(now)
                        self.last_frame = now
                        image = self.pipeline.process(frame.to_ndarray(format="bgr24"))
                        self._publish(time.monotonic())
                except Exception as error:
                    self.error = f"Browser frame processing failed ({type(error).__name__})."
                    self._finish("Monitoring error", now=time.monotonic())
            if image is None:
                image = np.zeros((480, 1120, 3), dtype=np.uint8)
            result = av.VideoFrame.from_ndarray(image, format="bgr24")
            result.pts = frame.pts
            if frame.time_base is not None:
                result.time_base = frame.time_base
            return result

    async def recv_queued(self, frames):
        """Discard outdated queued frames before analysis."""
        return [self.recv(frames[-1])] if frames and not self.stopping.is_set() else []
