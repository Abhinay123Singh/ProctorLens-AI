"""Browser milestone regression checks using generated frames and mocked models."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from fractions import Fraction
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import av
import numpy as np

from dashboard_ui import browser_monitor
from phone_detection import PhoneDetector
from video_processor import ExamVideoProcessor, MonitoringStartupError, TrialBusyError


class BrowserWebcamTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(TemporaryDirectory()))
        vision = MagicMock()
        self.face = vision.FaceLandmarker.create_from_options.return_value
        self.face.detect_for_video.return_value.face_landmarks = []
        self.hands = MagicMock()
        self.hands.detect_hands.side_effect = lambda image, stamp: (image, [])
        self.stack.enter_context(patch.dict("sys.modules", {
            "hand_tracking": SimpleNamespace(HandTracker=lambda: self.hands),
            "mediapipe": MagicMock(),
            "mediapipe.tasks": MagicMock(),
            "mediapipe.tasks.python": SimpleNamespace(BaseOptions=MagicMock(), vision=vision),
        }))
        with patch("phone_detection.YOLO"):
            self.phone = PhoneDetector("n", 416, higher=640)
        self.stack.callback(self.phone.close)
        self.phone.check_interval = 0
        self.phone._infer = lambda *args: ([([20, 20, 80, 90], .72)], 8)
        self.stack.enter_context(patch("phone_detection.PhoneDetector", return_value=self.phone))
        self.stack.enter_context(patch("cv2.VideoCapture", side_effect=AssertionError("Host camera")))
        self.stack.enter_context(patch("pymysql.connect", side_effect=AssertionError("Live database")))

    def processor(self):
        processor = ExamVideoProcessor(self.root, consent=True, minutes=1)
        self.stack.callback(processor.stop)
        return processor

    def frame(self, value=100, pts=1):
        frame = av.VideoFrame.from_ndarray(np.full((480, 640, 3), value, np.uint8), format="bgr24")
        frame.pts = pts
        frame.time_base = Fraction(1, 30)
        return frame

    def test_camera_consent_and_capacity(self):
        with self.assertRaises(PermissionError):
            ExamVideoProcessor(self.root, consent=False)
        self.face.close.assert_not_called()
        first = self.processor()
        with self.assertRaises(TrialBusyError):
            ExamVideoProcessor(self.root, consent=True)
        first.stop()
        self.face.close.assert_called_once()
        self.hands.close.assert_called_once()
        self.assertIsNone(first.status()["summary"])

    def test_partial_model_initialization_closes_detectors_and_releases_capacity(self):
        with patch("phone_detection.PhoneDetector", side_effect=RuntimeError("synthetic load failure")), \
                self.assertLogs("video_processor", level="ERROR"):
            with self.assertRaisesRegex(MonitoringStartupError, "loading monitoring models"):
                self.processor()
        self.face.close.assert_called_once()
        self.hands.close.assert_called_once()
        second = self.processor()
        self.assertFalse(second.status()["ended"])

    def test_watchdog_start_failure_closes_pipeline_and_releases_capacity(self):
        with patch("video_processor.Thread.start", side_effect=RuntimeError("synthetic thread failure")), \
                self.assertLogs("video_processor", level="ERROR"):
            with self.assertRaisesRegex(MonitoringStartupError, "starting the monitoring watchdog"):
                self.processor()
        self.face.close.assert_called_once()
        self.hands.close.assert_called_once()
        self.assertFalse(self.processor().status()["ended"])

    def test_oversize_frame_is_rejected_before_color_conversion(self):
        processor = self.processor()
        frame = MagicMock(width=1921, height=1080, pts=None, time_base=None)
        preview = processor.recv(frame)
        frame.to_ndarray.assert_not_called()
        self.assertEqual((preview.width, preview.height), (1120, 480))
        self.assertTrue(processor.status()["ended"])
        self.assertFalse(processor.status()["started"])
        self.assertIn("supported resolution", processor.status()["error"])

    def test_decode_failure_does_not_consume_institutional_assignment(self):
        processor = self.processor()
        processor.institutional = MagicMock()
        frame = MagicMock(width=640, height=480, pts=None, time_base=None)
        frame.to_ndarray.side_effect = ValueError("undecodable frame")

        processor.recv(frame)

        processor.institutional.start.assert_not_called()
        self.assertTrue(processor.status()["ended"])
        self.assertFalse(processor.status()["started"])
        self.assertIsNone(processor.status()["summary"])
        self.face.close.assert_called_once()

    def test_full_frame_pipeline_and_analytics(self):
        processor = self.processor()
        result = asyncio.run(processor.recv_queued([self.frame(10), self.frame(100, pts=2)]))[0]
        self.assertEqual((result.width, result.height, result.pts), (1120, 480, 2))
        self.assertEqual(result.time_base, Fraction(1, 30))
        self.assertEqual(processor.pipeline.analytics.frames, 1)
        self.phone._job.result(timeout=2)
        processor.recv(self.frame(120))
        self.phone._job.result(timeout=2)
        processor.stop()
        summary = processor.status()["summary"]
        self.assertTrue(summary["synthetic"])
        self.assertTrue(summary["browser_camera_consent"])
        self.assertFalse(summary["automatic_evidence_consent"])
        self.assertEqual(summary["raw_event_count"], 1)
        self.assertEqual(summary["observations"][0]["event"], "Phone Detected")
        self.assertEqual(summary["observations"][0]["confidence"], .72)
        self.assertEqual(summary["unique_episodes"], 1)
        self.assertEqual(summary["planned_duration_s"], 60)
        self.assertTrue(summary["candidate_id"].startswith("SYNTHETIC-"))
        self.assertEqual(list(self.root.iterdir()), [])
        json.dumps(summary, allow_nan=False)
        self.face.detect_for_video.assert_called()
        self.hands.detect_hands.assert_called()
        self.face.close.assert_called_once()

    def test_concurrent_stop_and_disconnect_finalize_once(self):
        processor = self.processor()
        processor.recv(self.frame())
        self.assertTrue(processor.calibrate())
        self.assertFalse(processor.calibrate())
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(processor.stop), pool.submit(processor.on_ended)]
            for future in futures:
                future.result(timeout=5)
        summary = processor.status()["summary"]
        self.assertTrue(processor.ended.is_set())
        self.assertEqual(summary["calibration_status"], "interrupted")
        self.assertGreaterEqual(summary["pause_s"], 0)
        self.assertEqual(len(summary["calibration_attempts"]), 2)
        self.face.close.assert_called_once()
        self.hands.close.assert_called_once()
        self.assertFalse(processor.recv(self.frame()).to_ndarray().any())
        self.assertIs(processor.status()["summary"], summary)

    def test_timeout_before_first_frame_releases_resources(self):
        processor = self.processor()
        with processor.lock:
            processor.created = time.monotonic() - 46
        self.assertTrue(processor.ended.wait(3))
        self.assertIn("timed out", processor.status()["end_reason"])
        self.assertIsNone(processor.status()["summary"])
        self.face.close.assert_called_once()

    def test_browser_callback_keeps_one_pending_frame_when_analysis_is_busy(self):
        processor = self.processor()
        entered, release, second = Event(), Event(), Event()
        seen = []
        original = processor.recv

        def slow_analysis(frame, **kwargs):
            seen.append(frame.pts)
            if len(seen) == 1:
                entered.set()
                self.assertTrue(release.wait(3))
            result = original(frame, **kwargs)
            if len(seen) == 2:
                second.set()
            return result

        with patch.object(processor, "recv", side_effect=slow_analysis):
            try:
                self.assertIs(processor.offer_frame(self.frame(pts=1)), processor.waiting_preview)
                self.assertTrue(entered.wait(3))
                self.assertFalse(processor.status()["started"])
                processor.offer_frame(self.frame(pts=2))
                processor.offer_frame(self.frame(pts=3))
                self.assertEqual(processor.pending_frame[1].pts, 3)
            finally:
                release.set()
            self.assertTrue(second.wait(3))
        processor.stop()
        self.assertEqual(seen, [1, 3])
        self.assertEqual(processor.summary["dropped_input_frames"], 1)
        self.assertEqual(processor.summary["frame_gaps"], 0)
        self.assertEqual(processor.summary["frame_gap_basis"], "decoded_callback")

    def test_processing_gap_is_reported_separately_from_callback_input(self):
        processor = self.processor()
        processor.source_revision = "a" * 40
        processor.recv(self.frame())
        with processor.lock, processor.control_lock:
            processor.last_frame = time.monotonic() - 2
            processor.first_input = processor.last_input = time.monotonic()
        completed = Event()
        original = processor.recv

        def process_frame(frame, **kwargs):
            result = original(frame, **kwargs)
            completed.set()
            return result

        with patch.object(processor, "recv", side_effect=process_frame):
            processor.offer_frame(self.frame(pts=2))
            self.assertTrue(completed.wait(3))
        processor.stop()
        self.assertEqual(processor.summary["source_revision"], "a" * 40)
        self.assertEqual(processor.summary["frame_gaps"], 0)
        self.assertEqual(processor.summary["processing_gap_count"], 1)
        self.assertGreaterEqual(processor.summary["processing_gap_s"], 2)

    def test_input_can_recover_after_twelve_second_gap_without_a_new_exam(self):
        processor = self.processor()
        processor.reconnect = True
        processor.recv(self.frame())
        session = processor.pipeline.analytics.session_id
        with processor.control_lock:
            processor.pipeline.start_time -= 12
            processor.pipeline.analytics.start -= 12
            processor.first_input = processor.last_input = time.monotonic() - 12
        resumed = Event()
        original = processor.recv

        def process_recovered_frame(frame, **kwargs):
            result = original(frame, **kwargs)
            resumed.set()
            return result

        with patch.object(processor, "recv", side_effect=process_recovered_frame):
            processor.offer_frame(self.frame(pts=2))
            self.assertTrue(resumed.wait(3))
        processor.stop()
        self.assertEqual(processor.summary["session_id"], session)
        self.assertEqual(processor.summary["frame_gaps"], 1)
        self.assertGreaterEqual(processor.summary["frame_gap_s"], 12)

    def test_frame_stall(self):
        processor = self.processor()
        processor.recv(self.frame())
        with processor.lock:
            processor.last_frame = time.monotonic() - 11
        self.assertTrue(processor.ended.wait(3))
        summary = processor.status()["summary"]
        self.assertEqual(summary["end_reason"], "Camera frame unavailable")
        self.assertEqual(summary["frame_gaps"], 1)
        self.assertGreaterEqual(summary["frame_gap_s"], 0)

    def test_startup_disconnect_can_retry_without_claiming_a_session(self):
        processor = self.processor()
        processor.reconnect = True
        processor.on_ended()
        self.assertTrue(processor.status()["reconnecting"])
        self.assertFalse(processor.status()["started"])
        self.assertFalse(processor.status()["stopping"])
        processor.recv(self.frame())
        self.assertTrue(processor.status()["started"])
        self.assertFalse(processor.status()["reconnecting"])

    def test_one_controlled_retry_can_receive_first_frame_without_starting_another_exam(self):
        processor = self.processor()
        processor.reconnect = True
        processor.on_ended()
        with processor.lock:
            processor.created -= 40
        self.assertTrue(processor.allow_camera_retry())
        self.assertFalse(processor.allow_camera_retry())
        self.assertGreater(processor.status()["recovery_seconds"], 5)
        self.assertFalse(processor.status()["started"])
        processor.recv(self.frame())
        self.assertTrue(processor.status()["started"])
        self.assertFalse(processor.status()["reconnecting"])
        self.assertFalse(processor.status()["media_ended"])
        processor.stop()
        self.face.close.assert_called_once()

    def test_late_first_frame_cannot_admit_an_expired_trial(self):
        processor = self.processor()
        processor.reconnect = True
        processor.on_ended()
        with processor.lock:
            processor.created -= 46
        processor.recv(self.frame())
        status = processor.status()
        self.assertTrue(status["ended"])
        self.assertFalse(status["started"])
        self.assertIsNone(status["summary"])
        self.assertEqual(status["end_reason"], "Camera disconnected before the first frame")

    def test_reconnect_keeps_the_exam_and_releases_after_a_bounded_outage(self):
        processor = self.processor()
        processor.reconnect = True
        processor.recv(self.frame())
        analytics = processor.pipeline.analytics
        self.assertTrue(processor.calibrate())
        processor.on_ended()
        self.assertFalse(processor.status()["can_calibrate"])
        processor.recv(self.frame())
        self.assertIs(processor.pipeline.analytics, analytics)
        self.assertFalse(processor.status()["calibration_active"])
        self.assertFalse(processor.status()["media_ended"])
        processor.on_ended()
        with processor.lock:
            processor.last_frame -= 21
        processor.wake.set()
        self.assertTrue(processor.ended.wait(3))
        summary = processor.status()["summary"]
        self.assertEqual(summary["session_id"], analytics.session_id)
        self.assertEqual(summary["end_reason"], "Browser camera disconnected")
        self.assertEqual(summary["calibration_status"], "interrupted")

    def test_recovered_frame_gap_interrupts_calibration_without_restarting_the_exam(self):
        processor = self.processor()
        processor.recv(self.frame())
        self.assertTrue(processor.calibrate())
        session = processor.pipeline.analytics.session_id
        with processor.lock:
            processor.last_frame -= 3
            processor.pipeline.analytics.last_frame -= 3
            processor._publish(time.monotonic())
        self.assertTrue(processor.status()["frame_stalled"])
        self.assertFalse(processor.status()["can_calibrate"])
        processor.recv(self.frame())
        self.assertFalse(processor.status()["frame_stalled"])
        self.assertFalse(processor.status()["calibration_active"])
        self.assertEqual(processor.pipeline.analytics.session_id, session)
        processor.stop()
        self.assertEqual(processor.status()["summary"]["calibration_status"], "interrupted")
        self.assertEqual(processor.status()["summary"]["frame_gaps"], 1)

    def test_access_interruption_is_reported_without_a_camera_gap(self):
        processor = self.processor()
        processor.recv(self.frame())
        with processor.lock:
            processor.institutional = MagicMock()
            processor.institutional.check.side_effect = PermissionError("access revoked")
            processor.next_access_check = 0
        processor.wake.set()
        self.assertTrue(processor.ended.wait(3))
        summary = processor.status()["summary"]
        self.assertEqual(summary["end_reason"], "Institutional examination access interrupted")
        self.assertEqual(summary["frame_gaps"], 0)

    def test_staff_end_request_persists_the_existing_report(self):
        processor = self.processor()
        processor.recv(self.frame())
        run = MagicMock()
        run.check.return_value = True
        with processor.lock:
            processor.institutional = run
            processor.next_access_check = 0
        processor.wake.set()
        self.assertTrue(processor.ended.wait(3))
        report = processor.status()["summary"]
        self.assertEqual(report["end_reason"], "Ended by authorized examination staff")
        self.assertEqual(report["mysql_status"], "institutional")
        run.persist.assert_called_once_with(report)

    def test_periodic_database_check_does_not_lock_the_frame_callback(self):
        processor = self.processor()
        processor.recv(self.frame())
        started, release = Event(), Event()

        def check():
            started.set()
            release.wait(4)

        with processor.lock:
            processor.institutional = MagicMock()
            processor.institutional.check.side_effect = check
            processor.next_access_check = 0
        processor.wake.set()
        try:
            self.assertTrue(started.wait(2))
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(pool.submit(processor.recv, self.frame(50)).result(timeout=2).width, 1120)
            self.assertEqual(processor.processed_frames, 2)
        finally:
            release.set()

    def test_time_limit_and_session_isolation(self):
        first = self.processor()
        first.recv(self.frame())
        with first.lock:
            first.pipeline.start_time = time.monotonic() - 61
            first.pipeline.analytics.start = first.pipeline.start_time
        first.recv(self.frame())
        summary = first.status()["summary"]
        self.assertEqual(summary["end_reason"], "Time limit reached")
        self.assertFalse(first.calibrate())
        with patch("phone_detection.YOLO"):
            fresh_phone = PhoneDetector("n", 416, higher=640)
        self.stack.callback(fresh_phone.close)
        fresh_phone._infer = lambda *args: ([], 8)
        with patch("phone_detection.PhoneDetector", return_value=fresh_phone):
            second = self.processor()
        self.assertNotEqual(first.key, second.key)
        self.assertNotEqual(first.snapshot["candidate_id"], second.snapshot["candidate_id"])
        self.assertIsNot(first.pipeline.phone_detector, second.pipeline.phone_detector)
        self.assertIsNone(second.status()["summary"])
        first.on_ended()
        self.assertFalse(second.ended.is_set())
        second.recv(self.frame())
        second.stop()
        new_summary = second.status()["summary"]
        self.assertNotEqual(summary["session_id"], new_summary["session_id"])
        self.assertEqual(new_summary["raw_event_count"], 0)

    def test_processing_failure_finalizes_and_closes(self):
        processor = self.processor()
        with patch.object(processor.pipeline, "process", side_effect=RuntimeError("synthetic failure")):
            result = processor.recv(self.frame())
        status = processor.status()
        self.assertTrue(status["ended"])
        self.assertIn("processing failed", status["error"])
        self.assertEqual(status["summary"]["end_reason"], "Monitoring error")
        self.assertFalse(result.to_ndarray().any())
        self.face.close.assert_called_once()
        self.hands.close.assert_called_once()

    def test_manual_stop_is_nonblocking_and_stops_queued_processing(self):
        processor = self.processor()
        processor.recv(self.frame())
        with processor.lock:
            processor.request_stop()
            self.assertTrue(processor.status()["stopping"])
            self.assertFalse(processor.status()["ended"])
            self.assertEqual(asyncio.run(processor.recv_queued([self.frame()])), [])
        self.assertTrue(processor.ended.wait(3))
        with patch.object(processor.pipeline, "process") as process:
            self.assertEqual(asyncio.run(processor.recv_queued([self.frame()])), [])
            self.assertFalse(processor.recv(self.frame()).to_ndarray().any())
            process.assert_not_called()
        self.assertIsNone(self.phone.model)
        self.assertEqual(processor.status()["summary"]["end_reason"], "Ended by user")
        self.face.close.assert_called_once()

    def test_disconnect_requests_shutdown_and_preserves_first_reason(self):
        processor = self.processor()
        processor.recv(self.frame())
        processor.on_ended()
        processor.request_stop("Ended by user")
        self.assertTrue(processor.ended.wait(3))
        status = processor.status()
        self.assertTrue(status["media_ended"])
        self.assertEqual(status["summary"]["end_reason"], "Browser camera disconnected")
        self.assertEqual(status["summary"]["frame_gaps"], 1)
        self.face.close.assert_called_once()

    def test_watchdog_automatic_timeout_without_another_frame(self):
        processor = self.processor()
        processor.recv(self.frame())
        with processor.lock:
            processor.pipeline.start_time = time.monotonic() - 61
            processor.pipeline.analytics.start = processor.pipeline.start_time
        processor.wake.set()
        self.assertTrue(processor.ended.wait(3))
        self.assertEqual(processor.status()["summary"]["end_reason"], "Time limit reached")
        self.assertTrue(processor.status()["stopping"])
        self.assertFalse(processor.status()["media_ended"])
        processor.on_ended()
        self.assertTrue(processor.status()["media_ended"])

    def test_calibration_control_pauses_and_resumes_with_success(self):
        from test_personal_calibration import face
        processor = self.processor()
        processor.recv(self.frame())
        self.assertNotIn("C:", processor.status()["calibration_message"])
        self.assertTrue(processor.request_calibration())
        self.assertFalse(processor.request_calibration())
        processor.recv(self.frame())
        self.assertTrue(processor.status()["calibration_active"])
        pipeline = processor.pipeline
        self.face.detect_for_video.return_value.face_landmarks = [face()]
        with processor.lock:
            start = pipeline.calibration.started
            remaining = pipeline.remaining(start)
            for step in range(1, 40):
                with patch("monitoring_pipeline.time.monotonic", return_value=start + step / 4):
                    pipeline.process(self.frame().to_ndarray(format="bgr24"))
            processor._publish(start + 9.75)
            self.assertEqual(processor.status()["remaining"], remaining)
            self.assertGreater(processor.status()["calibration_progress"], .9)
            with patch("monitoring_pipeline.time.monotonic", return_value=start + 10):
                pipeline.process(self.frame().to_ndarray(format="bgr24"))
            processor._publish(start + 11)
            status = processor.status()
            self.assertFalse(status["calibration_active"])
            self.assertTrue(status["calibration_success"])
            self.assertLess(status["remaining"], remaining)
            self.assertNotIn("C:", status["calibration_message"])
            processor._finish("Ended by user", now=start + 11)
        self.assertAlmostEqual(processor.status()["summary"]["pause_s"], 10)

    def test_transport_requires_frontend_ack_and_server_cleanup(self):
        transport = browser_monitor.BrowserTransport()
        processor = self.processor()
        processor.recv(self.frame())
        context = SimpleNamespace(
            state=SimpleNamespace(playing=True, signalling=False),
            input_video_track=object(), output_video_track=object(),
        )
        transport.observe(context)
        processor.stop()
        transport.request_shutdown()
        self.assertFalse(transport.shutdown_confirmed(processor.status(), now=time.monotonic() + 5))
        context.state.playing = False
        transport.on_change(processor)
        self.assertFalse(transport.shutdown_confirmed(processor.status(), now=time.monotonic() + 5))
        context.input_video_track = context.output_video_track = None
        processor.on_ended()
        self.assertFalse(transport.shutdown_confirmed(processor.status(), now=transport.idle_since))
        self.assertTrue(transport.shutdown_confirmed(processor.status(), now=time.monotonic() + 5))
        self.assertIsNotNone(processor.status()["summary"])

    def test_mode_selection_preserves_local_gate(self):
        with patch.dict(os.environ, PL_LOCAL="1", PL_BROWSER="1"):
            self.assertFalse(browser_monitor.enabled())
        with patch.dict(os.environ, PL_LOCAL="0", PL_BROWSER="0"):
            self.assertFalse(browser_monitor.enabled())
        with patch.dict(os.environ, PL_LOCAL="0", PL_BROWSER="1"):
            self.assertTrue(browser_monitor.enabled())

    def test_head_deviation_and_no_face_flow_to_browser_report(self):
        from test_personal_calibration import face
        processor = self.processor()
        self.phone._infer = lambda *args: ([], 5)
        self.face.detect_for_video.return_value.face_landmarks = [face(head=.25)]
        processor.recv(self.frame())
        start = processor.pipeline.start_time
        with processor.lock:
            # Exercise the real shared face monitor on independent frame times.
            image = self.frame().to_ndarray(format="bgr24")
            for step in range(1, 10):
                with patch("monitoring_pipeline.time.monotonic", return_value=start + step / 2):
                    processor.pipeline.process(image)
            self.face.detect_for_video.return_value.face_landmarks = []
            for step in range(10, 24):
                with patch("monitoring_pipeline.time.monotonic", return_value=start + step / 2):
                    processor.pipeline.process(image)
            processor._finish("Ended by user", now=start + 12)
        summary = processor.status()["summary"]
        observations = summary["observations"]
        self.assertEqual([row["event"] for row in observations], ["Head Deviation", "No Face"])
        self.assertGreaterEqual(observations[0]["duration"], 3)
        self.assertGreaterEqual(observations[1]["duration"], 5)
        self.assertEqual(summary["unique_episodes"], 2)
        self.assertFalse(summary["automatic_evidence_consent"])

    def test_failed_cloud_provisioning_releases_trial_capacity(self):
        from cloud_models import ModelUnavailable
        with patch("cloud_models.ensure_models", side_effect=ModelUnavailable("synthetic failure")):
            with self.assertRaises(ModelUnavailable):
                ExamVideoProcessor(self.root, consent=True, minutes=1, cloud=True)
        self.face.close.assert_not_called()
        processor = self.processor()
        processor.stop()
        self.face.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
