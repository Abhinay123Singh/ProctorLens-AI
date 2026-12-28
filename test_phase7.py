"""Synthetic-only tests: no webcam, database session or candidate data."""
import csv
import json
import os
import time
import runpy
from contextlib import ExitStack, chdir
from unittest.mock import MagicMock
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

from evidence_capture import EvidenceCapture
from event_timeline import EventTimeline
from phone_detection import PhoneDetector
from report_generator import ReportGenerator
from session_analytics import SessionAnalytics


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.img = np.full((80, 160, 3), 100, np.uint8)
        self.when = datetime(2026, 1, 2, 12, 1, 2)
        self.analytics = SessionAnalytics("local-abc", 100)

    def writer(self, session="local-abc", consent=True, **options):
        store = EvidenceCapture(session, consent=consent, root=self.root/"evidence", **options)
        self.addCleanup(store.close)
        return store

    def detector(self):
        with patch("phone_detection.YOLO"):
            d = PhoneDetector()
        self.addCleanup(d.close)
        return d

    def test_consent(self):
        for value in (False, "YES", None):
            w = self.writer(consent=value)
            self.assertFalse(w.submit("exam-1", "No Face", self.img, 1, self.when))
        self.assertFalse((self.root/"evidence").exists())

    def test_types_and_weak_rejection(self):
        w = self.writer()
        for kind in ("Frequent Finger Changes", "Possible Phone", "Detection Uncertain"):
            self.assertFalse(w.submit("x", kind, self.img, 1, self.when))
        self.assertFalse(w.submit("phone-1", "Phone Detected", self.img, 1, self.when, score=.25))
        w = self.writer(enabled_types=["No Face"])
        self.assertFalse(w.submit("x", "Multiple Faces", self.img, 1, self.when))

    def test_numeric_folder_duplicate_cooldown_and_limit(self):
        w = self.writer(8, limit=2, cooldown=4)
        for key, stamp, accepted in [("a", 1, True), ("a", 6, False), ("b", 2, False),
                                     ("c", 7, True), ("d", 15, False)]:
            self.assertEqual(w.submit(key, "No Face", self.img, stamp, self.when), accepted)
        files = w.close()
        self.assertEqual(len(files), 2)
        self.assertNotEqual(files["a"]["evidence"], files["c"]["evidence"])
        self.assertTrue(files["a"]["evidence"].startswith("evidence/session_8/face_absence_"))
        self.assertFalse(w.submit("z", "No Face", self.img, 17, self.when))

    def test_safe_paths_and_manual_api(self):
        for name in ("../x", r"..\x", "C:/x", "", "..", "x:y"):
            with self.assertRaises(ValueError):
                self.writer(name)
        w = self.writer()
        path = Path(w.capture(self.img, "../unsafe:test", "local-abc"))
        self.assertEqual(path.parent, self.root/"evidence"/"session_local-abc")
        self.assertIsNone(w.capture(self.img, "x", "../outside"))

    def test_missing_and_failed_image(self):
        w = self.writer()
        self.assertFalse(w.submit("x", "No Face", None, 1, self.when))
        with patch("evidence_capture.cv2.imencode", return_value=(False, None)):
            self.assertTrue(w.submit("y", "Head Deviation", self.img, 2, self.when))
            self.assertEqual(w.close(), {})
        self.assertEqual(w.failures["y"], "Image write failed")

    def test_worker_association_and_final_measurement(self):
        d = self.detector()
        w = self.writer(annotate=True)
        d.on_confirmation = w.phone
        d._infer = lambda *args: ([([5, 5, 20, 20], .713)], 12)
        now = time.monotonic()
        analytics = SessionAnalytics("local-abc", now-2)
        d.detect_phone(self.img, frame_stamp=now-.6, captured_at=self.when)
        d._job.result(timeout=2)
        self.img[:] = 180
        d.detect_phone(self.img, frame_stamp=now-.2, captured_at=self.when)
        self.img[:] = 20
        d.close()  # Collect the pending confirmation before closing the writer.
        files = w.close()
        self.assertEqual(list(files), ["phone-1"])
        entry = files["phone-1"]
        self.assertEqual(entry["captured_at"], self.when.isoformat())
        image = cv2.imread(str(self.root / entry["evidence"]))
        self.assertAlmostEqual(image.mean(), 180, delta=1)
        self.assertTrue((self.root / entry["annotated"]).is_file())
        self.assertIsNone(d._submitted)
        report = analytics.finish(now+3, d, evidence=w, include_first_hit=True)
        row = report["observations"][0]
        self.assertAlmostEqual(row["duration"], .4)
        self.assertAlmostEqual(row["end_s"], 1.8)
        self.assertAlmostEqual(row["confirmed_s"], 1.8)
        self.assertEqual(row["confidence"], .713)
        self.assertEqual(row["evidence"], entry["evidence"])

    def test_stale_job(self):
        w = self.writer()
        d = self.detector()
        d.on_confirmation = w.phone
        d._infer = lambda *args: ([([1, 2, 30, 40], .84)], 20)
        now = time.monotonic()
        d._observe([([1, 2, 30, 40], .84)], now-2.3, "old")
        d.detect_phone(self.img, frame_stamp=now-2)
        d.close()
        self.assertFalse(d.events)
        self.assertFalse(w.close())

    def test_missing_duration(self):
        for spans in ([], [[101, 101]]):
            phone = SimpleNamespace(events=[{"event": "Phone Detected", "confidence": .7}],
                                    event_spans=spans)
            report = self.analytics.finish(110, phone, include_first_hit=True)
            self.assertIsNone(report["observations"][0]["duration"])
            self.assertTrue(report["observations"][0]["duration_reason"])
            self.assertIsNone(report["timeline"][0]["end_s"])

    def test_episode_expiry(self):
        d = self.detector()
        for stamp in (101, 101.3, 101.6, 106, 106.4):
            d._observe([([1, 2, 30, 40], .84)], stamp, "test")
        d._expire(110)
        summary = self.analytics.finish(115, d, include_first_hit=True)
        self.assertEqual([r["duration"] for r in summary["observations"]], [.6, .4])

    def test_reports_and_legacy_consistency(self):
        w = self.writer()
        w.submit("exam-1", "Head Deviation", self.img, 103, self.when)
        w.close()
        monitor = SimpleNamespace(warning_issued=True, event_start=100, events=[
            dict(event="Head Deviation", duration=3.06, time="12:01:02")])
        self.analytics.observe(monitor, 3.247, "Frequent Finger Changes", 103.247)
        report = self.analytics.finish(105, SimpleNamespace(events=[]), evidence=w)
        js, review = self.analytics.write(report, self.root)
        rows = json.loads(js.read_text(encoding="utf-8"))["observations"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["threshold_duration_s"], 3.06)
        self.assertNotIn("evidence", rows[1])
        with review.open(encoding="utf-8") as file:
            row = next(csv.DictReader(file))
        self.assertEqual(json.loads(row["event_ids"]), ["exam-1"])
        self.assertEqual(json.loads(row["evidence"]), [rows[0]["evidence"]])
        generator = ReportGenerator()
        generator.report_folder = self.root
        timeline = EventTimeline()
        timeline.reports_dir = self.root
        timeline.load_exam_report(generator.generate_report(rows[:1]))
        with timeline.generate_report().open(encoding="utf-8") as file:
            unified = next(csv.DictReader(file))
        self.assertEqual(unified["event_id"], "exam-1")
        self.assertEqual(unified["evidence"], rows[0]["evidence"])
        self.assertEqual(float(unified["duration"]), 3.247)

    def test_legacy_phone_csv(self):
        path = self.root/"phones.csv"
        path.write_text("event,confidence,time\nPhone Detected,0.64,10:00:00\n")
        t = EventTimeline()
        t.load_phone_report(path)
        self.assertEqual(t.events[0]["duration"], "")
        self.assertEqual(t.events[0]["evidence"], "")

    def test_retention_preview_and_explicit_cleanup(self):
        w = self.writer()
        w.submit("exam-1", "Gaze Deviation", self.img, 1, self.when)
        w.close()
        folder = w.folder(w.session)
        legacy = folder/"existing.jpg"
        legacy.touch()
        paths = w.retention(w.session, 0)
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].exists())
        w.retention(w.session, 0, delete=True)
        self.assertTrue(legacy.exists())
        self.assertFalse(paths[0].exists())

    def test_expired_evidence_cannot_be_served_or_previewed(self):
        import os
        import time
        from services import evidence_service

        writer = self.writer()
        writer.submit("exam-1", "Gaze Deviation", self.img, 1, self.when)
        ref = writer.close()["exam-1"]["evidence"]
        path = self.root / ref
        record = {"session_id": writer.session, "timeline": [{"evidence": [ref]}]}
        with patch.dict("os.environ", PL_EVIDENCE_RETENTION_DAYS="1"):
            self.assertIsNotNone(evidence_service.image(self.root, record, ref))
            old = time.time() - 2 * 86400
            os.utime(path, (old, old))
            self.assertIsNone(evidence_service.image(self.root, record, ref))
            self.assertIsNone(evidence_service.image(self.root, record, ref, thumbnail=True))
            self.assertTrue(path.is_file())

    def test_evidence_rejects_tiff_content_with_a_jpeg_filename(self):
        from PIL import Image
        from services import evidence_service

        ref = "evidence/session_fixture/renamed.jpg"
        path = self.root / ref
        path.parent.mkdir(parents=True)
        Image.new("RGB", (4, 4), "white").save(path, format="TIFF")
        report = dict(session_id="fixture", timeline=[{"evidence": [ref]}])
        self.assertIsNone(evidence_service.image(self.root, report, ref, thumbnail=True))

    def test_simulated_combined_session(self):
        """Run the real entrypoint against fake hardware and a fake MySQL adapter."""
        data, db = self.simulate_combined_session()
        reports = self.root / "reports"
        row = next(event for event in data["observations"] if event["event_id"] == "phone-1")
        self.assertEqual(row["event_id"], "phone-1")
        self.assertTrue((self.root/row["evidence"]).is_file())
        self.assertGreater(row["duration"], 0)
        phone_write = next(call for call in db.insert_event.call_args_list if call.args[2] == "Phone Detected")
        self.assertEqual(phone_write.args[4], row["duration"])
        self.assertEqual(data["end_reason"], "Camera frame unavailable")
        for pattern in ("phone_observations*.csv", "unified_timeline*.csv"):
            with next(reports.glob(pattern)).open() as file:
                saved = next(csv.DictReader(file))
            self.assertEqual(saved["event_id"], row["event_id"])
            self.assertEqual(saved["evidence"], row["evidence"])
            self.assertEqual(float(saved["duration"]), row["duration"])

    def test_desktop_q_releases_camera_and_allows_a_new_attempt(self):
        from services.monitor import busy

        first, _ = self.simulate_combined_session(keys=(ord("q"),))
        self.assertEqual(first["end_reason"], "Ended by user")
        self.assertFalse(busy(self.root))
        second, _ = self.simulate_combined_session(keys=(ord("Q"),))
        self.assertEqual(second["end_reason"], "Ended by user")
        self.assertNotEqual(first["session_id"], second["session_id"])

    def test_desktop_calibration_can_finalize_and_synchronize(self):
        from database import queued_status

        report, db = self.simulate_combined_session(keys=(ord("c"), ord("q")))
        self.assertEqual(report["end_reason"], "Ended by user")
        self.assertTrue(report["calibration_attempts"])
        self.assertEqual(queued_status(self.root)[report["session_id"]]["mysql_status"], "saved")
        db.finish_session.assert_called_once()

    def test_desktop_window_exception_releases_camera_and_lock(self):
        from services.monitor import busy

        report, _ = self.simulate_combined_session(window_error=RuntimeError("Synthetic display failure"))
        self.assertEqual(report["end_reason"], "Monitoring error")
        self.assertFalse(busy(self.root))

    def test_desktop_lock_blocks_a_second_monitor_before_hardware(self):
        import test_combined_phone
        from services.monitor import acquire

        handle = acquire(self.root)
        self.assertIsNotNone(handle)
        with handle, patch.object(test_combined_phone, "__file__", str(self.root / "test_combined_phone.py")), \
                patch.object(test_combined_phone, "monitor") as monitor:
            with self.assertRaisesRegex(SystemExit, "already running"):
                test_combined_phone.run_monitor()
        monitor.assert_not_called()

    def test_loading_the_desktop_entry_point_does_not_open_the_camera(self):
        script = Path(__file__).with_name("test_combined_phone.py")
        with patch("cv2.VideoCapture", side_effect=AssertionError("Host camera")) as camera, \
                patch("services.monitor.acquire", side_effect=AssertionError("Camera lock")) as acquire:
            runpy.run_path(str(script))
        camera.assert_not_called()
        acquire.assert_not_called()

    def simulate_combined_session(self, visibility=None, keys=(), window_error=None):
        script = self.root / "test_combined_phone.py"
        script.write_bytes(Path(__file__).with_name(script.name).read_bytes())
        reports = self.root / "reports"
        prior_reports = set(reports.glob("review_summary_*.json"))
        camera = MagicMock()
        camera.read.side_effect = [(True, self.img), (True, self.img * 2), (False, None)]
        db = MagicMock()
        db.__enter__.return_value = db
        db.create_session.return_value = 17
        db.identity.return_value = "synthetic/mysql"
        db.cursor.fetchone.return_value = (None, None)
        hands = MagicMock()
        hands.detect_hands.side_effect = lambda image, stamp: (image, [])
        vision = MagicMock()
        vision.FaceLandmarker.create_from_options.return_value.detect_for_video.return_value.face_landmarks = []
        modules = {"hand_tracking": SimpleNamespace(HandTracker=lambda: hands),
                   "mediapipe": MagicMock(), "mediapipe.tasks": MagicMock(),
                   "mediapipe.tasks.python": SimpleNamespace(BaseOptions=MagicMock(), vision=vision)}
        d = self.detector()
        d.check_interval = 0
        d._infer = lambda *args: ([([5, 6, 30, 50], .72)], 8)

        keypresses = iter(keys)

        def wait(_):
            # Make the first result available before the second fake camera read.
            if d._job:
                d._job.result(timeout=2)
            time.sleep(.01)
            return next(keypresses, 0)

        with ExitStack() as stack:
            stack.enter_context(chdir(self.root))
            stack.enter_context(patch.dict("sys.modules", modules))
            stack.enter_context(patch.dict(os.environ, PL_DB_USER="mock", PL_DB_PASSWORD="unused"))
            stack.enter_context(patch("database.Database", return_value=db))
            stack.enter_context(patch("phone_detection.PhoneDetector", return_value=d))
            stack.enter_context(patch("evidence_capture.__file__", str(script)))
            stack.enter_context(patch("event_timeline.__file__", str(script)))
            stack.enter_context(patch("builtins.input", side_effect=["Synthetic", "YES"]))
            stack.enter_context(patch("cv2.VideoCapture", return_value=camera))
            stack.enter_context(patch("cv2.waitKey", side_effect=wait))
            stack.enter_context(patch("cv2.getWindowProperty", side_effect=visibility, return_value=1))
            for method in ("namedWindow", "resizeWindow"):
                stack.enter_context(patch("cv2." + method))
            stack.enter_context(patch("cv2.imshow", side_effect=window_error))
            destroy_windows = stack.enter_context(patch("cv2.destroyAllWindows"))
            if window_error is None:
                runpy.run_path(str(script), run_name="__main__")
            else:
                with self.assertRaises(type(window_error)) as raised:
                    runpy.run_path(str(script), run_name="__main__")
                self.assertIs(raised.exception, window_error)
            camera.release.assert_called_once()
            destroy_windows.assert_called_once()
            hands.close.assert_called_once()
            vision.FaceLandmarker.create_from_options.return_value.close.assert_called_once()
        written, = set(reports.glob("review_summary_*.json")) - prior_reports
        return json.loads(written.read_text()), db

