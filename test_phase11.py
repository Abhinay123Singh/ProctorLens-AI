"""Isolated regression checks for finalization and the optional MySQL mirror."""
import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
from pathlib import Path
from concurrent.futures import Future
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from openpyxl import load_workbook
import pymysql

from database import mirror
from services import data_service, report_service
from session_analytics import SessionAnalytics
from phone_detection import PhoneDetector


class Phase11Tests(unittest.TestCase):
    def test_valid_inference_uses_the_frame_clock_at_track_expiry(self):
        with patch("phone_detection.YOLO"):
            detector = PhoneDetector()
        self.addCleanup(detector.close)
        strong = [([8, 8, 38, 48], .75)]
        detector._observe(strong, 10, "first")
        detector._observe(strong, 10.3, "confirmation")
        detector._observe([], 11, "weak 1")
        detector._observe([], 11.5, "weak 2")
        detector._observe([], 12, "weak 3")
        detector.last_check = 12.7
        detector._clock = "12:00:00"
        detector._first = 10
        detector._result = ("test", 416, [])
        detector._job = Future()
        detector._job.set_result((strong, 200))
        with patch("phone_detection.time.monotonic", return_value=12.9):
            detector._expire(12.9)
            detector._collect()
        self.assertEqual(len(detector.events), 1)
        self.assertEqual(detector.event_spans[0], [10.3, 12.7])

    def test_mirror_commits_once_and_closes_on_success(self):
        summary = self.summary()
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("pymysql.connect", return_value=self.connection()) as connect:
            connection = connect.return_value
            cursor = connection.cursor.return_value
            result = mirror(summary, "O'Example", 0, 1)
        self.assertEqual(result, dict(mysql_status="saved", mysql_session_id=42, mysql_server="server/schema"))
        connection.commit.assert_called_once()
        connection.rollback.assert_not_called()
        connection.close.assert_called_once()
        cursor.close.assert_called_once()
        candidate_insert, event_insert, update = cursor.execute.call_args_list[-4:-1]
        self.assertNotIn("O'Example", candidate_insert.args[0])
        self.assertEqual(candidate_insert.args[1][0], "O'Example")
        self.assertEqual(event_insert.args[1], (42, "18:30:00", "Phone Detected", "Object Detection", 2, 75, "YOLO"))
        self.assertEqual(update.args[1][-1], 42)

    def test_mirror_rolls_back_if_completion_fails(self):
        connection = self.connection()
        connection.cursor.return_value.execute.side_effect = [1, 1, 1, 1, 1, pymysql.OperationalError(2013, "Test")]
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("pymysql.connect", return_value=connection):
            result = mirror(self.summary(), "Synthetic", 0, 1)
        self.assertEqual(result, dict(mysql_status="pending"))
        connection.commit.assert_not_called()
        connection.rollback.assert_called_once()
        connection.close.assert_called_once()

    def test_mirror_rejects_uuid_collision_with_different_report(self):
        connection = self.connection()
        cursor = connection.cursor.return_value
        other = dict(self.summary(), candidate="Another synthetic candidate")
        cursor.fetchone.side_effect = [("PRI", "auto_increment"), ("InnoDB",),
                                       ("server", "schema"), (42, json.dumps(other))]
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("pymysql.connect", return_value=connection):
            self.assertEqual(mirror(self.summary(), "Synthetic", 0, 1), {"mysql_status": "failed"})
        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()
        self.assertFalse(any("INSERT INTO exam_events" in call.args[0] for call in cursor.execute.call_args_list))

    def test_mirror_with_ca_uses_a_verified_tls_context(self):
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture",
                        PL_DB_SSL_CA="fixture-ca.pem"), \
                patch.object(pymysql, "VERSION", (1, 2, 4)), \
                patch("database.ssl.create_default_context") as context, \
                patch("pymysql.connect", return_value=self.connection()) as connect:
            result = mirror(self.summary(), "Synthetic", 0, 1)
        self.assertEqual(result["mysql_status"], "saved")
        context.assert_called_once_with(cafile="fixture-ca.pem")
        self.assertIs(connect.call_args.kwargs["ssl"], context.return_value)

    def test_mirror_reports_a_failed_connection_and_local_mode(self):
        summary = self.summary()
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("pymysql.connect", side_effect=pymysql.OperationalError(1045, "Test")):
            self.assertEqual(mirror(summary, "Synthetic", 0, 1), dict(mysql_status="failed"))
        with patch.dict("os.environ", PL_DB_USER="", PL_DB_PASSWORD=""), patch("pymysql.connect") as connect:
            self.assertEqual(mirror(summary, "Synthetic", 0, 1), dict(mysql_status="local"))
            connect.assert_not_called()

    def test_mysql_read_keeps_colliding_local_records_separate(self):
        db = MagicMock()
        db.__enter__.return_value = db
        db.identity.return_value = "server/schema"
        db.has_mirror_table.return_value = False
        db.cursor.fetchall.side_effect = [
            [(8, "Remote", datetime(2026, 1, 1, 12), 10), (42, "Mirrored", None, None)],
            [(8, "12:00:03", "Phone Detected", 2.5, 75), (42, "12:00:05", "Other", 1, None)],
        ]
        records = {"8": dict(candidate="Local", timeline=[]),
                   "abc": dict(mysql_server="server/schema", mysql_session_id=42, timeline=[])}
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("database.Database", return_value=db):
            self.assertEqual(data_service.mysql_sessions(records), "MySQL + local reports")
        self.assertEqual(records["8"]["candidate"], "Local")
        self.assertNotIn("42", records)
        self.assertEqual(records["mysql-8"]["timeline"][0]["confidence"], .75)
        db.__exit__.assert_called_once()

    def test_mysql_read_does_not_override_failed_receipt_on_uuid_match(self):
        db = MagicMock()
        db.__enter__.return_value = db
        db.identity.return_value = "server/schema"
        db.has_mirror_table.return_value = True
        db.cursor.fetchall.side_effect = [
            [(42, "abc", json.dumps(dict(session_id="abc", candidate="Remote")))],
            [(42, "Remote", datetime(2026, 1, 1, 12), 10)], []]
        records = {"abc": dict(candidate="Local", timeline=[], mysql_status="failed")}
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("database.Database", return_value=db):
            self.assertEqual(data_service.mysql_sessions(records), "MySQL + local reports")
        self.assertEqual(records["abc"]["mysql_status"], "failed")
        self.assertEqual(records["abc"]["candidate"], "Local")

    def test_csv_unique_fields_and_review_exports_preserve_raw_report(self):
        summary = self.summary()
        summary.update(minutes=5, pause_s=10, session_duration_s=310.05)
        summary["timeline"][0]["captured_at"] = "2026-01-01T18:30:01.100+00:00"
        decision = dict(session="abc", episode=str(summary["timeline"][0]["id"]),
                        reviewer="reviewer@example.test", recorded_at="2026-01-01T19:00:00+00:00")
        audit = [dict(decision, state="Technical issue", remarks="First decision"),
                 dict(decision, state="Reviewed", remarks="Revised decision")]
        with TemporaryDirectory() as temp, patch.dict("os.environ", PL_TIMEZONE="Asia/Kolkata"):
            root = Path(temp)
            report, _ = SessionAnalytics("abc", 0).write(summary, root / "reports")
            before = report.read_bytes()
            with self.assertRaises(FileExistsError):
                SessionAnalytics("abc", 0).write(summary, root / "reports")
            record = data_service.decorate(list(data_service.load(root)[0].values()), audit)[0]
            reader = csv.DictReader(StringIO(report_service.csv_bytes(record).decode("utf-8-sig")))
            row = next(reader)
            book = load_workbook(BytesIO(report_service.xlsx(record)))
            self.assertTrue(report_service.pdf(record).startswith(b"%PDF"))
            self.assertEqual(report.read_bytes(), before)
        self.assertEqual(len(reader.fieldnames), len(set(reader.fieldnames)))
        self.assertEqual(row["started_at"], summary["started_at"])
        self.assertEqual(row["completed_at"], "2026-01-02 00:00:03.000+05:30")
        self.assertEqual(row["session_started_at"], "2026-01-01 23:59:58.000+05:30")
        self.assertEqual(row["event_started_at"], "2026-01-02 00:00:00.000+05:30")
        self.assertEqual(row["confirmed_at"], "2026-01-02 00:00:01.000+05:30")
        self.assertEqual(row["ended_at"], "2026-01-02 00:00:02.000+05:30")
        self.assertEqual(row["captured_at"], "2026-01-02 00:00:01.100+05:30")
        self.assertEqual([float(row[k]) for k in ("planned_duration_s","active_duration_s","pause_s","session_duration_s")],
                         [300, 300.05, 10, 310.05])
        self.assertEqual(row["remarks"], "Revised decision")
        self.assertEqual(json.loads(row["audit_history"]), audit)
        self.assertEqual(book["Reviews"].max_row, 3)
        self.assertEqual(json.loads(json.dumps(record))["audit"], audit)

    def test_empty_timeline_csv_retains_session_details_and_metrics(self):
        record = data_service.decorate([dict(session_id="empty", timeline=[], candidate="Synthetic",
                                             session_duration_s=60, raw_event_count=0,
                                             average_webcam_fps=12.5)], [])[0]
        row, = csv.DictReader(StringIO(report_service.csv_bytes(record).decode("utf-8-sig")))
        self.assertEqual(row["session_id"], "empty")
        self.assertEqual(row["candidate"], "Synthetic")
        self.assertEqual(float(row["session_duration_s"]), 60)
        self.assertEqual(float(row["average_webcam_fps"]), 12.5)
        self.assertEqual(row["event"], "")
        self.assertEqual(json.loads(row["audit_history"]), [])

    def test_recent_sessions_sort_by_instant_and_keep_naive_clock(self):
        starts = [("older", "2026-01-02T00:30:00+05:30"),
                  ("newer", "2026-01-01T22:00:00+00:00"),
                  ("legacy", "2026-02-01 11:00:00"), ("missing", "15:00:00")]
        records = [dict(session_id=sid, started_at=stamp, timeline=[]) for sid, stamp in starts]
        actual = data_service.decorate(records, [])
        self.assertEqual([row["session_id"] for row in actual], ["newer", "older", "legacy", "missing"])
        self.assertEqual(actual[2]["started_at"], starts[2][1])
        self.assertIsNone(actual[2]["active_duration_s"])

    @staticmethod
    def summary():
        analytics = SessionAnalytics("abc", 0)
        analytics.wall_start = datetime(2026, 1, 1, 18, 29, 58, tzinfo=timezone.utc)
        analytics.started_at = analytics.wall_start.isoformat()
        return analytics.summary([dict(event_id="phone-1", event="Phone Detected",
                                       start_s=2, confirmed_s=3, duration=2, confidence=.75)], 5)

    @staticmethod
    def connection():
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.fetchall.return_value = [("exam_sessions", "InnoDB"), ("exam_events", "InnoDB")]
        cursor.fetchone.side_effect = [("PRI", "auto_increment"), ("InnoDB",), ("server", "schema"), (None, None)]
        cursor.lastrowid = 42
        cursor.execute.return_value = 1
        return connection
