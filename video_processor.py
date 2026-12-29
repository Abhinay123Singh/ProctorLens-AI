"""Session-scoped WebRTC adapter for the shared monitoring pipeline."""
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import time
from threading import BoundedSemaphore, Event, Lock, Thread
from uuid import uuid4

import av
import numpy as np

import cloud_models
from monitoring_pipeline import MonitoringPipeline
from services.institution_db import StorageUnavailable


# Bound model memory and CPU use across browser sessions on this process.
_browser_capacity = BoundedSemaphore(1)
logger = logging.getLogger(__name__)
FRAME_GAP_SECONDS = 2
REPORT_GAP_SECONDS = 1
FRAME_TIMEOUT_SECONDS = 10
FIRST_FRAME_TIMEOUT_SECONDS = 45
RECONNECT_TIMEOUT_SECONDS = 20


class TrialBusyError(RuntimeError):
    """The process already has an active or initializing browser trial."""


class MonitoringStartupError(RuntimeError):
    """A startup stage that can safely be shown in the browser."""


def _startup_error_detail(error):
    """Keep Linux loader identifiers while omitting paths and arbitrary text."""
    error_type = type(error).__name__
    if not isinstance(error, OSError):
        return error_type
    message = str(error)
    missing = re.fullmatch(
        r"(?:[^\r\n:]*/)?([A-Za-z0-9_+.-]{1,100}\.so(?:\.\d+)*): "
        r"cannot open shared object file: (No such file or directory|Permission denied)",
        message,
    )
    if missing:
        library, reason = missing.groups()
        return f"{error_type}: {library}: cannot open shared object file: {reason}"
    version = re.fullmatch(
        r"[^\r\n:]+: version [`']((?:GLIBCXX|GLIBC|CXXABI|GCC)_[0-9.]{1,30})' "
        r"not found(?: \(required by [^\r\n]+\))?",
        message,
    )
    if version:
        return f"{error_type}: version '{version[1]}' not found"
    symbol = re.fullmatch(
        r"[^\r\n:]+: undefined symbol: ([A-Za-z0-9_.$@]{1,256})"
        r"(?:, version ((?:GLIBCXX|GLIBC|CXXABI|GCC)_[0-9.]{1,30}))?",
        message,
    )
    if symbol:
        suffix = f", version {symbol[2]}" if symbol[2] else ""
        return f"{error_type}: undefined symbol: {symbol[1]}{suffix}"
    return error_type


