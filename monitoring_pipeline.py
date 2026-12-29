"""Shared stateful frame analysis for the local and browser cameras."""
from contextlib import ExitStack
from datetime import datetime, timezone
import time

from services.data_service import durations
from services import portal


class MonitoringPipeline:
    """Own one set of detector state and resources for one examination.

    Callers serialize access. Camera acquisition and UI remain outside this class.
    """

    def __init__(self, root, *, calibration_control="C", browser=False, model_root=None):
        import cv2
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        from head_pose import HeadPose
        from gaze_detection import GazeDetector
        from exam_monitor import ExamMonitor
        from personal_calibration import PersonalCalibration
        from hand_tracking import HandTracker
        from gesture_analyzer import GestureAnalyzer
        from phone_detection import PhoneDetector

        self.root = root
        self.browser = browser
        self.cv2, self.np, self.mp = cv2, np, mp
        self.calibration_control = calibration_control
        self.resources = ExitStack()
        self.closed = False
        self.summary = None
        self.analytics = None
        try:
            assets = root if model_root is None else model_root
            delegate = None if model_root is None else BaseOptions.Delegate.CPU
            options = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(assets / "models" / "face_landmarker.task"),
                                         delegate=delegate),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=2,
            )
            self.detector = vision.FaceLandmarker.create_from_options(options)
            self.resources.callback(self.detector.close)
            self.head_pose = HeadPose()
            self.gaze_detector = GazeDetector()
            self.exam_monitor = ExamMonitor()
            self.calibration = PersonalCalibration(self.head_pose, self.gaze_detector,
                                                   control=calibration_control)
            hand_options = {} if model_root is None else {
                "model_path": assets / "models" / "hand_landmarker.task", "delegate": delegate,
            }
            self.tracker = HandTracker(**hand_options)
            self.resources.callback(self.tracker.close)
            self.analyzer = GestureAnalyzer()
            phone_options = {} if model_root is None else {"model_path": assets / "yolo11n.pt"}
            self.phone_detector = PhoneDetector("n", 416, higher=640,
                                                prompt_retry=browser, **phone_options)
            self.phone_cleanup = self.resources.enter_context(ExitStack())
            self.phone_cleanup.callback(self.phone_detector.close)
        except BaseException:
            self.close()
            raise

    def start(self, consent, *, prepare=None, snapshot=None):
        from session_analytics import SessionAnalytics
        from evidence_capture import EvidenceCapture

        if self.closed or self.analytics is not None:
            raise RuntimeError("Monitoring session already started or closed.")
        self.consent = consent is True
        self.start_time = time.monotonic()
        self.analytics = SessionAnalytics(None, self.start_time, cooldown=30)
        self.evidence_capture = EvidenceCapture(
            self.analytics.session_id, consent=self.consent,
            phone_min=self.phone_detector.confirm_threshold,
            enabled_types={"Phone Detected", "Head Deviation", "Gaze Deviation",
                           "Multiple Faces", "No Face"},
            cooldown=3, limit=100, annotate=False,
        )
        self.resources.callback(self.evidence_capture.close)
        self.snapshot = prepare(self.analytics.session_id, self.consent) if prepare else snapshot
        if self.evidence_capture.enabled:
            self.phone_detector.on_confirmation = self.evidence_capture.phone
        self.last_timestamp = -1

    def remaining(self, now=None):
        if self.snapshot is None:
            return None
        now = time.monotonic() if now is None else now
        return portal.remaining(self.start_time + self.analytics.paused_at(now), self.snapshot["minutes"], now)

    def request_calibration(self, now=None):
        now = time.monotonic() if now is None else now
        if self.closed or self.remaining(now) == 0:
            return False
        if self.analytics.request(now):
            self.calibration.start(now)
            self.phone_detector.pause_tracking()
            self.exam_monitor.reset_pending()
            return True
        return False

    def interrupt_calibration(self, now):
        if self.calibration.active:
            self.calibration.interrupt()
            self.analytics.resume(now, "interrupted", self.calibration.message)

    def process(self, frame, *, track_frame_gaps=True):
        if self.closed or self.analytics is None:
            raise RuntimeError("Monitoring session is inactive.")
        cv2, np, mp = self.cv2, self.np, self.mp
        analytics, consent = self.analytics, self.consent
        start_time, last_timestamp = self.start_time, self.last_timestamp
        detector, tracker = self.detector, self.tracker
        head_pose, gaze_detector = self.head_pose, self.gaze_detector
        exam_monitor, calibration = self.exam_monitor, self.calibration
        phone_detector, analyzer = self.phone_detector, self.analyzer
        evidence_capture = self.evidence_capture
        scheduled = self.snapshot is not None
        frame_stamp = time.monotonic()
        captured_at = datetime.now(timezone.utc) if consent else None
        analytics.frame(frame_stamp, track_gaps=track_frame_gaps)
        frame = cv2.flip(frame, 1)
        if frame.shape[:2] != (480, 640):
            frame = cv2.resize(frame, (640, 480))

        height, width = frame.shape[:2]

        # Generate timestamp
        timestamp = int(
            (time.monotonic() - start_time) * 1000
        )

        timestamp = max(
            timestamp, last_timestamp + 1
        )

        self.last_timestamp = timestamp

        # -----------------------------
        # FACE DETECTION
        # -----------------------------

        rgb_frame = cv2.cvtColor(
            frame, cv2.COLOR_BGR2RGB
        )

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=rgb_frame
        )

        result = detector.detect_for_video(
            mp_image, timestamp
        )

        faces = result.face_landmarks
        face_count = len(faces)

        gaze = "Gaze Unavailable"
        calibrating = calibration.active
        if calibrating:
            calibration.update(faces, time.monotonic())
            if not calibration.active:
                outcome = "success" if calibration.success else "failed"
                analytics.resume(time.monotonic(), outcome, calibration.message)
        if face_count != 1:
            head_pose.reset()

        if calibrating:
            face_status = "Look at center, eyes open" if face_count == 1 else "Need exactly one face"
            gaze = "Sampling" if calibration.active else "Sampling finished"

        elif face_count == 0:

            face_status = "No Face Detected"
            gaze_detector.reset()

        elif face_count > 1:

            face_status = "Multiple Faces Detected"
            gaze_detector.reset()

        else:

            landmarks = faces[0]

            face_status = head_pose.detect_direction(
                landmarks, smooth=True
            )

            if face_status == "Looking Forward":

                gaze = gaze_detector.detect_gaze(
                    landmarks, strict=True
                )

            else:

                gaze_detector.reset()
                gaze = "Gaze Uncertain"

        # -----------------------------
        # HAND DETECTION
        # -----------------------------

        # HandTracker draws on its input. Keep a clean view for YOLO.
        display, hands = tracker.detect_hands(frame.copy(), timestamp)
        original = frame
        if not calibrating:
            phone_detector.detect_phone(original, hands, captured_at=captured_at, frame_stamp=frame_stamp)
        frame = display

        total_fingers = sum(
            hand["finger_count"]
            for hand in hands
        )

        # -----------------------------
        # GESTURE ANALYSIS
        # -----------------------------

        if hands and not calibrating:

            gesture_result = analyzer.update(
                total_fingers
            )

            changes = gesture_result["changes"]
            pattern = gesture_result["pattern"]
            gesture_status = gesture_result["status"]

        else:

            analyzer.reset()

            changes = 0
            pattern = []
            gesture_status = "Gesture tracking paused" if calibrating else "No Hand Visible"

        # Draw facial landmarks
        for landmarks in faces:

            for landmark in landmarks:

                if not (0 <= landmark.x <= 1 and 0 <= landmark.y <= 1):
                    continue
                x = int(landmark.x * width)
                y = int(landmark.y * height)

                cv2.circle(
                    frame,
                    (x, y),
                    1,
                    (0, 255, 0),
                    -1
                )

        # Draw phone bounding boxes
        frame = phone_detector.draw_boxes(frame)

        # -----------------------------
        # EXAM MONITORING
        # -----------------------------

        previous_warnings = len(exam_monitor.events)
        monitor_status, duration = exam_monitor.monitor(
            face_status,
            gaze,
            face_count,
            calibrating=calibrating
        )
        if not calibrating:
            analytics.observe(exam_monitor, duration, gesture_status, time.monotonic())
        if evidence_capture.enabled and len(exam_monitor.events) > previous_warnings:
            evidence_capture.submit(f"exam-{len(exam_monitor.events)}",
                                    exam_monitor.events[-1]["event"], original,
                                    frame_stamp, captured_at)

        now = time.monotonic()
        adjusted_start = start_time + analytics.paused_at(now)
        elapsed = int(now - adjusted_start)

        if scheduled:
            elapsed = self.remaining(now)
        minutes = elapsed // 60
        seconds = elapsed % 60

        timer = f"{minutes:02d}:{seconds:02d}"

        # -----------------------------
        # INFORMATION PANEL
        # -----------------------------

        panel = np.full(
            (480, 480, 3),
            (30, 30, 30),
            dtype=np.uint8
        )

        green = (0, 255, 0)
        white = (255, 255, 255)
        yellow = (0, 255, 255)
        orange = (0, 165, 255)

        phone_color = (
            green
            if phone_detector.status == "No Phone Detected"
            else orange
        )

        monitor_color = (
            green
            if monitor_status.startswith("Normal")
            else orange
        )

        wait = analytics.next_allowed - time.monotonic()
        calibration_text = calibration.message
        if wait > 0:
            calibration_text = calibration_text.split(".")[0] + f" | {self.calibration_control} in {wait:.0f}s"
        phone_lines = [phone_detector.status] if self.browser else phone_detector.debug_lines(
            analytics.frames / max(time.monotonic() - start_time, 0.001))
        lines = [
            ("PROCTORLENS AI | Evidence " + ("ON" if evidence_capture.enabled else "OFF"),
             orange if evidence_capture.enabled else green),
            (("Paused: " if calibration.active else
              "Remaining: " if scheduled else "Exam time: ")+timer, white),
            (calibration_text, orange if calibration.message.startswith("Failed") else yellow),
            ("--- FACE ANALYSIS ---", yellow),
            (f"Faces: {face_count}", white),
            (face_status, white),
            (gaze, white),
            ("--- HAND ANALYSIS ---", yellow),
            (f"Hands: {len(hands)}", white),
            (f"Total Fingers: {total_fingers}", white),
            (f"Finger Changes: {changes}", white),
            (f"Pattern: {pattern[-6:]}", white),
            (gesture_status, white),
            ("--- PHONE DETECTION ---", yellow),
            *((line, phone_color) for line in phone_lines),
            ("--- EXAM MONITOR ---", yellow),
            (monitor_status, monitor_color),
            (
                f"Warnings: {exam_monitor.warning_count}",
                orange
            ),
            ("All observations require human review", yellow)
        ]

        for index, (text, color) in enumerate(lines):

            cv2.putText(
                panel,
                text,
                (15, 19 + index * 21),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                color,
                1,
                cv2.LINE_AA
            )

        combined_frame = np.hstack(
            (frame, panel)
        )


        return combined_frame

    def close(self, *, diagnostics=False):
        if self.closed:
            return
        self.closed = True
        try:
            if hasattr(self, "phone_cleanup"):
                self.phone_cleanup.close()
                if diagnostics:
                    self.phone_detector.save_diagnostics(self.root / "reports")
        finally:
            self.resources.close()

    def finish(self, end_reason, *, now=None, interrupted=False, diagnostics=False):
        if self.summary is not None:
            return self.summary
        now = time.monotonic() if now is None else now
        if interrupted:
            last_frame = self.analytics.last_frame
            self.analytics.records.append(dict(event="Camera interruption",
                                               start_s=(last_frame if last_frame is not None else now)-self.start_time,
                                               duration=now-last_frame if last_frame is not None else None))
        try:
            self.close(diagnostics=diagnostics)
        except Exception as error:
            print("Monitoring resource cleanup failed", type(error).__name__)
        summary = self.analytics.finish(now, self.phone_detector, evidence=self.evidence_capture,
                                        include_first_hit=True)
        summary["automatic_evidence_consent"] = self.consent
        summary["end_reason"] = end_reason
        if self.snapshot is not None:
            summary.update(self.snapshot)
            summary["reviewer_remarks"] = []
            summary["evidence_references"] = sorted({r for e in summary["timeline"]
                                                     for r in (e.get("evidence") or [])})
        timing = durations(summary)
        summary.update(planned_duration_s=timing["planned_duration_s"],
                       active_duration_s=timing["active_duration_s"])
        self.summary = summary
        return summary
