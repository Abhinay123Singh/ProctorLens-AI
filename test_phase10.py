"""Regression coverage for calibration, consent and the shared report model."""
import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image

from services import data_service, evidence_service, portal, report_service
from services.report_time import local_clock
from session_analytics import SessionAnalytics


class Phase10Tests(unittest.TestCase):
    def test_finger_context_has_no_automatic_photo_even_with_evidence_enabled(self):
        session = SessionAnalytics("fixture", 10)
        monitor = SimpleNamespace(warning_issued=False)
        session.observe(monitor, 0, "Frequent Finger Changes", 12)
        session.observe(monitor, 0, "Frequent Finger Changes", 13)
        evidence = SimpleNamespace(files={}, failures={}, enabled=True)
        report = session.finish(14, SimpleNamespace(events=[]), evidence=evidence)
        observation, = report["observations"]
        self.assertEqual(observation["evidence_status"], "Context only · no automatic photo")
        self.assertFalse(observation.get("evidence"))

    def test_repeated_calibration_preserves_result_and_pauses_countdown(self):
        session = SessionAnalytics("demo",100,cooldown=5)
        self.assertTrue(session.request(113.2676))
        self.assertFalse(session.request(120.5733))
        self.assertEqual(portal.remaining(100+session.paused_at(122),1,122),47)
        session.resume(123.3153,"success")
        self.assertFalse(session.request(125))
        self.assertEqual(portal.remaining(100+session.paused_at(125),1,125),46)
        self.assertTrue(session.request(130))
        report = session.finish(132,SimpleNamespace(events=[]))
        self.assertEqual(report["calibration_status"],"success")
        self.assertEqual(report["calibration_attempts"][1]["end_s"],
                         report["calibration_attempts"][1]["start_s"])
        self.assertEqual(report["calibration_attempts"][-1]["status"],"interrupted")
        self.assertAlmostEqual(report["pause_s"],12.0477)

    def test_report_timing_counts_and_exports(self):
        session = SessionAnalytics("demo",100)
        session.wall_start = datetime(2026,1,1,18,29,58,tzinfo=timezone.utc)
        session.started_at = session.wall_start.isoformat()
        session.records.extend([
            dict(event="Frequent Finger Changes",start_s=4,duration=2),
            dict(event="Frequent Finger Changes",start_s=6.2,duration=1),
            dict(event="No Face",start_s=1,duration=1,confirmed_s=2)])
        evidence = SimpleNamespace(files={},failures={"context-3":"Cooldown"},enabled=True)
        report = session.finish(112,SimpleNamespace(events=[]),evidence=evidence)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            session.write(report,root/"reports")
            records,errors = data_service.load(root)
            self.assertFalse(errors)
            row = data_service.decorate(list(records.values()),[])[0]
        with patch.dict("os.environ",PL_TIMEZONE="Asia/Kolkata"):
            self.assertIn("2026-01-02 00:00:00",local_clock(row["timeline"][0]["confirmed_at"]))
        self.assertEqual(row["raw_event_count"],3)
        self.assertIsInstance(row["raw_event_count"],int)
        self.assertEqual([e["family"] for e in row["timeline"]],["quality","context"])
        row["candidate"] = "=formula"
        csv_rows = list(csv.DictReader(StringIO(report_service.csv_bytes(row).decode("utf-8-sig"))))
        book = load_workbook(BytesIO(report_service.xlsx(row)))
        self.assertEqual(csv_rows[0]["evidence_status"],"Cooldown")
        self.assertEqual(csv_rows[0]["candidate"],"'=formula")
        self.assertEqual(book["Observations"]["D2"].value,1)
        self.assertEqual(book["Observations"]["M2"].value,"Cooldown")
        self.assertEqual(book["Analytics"]["A2"].value,"Frequent Finger Changes")
        self.assertEqual(json.loads(json.dumps(row,allow_nan=False))["timeline"][1]["frequency"],2)
        self.assertTrue(report_service.pdf(row).startswith(b"%PDF"))

    def test_legacy_consent_and_preview_keep_original(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            report_folder = root/"reports"
            report_folder.mkdir()
            reference = "evidence/session_8/sample.jpg"
            image_path = root/reference
            image_path.parent.mkdir(parents=True)
            Image.new("RGB",(16,16),(180,180,180)).save(image_path)
            original = image_path.read_bytes()
            event = dict(id="1",event="Phone Detected",time="15:01:00",evidence=[reference])
            report_path = report_folder/"review_summary_8.json"
            report_path.write_text(json.dumps(dict(timeline=[event],calibration_attempts=[
                dict(status="success",start_s=1,end_s=11),dict(status="blocked",start_s=8)])))
            row = data_service.load(root)[0]["8"]
            self.assertNotIn("started_at",row["timeline"][0])
            self.assertEqual(row["calibration_status"],"success")
            self.assertIsNotNone(evidence_service.image(root,row,reference,True))
            self.assertEqual(evidence_service.image(root,row,reference),original)
            self.assertEqual(image_path.read_bytes(),original)
            row["automatic_evidence_consent"] = False
            self.assertIsNone(evidence_service.image(root,row,reference))
            report_path.write_text(json.dumps(row))
            row = data_service.load(root)[0]["8"]
            self.assertEqual(row["timeline"][0]["evidence_status"],"Consent not granted")
            self.assertEqual(row["evidence_count"],0)