class ExamVideoProcessor:
    """A single, consented browser examination, safe for callback threads.

    The UI owns this object for the lifetime of its unique WebRTC component.
    Callbacks never access Streamlit. Institutional runs use a server-bound grant.
    """

    def __init__(self, root, *, consent, minutes=3, cloud=False, model_root=None, institutional=None,
                 reconnect=False, recover_setup=False, source_revision=None):
        if consent is not True:
            raise PermissionError("Camera consent is required.")
        if institutional is not None and not cloud:
            raise ValueError("Institutional browser monitoring requires the cloud runtime.")
        if institutional is None and (not isinstance(minutes, int) or not 1 <= minutes <= 10):
            raise ValueError("Choose a synthetic examination of 1–10 minutes.")
        self.institutional = institutional
        self.source_revision = source_revision
        self.storage_pending = False
        self.lock = Lock()
        self.control_lock = Lock()
        self.ended = Event()
        self.stopping = Event()
        self.media_ended = Event()
        self.reconnect = reconnect or institutional is not None
        self.recover_setup = recover_setup
        self.connection_lost_at = None
        self.camera_retry_until = None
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
        self.first_frame = None
        self.processed_frames = 0
        self.frame_worker = None
        self.processing = False
        self.pending_frame = None
        self.frame_generation = 0
        self.last_input = None
        self.first_input = None
        self.received_frames = 0
        self.dropped_frames = 0
        self.input_gaps = []
        self.processing_ms = 0
        self.processing_gaps = []
        self.retry_used = False
        stage = "preparing model files" if cloud else "loading monitoring models"
        if not _browser_capacity.acquire(blocking=False):
            raise TrialBusyError("A browser examination is already active. Try again when it ends.")
        try:
            self.waiting_preview = av.VideoFrame.from_ndarray(
                np.zeros((480, 1120, 3), dtype=np.uint8), format="bgr24")
            self.latest_preview = self.waiting_preview
            if cloud:
                model_root = Path(cloud_models.model_cache().name if model_root is None else model_root).resolve()
                cloud_models.ensure_models(model_root)
                stage = "configuring the CPU runtime"
                import cv2
                import mediapipe
                import torch
                interval = cloud_models.phone_interval()
                cv2.setNumThreads(2)
                torch.set_num_threads(2)
                logger.info("Cloud runtime OpenCV=%s MediaPipe=%s NumPy=%s PyTorch=%s",
                            cv2.__version__, mediapipe.__version__, np.__version__, torch.__version__)
            stage = "loading monitoring models"
            self.pipeline = MonitoringPipeline(root, calibration_control="Calibrate",
                                               browser=True, model_root=model_root)
            if cloud:
                self.pipeline.phone_detector.check_interval = interval
            stage = "starting the monitoring watchdog"
            self.created = time.monotonic()
            self._publish(self.created)
            Thread(target=self._watch, daemon=True, name="browser-monitor-watchdog").start()
        except BaseException as error:
            try:
                if hasattr(self, "pipeline"):
                    self.pipeline.close()
            except Exception as cleanup_error:
                logger.error("Browser startup cleanup failed (%s)", type(cleanup_error).__name__)
            finally:
                _browser_capacity.release()
            if isinstance(error, Exception):
                # Preserve the failing stack with an allowlisted loader diagnosis.
                safe_error = RuntimeError(_startup_error_detail(error) if cloud else type(error).__name__)
                logger.exception("Browser monitoring initialization failed while %s", stage,
                                 exc_info=(RuntimeError, safe_error, error.__traceback__))
                if isinstance(error, cloud_models.ModelUnavailable):
                    raise
                raise MonitoringStartupError(f"Could not start monitoring while {stage}. Please retry.") from None
            raise
        if cloud:
            logger.info("Cloud monitoring ready: face and hand landmarkers and YOLO11n loaded")

    def _watch(self):
        # A stalled connection must release the session even if the UI disappears.
        while not self.ended.is_set():
            self.wake.wait(0.5)
            self.wake.clear()
            check_access = False
            with self.lock:
                if self.ended.is_set():
                    return
                now = time.monotonic()
                if self.stopping.is_set():
                    self._finish(*self.stop_request, now=now)
                else:
                    reason = self._deadline_reason(now)
                    if reason:
                        self._finish(reason, interrupted=self.started and reason != "Time limit reached", now=now)
                    elif self.started and self.institutional and now >= self.next_access_check:
                        self.next_access_check = now + 15
                        check_access = True
                    else:
                        self._publish(now)
            if check_access:
                # Database retry and connection timeouts must not block frame callbacks.
                try:
                    end_requested = self.institutional.check()
                except Exception as error:
                    logger.warning("Institutional examination access check failed (%s)", type(error).__name__)
                    self.request_stop("Institutional examination access interrupted")
                else:
                    if end_requested is True:
                        self.request_stop("Ended by authorized examination staff")

    def _deadline_reason(self, now):
        lost = self.connection_lost_at
        if not self.started:
            if now >= self._camera_deadline():
                return ("Camera disconnected before the first frame" if lost is not None
                        else "Camera permission or connection timed out")
            return None
        gap = now - self.last_frame if self.last_frame is not None else 0
        if self.reconnect and (lost is not None or gap >= FRAME_GAP_SECONDS):
            self.pipeline.interrupt_calibration(now)
        if self.pipeline.remaining(now) == 0:
            return "Time limit reached"
        if now >= self._camera_deadline():
            return "Browser camera disconnected" if lost is not None else "Camera frame unavailable"
        return None

    def _camera_deadline(self):
        if not self.started:
            deadline = self.created + FIRST_FRAME_TIMEOUT_SECONDS
        else:
            timeout = RECONNECT_TIMEOUT_SECONDS if self.reconnect else FRAME_TIMEOUT_SECONDS
            deadline = (self.last_input or self.last_frame or self.created) + timeout
        return max(deadline, self.camera_retry_until or 0)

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
        logger.info("Browser trial ended: %s (first frame received=%s)", self.end_reason, self.started)
        try:
            if self.started:
                managed = self.last_input is not None
                if managed:
                    gaps = list(self.input_gaps)
                    if now - self.last_input > REPORT_GAP_SECONDS:
                        gaps.append((self.last_input, now))
                    start = self.pipeline.start_time
                    self.pipeline.analytics.records.extend(
                        dict(event="Camera interruption", start_s=max(start, begin) - start,
                             duration=end - max(start, begin))
                        for begin, end in gaps if end > start
                    )
                self.summary = self.pipeline.finish(self.end_reason, now=now, interrupted=interrupted and not managed)
                self.summary["source_revision"] = self.source_revision
                self.summary["frame_gap_basis"] = "decoded_callback" if managed else "processed_frames"
                if managed:
                    interval = now - self.first_input
                    processing_gaps = list(self.processing_gaps)
                    if self.last_frame is not None and now - self.last_frame > REPORT_GAP_SECONDS:
                        processing_gaps.append(now - self.last_frame)
                    self.summary.update(
                        incoming_frames=self.received_frames,
                        incoming_fps=self.received_frames / interval if interval > 0 else None,
                        dropped_input_frames=self.dropped_frames,
                        average_frame_processing_ms=self.processing_ms / self.processed_frames if self.processed_frames else None,
                        processing_gap_count=len(processing_gaps),
                        processing_gap_s=sum(processing_gaps),
                    )
                self.summary["mysql_status"] = "local" if self.institutional is None else "institutional"
                self.summary["browser_camera_consent"] = True
                self.summary["synthetic"] = self.institutional is None
                if self.institutional:
                    self.storage_pending = True
                    try:
                        self.institutional.persist(self.summary)
                    except Exception as error:
                        logger.warning("Institutional report persistence failed (%s)", type(error).__name__)
                    else:
                        self.storage_pending = False
            else:
                self.pipeline.close()
        except Exception as error:
            self.error = f"Monitoring finalization failed ({type(error).__name__})."
        finally:
            with self.control_lock:
                self.pending_frame = None
                self.latest_preview = self.waiting_preview
                if self.frame_worker:
                    self.frame_worker.shutdown(wait=False, cancel_futures=True)
            _browser_capacity.release()
            self._publish(now, finished=True)

    def retry_storage(self):
        with self.lock:
            if not self.ended.is_set() or not self.storage_pending:
                return
            self.institutional.finish(self.summary)
            self.storage_pending = False
            self._publish(time.monotonic(), finished=True)

    def stop(self, reason="Ended by user", *, interrupted=False):
        self.request_stop(reason, interrupted=interrupted)
        with self.lock:
            self._finish(reason, interrupted=interrupted, now=time.monotonic())

    def on_ended(self):
        self.media_ended.set()
        self.connection_lost()

    def connection_lost(self):
        if not self.reconnect and (self.started or not self.recover_setup):
            self.request_stop("Browser camera disconnected", interrupted=True)
            return
        with self.control_lock:
            if not self.stopping.is_set() and self.connection_lost_at is None:
                self.connection_lost_at = time.monotonic()
                self.frame_generation += 1
                self.pending_frame = None
                self.latest_preview = self.waiting_preview
                self.calibration_requested = False
                logger.info("Browser camera disconnected. Waiting for frames within the existing deadline.")
        self.wake.set()

    def allow_camera_retry(self):
        """Allow one bounded peer replacement without restarting models or the examination."""
        with self.control_lock:
            now = time.monotonic()
            if (self.stopping.is_set() or self.retry_used or now >= self._camera_deadline()
                    or self.started and not self.reconnect):
                return False
            self.retry_used = True
            self.camera_retry_until = now + RECONNECT_TIMEOUT_SECONDS + 5
        return True

    def request_calibration(self):
        """Queue a UI request; the next frame owns the calibration boundary."""
        with self.control_lock:
            if (self.stopping.is_set() or self.connection_lost_at is not None
                    or not self._published["can_calibrate"] or self.calibration_requested):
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
                "elapsed": max(0, int(now - self.pipeline.start_time)) if active else None,
                "end_reason": self.end_reason,
                "error": self.error,
                "summary": self.summary,
                "storage_pending": self.storage_pending,
                "calibration_active": active and calibration.active,
                "calibration_message": calibration.message,
                "calibration_success": calibration.success,
                "calibration_progress": min(1.0, max(0.0, (now - calibration.started) / calibration.duration))
                if active and calibration.active else 0.0,
                "can_calibrate": active and not calibration.active and now >= self.pipeline.analytics.next_allowed,
                "last_frame": self.last_frame,
                "processed_fps": ((self.processed_frames - 1) / (self.last_frame - self.first_frame))
                if self.processed_frames >= 3 and self.last_frame - self.first_frame >= 1 else None,
                "phone_latency_ms": (self.pipeline.phone_detector.total_latency_ms / self.pipeline.phone_detector.completed)
                if active and self.pipeline.phone_detector.completed else None,
                "processing_gap_count": len(self.processing_gaps),
                "processing_gap_s": sum(self.processing_gaps),
            }

    def status(self):
        # The Streamlit thread reads a small snapshot rather than waiting for
        # MediaPipe or the final pending YOLO job to finish.
        with self.control_lock:
            last_frame = self._published["last_frame"]
            now = time.monotonic()
            stalled = last_frame is not None and now - last_frame >= FRAME_GAP_SECONDS
            input_stalled = self.last_input is not None and now - self.last_input >= FRAME_GAP_SECONDS
            reconnecting = self.connection_lost_at is not None
            deadline = self._camera_deadline()
            return dict(self._published, stopping=self.stopping.is_set(),
                        media_ended=self.media_ended.is_set(),
                        calibration_pending=self.calibration_requested,
                        frame_stalled=stalled,
                        input_stalled=input_stalled,
                        received_frames=self.received_frames,
                        incoming_fps=((self.received_frames - 1) / (self.last_input - self.first_input))
                        if self.received_frames > 1 and self.last_input - self.first_input >= 1 else None,
                        input_gaps=len(self.input_gaps),
                        gap_seconds=sum(end - begin for begin, end in self.input_gaps),
                        reconnecting=reconnecting,
                        recovery_seconds=max(0, int(deadline - now)),
                        can_calibrate=self._published["can_calibrate"] and not stalled and not reconnecting)

    def offer_frame(self, frame):
        """Keep only the newest pending input. The WebRTC callback never waits for inference."""
        with self.control_lock:
            if self.stopping.is_set():
                return self.waiting_preview
            now = time.monotonic()
            if now >= self._camera_deadline():
                self.wake.set()
                return self.waiting_preview
            if self.last_input is None:
                self.first_input = now
            elif now - self.last_input > REPORT_GAP_SECONDS:
                self.input_gaps.append((self.last_input, now))
            self.last_input = now
            self.received_frames += 1
            if self.pending_frame is not None:
                self.dropped_frames += 1
            self.pending_frame = (self.frame_generation, frame, now)
            if not self.processing:
                if self.frame_worker is None:
                    self.frame_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="exam-video")
                self.processing = True
                self.frame_worker.submit(self._process_pending_frames)
            return self.latest_preview

    def _process_pending_frames(self):
        while True:
            with self.control_lock:
                work, self.pending_frame = self.pending_frame, None
                if work is None or self.stopping.is_set():
                    self.processing = False
                    return
            generation, frame, received_at = work
            if time.monotonic() - received_at > REPORT_GAP_SECONDS:
                with self.control_lock:
                    self.dropped_frames += 1
                continue
            try:
                preview = self.recv(frame, generation=generation)
            except Exception as error:
                logger.warning("Browser preview generation failed (%s)", type(error).__name__)
                self.request_stop("Monitoring preview error")
                return
            with self.control_lock:
                if generation == self.frame_generation and not self.stopping.is_set():
                    self.latest_preview = preview

    def recv(self, frame, *, generation=None):
        """Decode BGR, analyze one frame, and return the annotated preview."""
        with self.lock:
            now = time.monotonic()
            image = None
            if not self.stopping.is_set() and (generation is None or generation == self.frame_generation):
                try:
                    reason = self._deadline_reason(now)
                    if reason:
                        self._finish(reason, interrupted=self.started and reason != "Time limit reached", now=now)
                        return self._preview(frame, None)
                    # Browser capture constraints are advisory. Bound the conversion and inference input.
                    if not (0 < frame.width <= 1920 and 0 < frame.height <= 1920
                            and frame.width * frame.height <= 1920 * 1080):
                        self.error = "Browser camera frame exceeds the supported resolution."
                        self._finish("Unsupported camera resolution", now=now)
                        return self._preview(frame, None)
                    # A frame must decode before it can claim a single-use assignment.
                    pixels = frame.to_ndarray(format="bgr24")
                    if not self.started:
                        if self.institutional:
                            self.pipeline.start(False, prepare=self.institutional.start)
                            self.next_access_check = now + 15
                        else:
                            self.pipeline.start(False, snapshot=self.snapshot)
                        self.started = True
                        logger.info("Browser examination admitted after the first decoded frame.")
                    now = time.monotonic()
                    if self.pipeline.remaining(now) == 0:
                        self._finish("Time limit reached", now=now)
                    else:
                        with self.control_lock:
                            calibrate = self.calibration_requested
                            self.calibration_requested = False
                            lost = self.connection_lost_at
                        if calibrate:
                            self.pipeline.request_calibration(now)
                        if lost is not None or (self.last_frame is not None and now - self.last_frame >= FRAME_GAP_SECONDS):
                            self.pipeline.interrupt_calibration(now)
                        image = self.pipeline.process(pixels, track_frame_gaps=generation is None)
                        with self.control_lock:
                            if (lost is not None and self.connection_lost_at == lost
                                    and (generation is None or generation == self.frame_generation)):
                                self.connection_lost_at = None
                                self.media_ended.clear()
                                self.camera_retry_until = None
                                logger.info("Decoded camera frames resumed in the existing trial.")
                        completed = time.monotonic()
                        if self.last_frame is not None and completed - self.last_frame > REPORT_GAP_SECONDS:
                            self.processing_gaps.append(completed - self.last_frame)
                        self.last_frame = completed
                        if self.first_frame is None:
                            self.first_frame = self.last_frame
                        self.processed_frames += 1
                        self.processing_ms += (self.last_frame - now) * 1000
                        self._publish(self.last_frame)
                except PermissionError:
                    self.error = "This examination is no longer available. Check your assignment with your administrator."
                    self._finish("Examination authorization ended", now=time.monotonic())
                except StorageUnavailable:
                    self.error = "The examination could not connect to institutional storage. Return to your assignments and retry."
                    self._finish("Institutional storage unavailable", now=time.monotonic())
                except Exception as error:
                    self.error = f"Browser frame processing failed ({type(error).__name__})."
                    self._finish("Monitoring error", now=time.monotonic())
            return self._preview(frame, image)

    @staticmethod
    def _preview(frame, image):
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
