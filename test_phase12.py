"""Release regressions using temporary workspaces and simulated hardware."""
import csv
from datetime import date
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import secrets
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PIL import Image

from database import enqueue, queued_status, retry
from review_engine import covered
from services import data_service, portal, registry, report_service
from session_analytics import SessionAnalytics


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_nested_and_disjoint_intervals(self):
        self.assertEqual(covered([(0,10),(1,3),(8,12),(20,22)]),14)
        records = [dict(event="Head Deviation",start_s=start,duration=length)
                   for start,length in [(0,10),(1,2),(10.25,1)]]
        report = SessionAnalytics("synthetic",0).summary(records,20)
        self.assertEqual((report["raw_event_count"],report["unique_episodes"],report["duplicates_merged"]),(3,1,2))
        self.assertEqual(report["timeline"][0]["duration"],11)

    def test_interrupted_retry_preserves_calibration_and_active_clock(self):
        session = SessionAnalytics("synthetic",0,cooldown=30)
        self.assertTrue(session.request(5))
        self.assertFalse(session.request(8))
        session.resume(15,"success")
        self.assertFalse(session.request(44))
        self.assertTrue(session.request(46))
        self.assertEqual(portal.remaining(session.paused_at(50),1,50),24)
        report = session.finish(50,SimpleNamespace(events=[]))
        self.assertEqual(report["calibration_status"],"success")
        self.assertEqual(report["calibration_attempts"][-1]["status"],"interrupted")
        self.assertEqual(data_service.durations(report)["active_duration_s"],36)

    def test_mirror_attempt_is_not_resubmitted_after_reopening_workspace(self):
        snapshot = {"session_id":"fixture"}
        receipt = dict(mysql_status="saved",mysql_session_id=42,mysql_server="fixture/schema")
        with patch("database.configured",return_value=True),patch("database.mirror",return_value=receipt) as remote:
            with registry.connection(self.root) as db:
                enqueue(db,snapshot,"Synthetic",1,1)
                db.execute("CREATE TABLE mysql_attempts(session TEXT PRIMARY KEY,result TEXT)")
                db.execute("INSERT INTO mysql_attempts(session) VALUES(?)",("interrupted",))
                enqueue(db,{"session_id":"interrupted"},"Synthetic",1,1)
            self.assertEqual(retry(self.root), {"fixture": "saved"})
            self.assertEqual(retry(self.root), {})
            self.assertEqual(queued_status(self.root), {"fixture": receipt, "interrupted": {"mysql_status": "failed"}})
            remote.assert_called_once()

    def test_mysql_pending_survives_process_restart_and_target_change(self):
        snapshot = {"session_id": "pending-fixture"}
        receipt = dict(mysql_status="saved", mysql_session_id=42, mysql_server="fixture/schema")
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture", PL_DB_NAME="one_test"), \
                patch("database.mirror", side_effect=[{"mysql_status": "pending"}, receipt]) as remote:
            with registry.connection(self.root) as db:
                enqueue(db, snapshot, "Synthetic", 0, 0)
            self.assertEqual(retry(self.root), {"pending-fixture": "pending"})
            self.assertEqual(queued_status(self.root)["pending-fixture"]["mysql_status"], "pending")
            with patch.dict("os.environ", PL_DB_NAME="other_test"):
                self.assertEqual(retry(self.root), {})
            self.assertEqual(retry(self.root), {"pending-fixture": "saved"})
            self.assertEqual(queued_status(self.root)["pending-fixture"], receipt)
            self.assertEqual(remote.call_count, 2)

    def test_backfill_dry_run_excludes_uncertain_legacy_reports(self):
        from uuid import uuid4
        from verify_mysql import backfill

        folder = self.root / "reports"
        folder.mkdir()
        for status in ("local", "failed", "saved"):
            sid = uuid4().hex
            record = dict(session_id=sid, started_at="2026-12-28T10:00:00+00:00",
                          candidate="Synthetic", mysql_status=status, observations=[])
            (folder / f"review_summary_{sid}.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(backfill(self.root), {"eligible": 1, "unconfirmed_or_legacy": 2})
        self.assertFalse((self.root / ".proctorlens").exists())

    def test_invalid_outbox_payload_does_not_block_other_sessions(self):
        receipt = dict(mysql_status="saved", mysql_session_id=42, mysql_server="fixture/schema")
        with patch.dict("os.environ", PL_DB_USER="fixture", PL_DB_PASSWORD="fixture"), \
                patch("database.mirror", return_value=receipt) as remote:
            with registry.connection(self.root) as db:
                enqueue(db, {"session_id": "bad"}, "Synthetic", 0, 0)
                enqueue(db, {"session_id": "good"}, "Synthetic", 0, 0)
                db.execute("UPDATE mysql_outbox SET payload=? WHERE session=?", ("{", "bad"))
            self.assertEqual(retry(self.root), {"bad": "failed", "good": "saved"})
            remote.assert_called_once_with({"session_id": "good"}, "Synthetic", 0, 0)

    def test_review_validation_and_persistence_after_new_sign_in(self):
        password = secrets.token_urlsafe()
        portal.setup(self.root,"Synthetic","admin@example.test",password)
        token = portal.login(self.root,"admin@example.test",password)
        portal.manage(self.root,token,"create","reviewer@example.test",portal.STAFF,password)
        cid = portal.register(self.root,"Synthetic","candidate@example.test",password)
        portal.schedule(self.root,token,"Practice","Math",date.today(),3,"reviewer@example.test","Begin",[cid])
        student = portal.login(self.root,"candidate@example.test",password)
        assignment = portal.workspace(self.root,student)[2][0]["id"]
        portal.prepare(self.root,student,assignment,"fixture",True)
        analytics = SessionAnalytics("fixture",0)
        summary = analytics.summary([dict(event="No Face",start_s=1,duration=5)],6)
        analytics.write(summary,self.root/"reports")
        portal.finish(self.root,summary)
        staff = portal.login(self.root,"reviewer@example.test",password)
        for actor,sid,episode,exception in [(student,"fixture",1,PermissionError),
                                            (staff,"another",1,PermissionError),
                                            (staff,"fixture","bogus",ValueError)]:
            with self.assertRaises(exception):
                portal.review(self.root,actor,sid,episode,"Reviewed","Synthetic")
        portal.review(self.root,staff,"fixture",1,"Reviewed","First")
        portal.review(self.root,staff,"fixture",1,"Pending review","Reopened")
        portal.logout(self.root,staff)
        reopened = portal.login(self.root,"reviewer@example.test",password)
        record = portal.reports(self.root,reopened)[0][0]
        self.assertEqual([entry["remarks"] for entry in record["audit"]],["First","Reopened"])
        self.assertEqual(data_service.review_counts(record)["pending_count"],1)
        self.assertIsNone(portal.evidence(self.root,token,record,"evidence/session_fixture/missing.jpg"))

    def test_all_formats_keep_counts_and_hide_internal_mapping(self):
        analytics = SessionAnalytics("fixture",0)
        raw = [dict(event="Phone Detected",start_s=2,duration=None,confidence=None)]
        raw.extend(dict(event="Head Deviation",start_s=i*3+4,duration=1,confidence=.8) for i in range(50))
        record = analytics.summary(raw,160)
        record.update(candidate="Synthetic",exam="Practice",minutes=3,mysql_server="host/schema",
                      mysql_session_id=42,local_path=r"C:\private\report.json",evidence_count=1)
        ref = "evidence/session_fixture/image.jpg"
        record["timeline"][0].update(evidence=[ref],evidence_status="Available")
        episode = str(record["timeline"][0]["id"])
        audit = [dict(session="fixture",episode=episode,state="Reviewed",reviewer="staff@example.test",
                      remarks="=fixture\x01\nAdditional context",recorded_at="2026-01-01T18:30:00+00:00")]
        data_service.decorate([record],audit)
        payload = report_service.json_bytes(record)
        parsed = json.loads(payload)
        for internal in (b"mysql_server",b"mysql_session_id",b"host/schema",b"local_path"):
            self.assertNotIn(internal,payload)
        rows = list(csv.DictReader(StringIO(report_service.csv_bytes(record).decode("utf-8-sig"))))
        self.assertEqual(len(rows),51)
        self.assertEqual((rows[0]["raw_event_count"],rows[0]["unique_episodes"],rows[0]["reviewed_count"]),("51","51","1"))
        self.assertEqual(rows[0]["duration"],"")
        self.assertEqual(rows[0]["confidence"],"")
        excel = load_workbook(BytesIO(report_service.xlsx(record)))
        self.assertEqual(dict(excel["Session"].values)["Unique Episodes"],parsed["unique_episodes"])
        self.assertEqual(excel["Reviews"]["D2"].data_type,"s")
        self.assertIn("+05:30",excel["Reviews"]["E2"].value)
        self.assertEqual(parsed["audit"][0]["remarks"],audit[0]["remarks"])
        self.assertEqual(parsed["evidence_references"],[ref])
        sample = Image.new("RGB",(20,10))
        pdf = report_service.pdf(record,[("Synthetic preview",sample)])
        self.assertGreater(len(re.findall(rb"/Type /Page\b",pdf)),1)
        self.assertIn(b"/Subtype /Image",pdf)
        record["automatic_evidence_consent"] = False
        self.assertNotIn(b"/Subtype /Image",report_service.pdf(record,[("Synthetic preview",sample)]))
        self.assertEqual(json.loads(report_service.json_bytes(record))["evidence_references"],[])
        with self.assertRaises(ValueError):
            report_service.export_name({"session_id":"../fixture"})

    def test_window_close_releases_monitor_resources(self):
        from test_phase7 import EvidenceTests
        fixture = EvidenceTests("test_simulated_combined_session")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        report,_ = fixture.simulate_combined_session(visibility=[1,0])
        self.assertEqual(report["end_reason"],"Camera window closed")

    def test_selected_session_follows_navigation_reruns(self):
        from test_dashboard import APP, AppTest, click, dashboard_mode
        with dashboard_mode():
            app = AppTest.from_file(APP,default_timeout=30).run()
            click(app,"Explore Demo")
            click(app,"Review center")
            app.selectbox(key="pick_Review center").set_value("DEMO-040").run()
            click(app,"Reports")
            self.assertEqual(app.selectbox(key="pick_Reports").value,"DEMO-040")
            app.selectbox(key="pick_Reports").set_value("DEMO-039").run()
            click(app,"Review center")
            self.assertEqual(app.selectbox(key="pick_Review center").value,"DEMO-039")
            self.assertFalse(app.exception)
