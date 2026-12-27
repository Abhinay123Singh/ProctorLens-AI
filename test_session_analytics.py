import csv
import json
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from exam_monitor import ExamMonitor
from session_analytics import SessionAnalytics


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.session = SessionAnalytics(42, 100, cooldown=5)

    def test_empty_and_missing(self):
        report = self.session.summary([])
        self.assertEqual(report["unique_episodes"], 0)
        for key in ("session_duration_s", "average_webcam_fps", "average_phone_latency_ms"):
            self.assertIsNone(report[key])
        self.assertIsNone(report["phone_confidence"]["average"])
        self.assertEqual(report["timeline"], [])

    def test_union_and_statistics(self):
        report = self.session.summary([
            dict(event="Head Deviation", start_s=2, duration=4),
            dict(event="Head Deviation", start_s=3, duration=4),
            dict(event="Gaze Deviation", start_s=4, duration=4),
            dict(event="Phone Detected", start_s=5, confidence=.7),
            dict(event="Phone Detected", start_s=10)], 15)
        self.assertEqual(report["measured_union_s"], 6)
        self.assertEqual(report["event_duration_s"]["Head Deviation"]["total_s"], 5)
        self.assertEqual(report["duplicates_merged"], 1)
        self.assertEqual(report["phone_confidence"]["missing"], 1)
        self.assertEqual(report["phone_confidence"]["average"], .7)
        self.assertEqual(report["raw_event_count"], 5)

    def test_calibrations(self):
        s = self.session
        self.assertTrue(s.request(101))
        self.assertFalse(s.request(103))
        s.resume(111, "success")
        self.assertFalse(s.request(114))
        self.assertTrue(s.request(116))
        s.resume(126, "failed")
        self.assertTrue(s.request(131))
        report = s.finish(135, SimpleNamespace(events=[], completed=0))
        self.assertEqual(report["pause_s"], 24)
        self.assertEqual(report["monitoring_pauses"], 3)
        self.assertEqual(report["calibration_counts"],
                         dict(success=1, failed=1, blocked=2, interrupted=1))

    @patch("exam_monitor.time.monotonic")
    def test_live_api(self, clock):
        s = self.session
        monitor = ExamMonitor()
        for now in range(100, 106):
            clock.return_value = now
            s.frame(now)
            _, duration = monitor.monitor("Looking Left", "Gaze Uncertain", 1)
            s.observe(monitor, duration, "Frequent Finger Changes", now)
        self.assertEqual(monitor.events[0]["duration"], 3)
        self.assertEqual(s.records[1]["duration"], 5)
        phone = SimpleNamespace(events=[dict(event="Phone Detected", time="12:00:00",
                                             confidence=.78)], event_spans=[[103, 105]],
                                completed=4, total_latency_ms=300)
        report = s.finish(106, phone)
        self.assertEqual(report["average_phone_latency_ms"], 75)
        self.assertEqual(report["average_webcam_fps"], 1)
        self.assertEqual(report["timeline"][-1]["duration"], 2)
        self.assertEqual(len(phone.events[0]), 3)

    def test_reports(self):
        self.session.frame(100)
        self.session.frame(102)
        report = self.session.summary(self.session.records, 3)
        self.assertEqual(report["frame_gap_s"], 2)
        with TemporaryDirectory() as folder:
            js, csv_path = self.session.write(report, folder)
            self.assertEqual(js.name, "review_summary_42.json")
            self.assertEqual(csv_path.name, "review_timeline_42.csv")
            self.assertEqual(json.loads(js.read_text(encoding="utf-8")), report)
            with csv_path.open(encoding="utf-8") as file:
                row = next(csv.DictReader(file))
            self.assertEqual(row["confidence"], "")
            self.assertTrue(row["explanation"])

    def test_legacy_phone_missing_metrics(self):
        phone = SimpleNamespace(events=[dict(event="Phone Detected", time="12:21:30",
                                             confidence=float("nan"))])
        report = self.session.finish(112, phone)
        self.assertIsNone(report["average_phone_latency_ms"])
        self.assertIsNone(report["timeline"][0]["start_s"])
        self.assertEqual(report["timeline"][0]["priority"], "verify")
        json.dumps(report, allow_nan=False)

