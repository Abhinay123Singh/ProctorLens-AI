from datetime import date,timedelta
from io import BytesIO
from pathlib import Path
import json
import secrets
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4
from openpyxl import load_workbook
from services import portal as p, registry, report_service, data_service, demo_service

class PortalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pw = secrets.token_urlsafe()
        self.email = "admin@example.test"
        p.setup(self.root,"College",self.email,self.pw)
        self.admin = p.login(self.root,self.email,self.pw)

    def test_login(self):
        with registry.connection(self.root) as db:
            self.assertTrue(db.execute("SELECT digest FROM accounts").fetchone()[0].startswith("$argon2id$"))
            self.assertNotEqual(db.execute("SELECT digest FROM tickets").fetchone()[0],self.admin)
        with self.assertRaises(ValueError):
            p.setup(self.root,"Other",self.email,self.pw)
        p.migrate(self.root)
        self.assertEqual(p.workspace(self.root,self.admin)[0]["role"],p.ADMIN)
        with patch("services.portal.time.time",return_value=10**10),self.assertRaises(PermissionError):
            p.workspace(self.root,self.admin)
        p.logout(self.root,self.admin)
        with self.assertRaises(PermissionError):
            p.workspace(self.root,self.admin)

    def test_limit(self):
        for _ in range(5):
            with self.assertRaisesRegex(ValueError, p.SIGN_IN_FAILURE):
                p.login(self.root,self.email,"wrong")
        with self.assertRaisesRegex(ValueError, p.SIGN_IN_FAILURE):
            p.login(self.root,self.email,self.pw)

    def test_unknown_login_attempts_share_one_bounded_bucket(self):
        for number in range(5):
            with self.assertRaisesRegex(ValueError, "Sign-in failed"):
                p.login(self.root, f"unknown{number}@example.test", self.pw)
        with self.assertRaisesRegex(ValueError, p.SIGN_IN_FAILURE):
            p.login(self.root, "another@example.test", self.pw)
        with registry.connection(self.root) as db:
            rows = db.execute("SELECT email, failures FROM attempts").fetchall()
        self.assertEqual([tuple(row) for row in rows], [("", 5)])
        self.assertTrue(p.login(self.root, self.email, self.pw))

    def test_foreign_keys_reject_orphaned_assignments(self):
        with registry.connection(self.root) as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO assignments(exam_id,cid) VALUES (?,?)", (123, "missing"))

    def test_login_treats_quotes_as_text_and_preserves_existing_account(self):
        with self.assertRaisesRegex(ValueError, "Sign-in failed"):
            p.login(self.root, "o'connor@example.test", self.pw)
        self.assertTrue(p.login(self.root, self.email, self.pw))

    def test_registration(self):
        for name,email,password in [("","a@test.org",self.pw),("A","bad",self.pw),("A","a@test.org","x")]:
            with self.assertRaises(ValueError):
                p.register(self.root,name,email,password)
        cid = p.register(self.root,"A","a@test.org",self.pw,"ADMIN")
        self.assertNotEqual(cid,"ADMIN")
        with self.assertRaises(ValueError):
            p.register(self.root,"B","b@test.org",self.pw,cid.lower(),self.admin)
        t = p.login(self.root,"a@test.org",self.pw)
        with self.assertRaises(PermissionError):
            p.manage(self.root,t,"create","evil@test.org",p.ADMIN,self.pw)
        p.edit(self.root,self.admin,cid,"Updated",True)
        with self.assertRaises(PermissionError):
            p.workspace(self.root,t)

    def test_assignments(self):
        staff = "staff@test.org"
        other = "other@test.org"
        for email in (staff,other):
            p.manage(self.root,self.admin,"create",email,p.STAFF,self.pw)
        t,o = [p.login(self.root,email,self.pw) for email in (staff,other)]
        cid = p.register(self.root,"Learner","a@test.org",self.pw)
        p.register(self.root,"Another","b@test.org",self.pw)
        student = p.login(self.root,"a@test.org",self.pw)
        self.assertEqual(len(p.workspace(self.root,student)[1]),1)
        with self.assertRaises(PermissionError):
            p.reports(self.root,student)
        folder = self.root/"reports"
        folder.mkdir()
        (folder/"review_summary_9.json").write_text(json.dumps(dict(candidate_id=cid)))
        for index, sid in enumerate((8,str(uuid4()))):
            p.schedule(self.root,self.admin,"Term","Math",date.today(),10,staff,"Read",[cid],retake=index == 1)
            a = next(r for r in p.workspace(self.root,student)[2] if not r["session"])
            with self.assertRaises(PermissionError):
                p.prepare(self.root,t,a["id"])
            snapshot = p.prepare(self.root,student,a["id"],sid)
            self.assertEqual(snapshot["candidate_id"],cid)
            with self.assertRaises(PermissionError):
                p.prepare(self.root,student,a["id"])
            summary = dict(session_id=sid,session_duration_s=12,raw_event_count=1,
                           calibration_status="Ready",evidence_references=[],timeline=[dict(id="1")])
            (folder/f"review_summary_{sid}.json").write_text(json.dumps(summary))
            p.finish(self.root,summary)
            p.review(self.root,t,sid,1,"Reviewed","Checked")
            for actor in (student,o):
                with self.assertRaises(PermissionError):
                    p.evidence(self.root,actor,summary,"image.jpg")
                with self.assertRaises(PermissionError):
                    p.review(self.root,actor,sid,1,"Reviewed","No")
        self.assertEqual(len(p.reports(self.root,t)[0]),2)
        self.assertEqual(p.reports(self.root,o)[0],[])
        self.assertEqual(len(p.workspace(self.root,student)[2]),2)
        self.assertEqual(p.workspace(self.root,o)[1],[])
        p.schedule(self.root,t,"Next","Math",date.today()+timedelta(days=1),10,staff,"Read",[cid])
        with self.assertRaises(PermissionError):
            p.prepare(self.root,student,p.workspace(self.root,student)[2][0]["id"])

    def test_duplicate_requests_cancellation_and_reschedule_are_assignment_scoped(self):
        from concurrent.futures import ThreadPoolExecutor

        examiner = "staff@test.org"
        p.manage(self.root, self.admin, "create", examiner, p.STAFF, self.pw)
        first = p.register(self.root, "First", "first@test.org", self.pw)
        second = p.register(self.root, "Second", "second@test.org", self.pw)
        today = date.today()
        request = uuid4().hex
        args = self.root, self.admin, "Term", "Math", today, 10, examiner, "Read", [first, second]
        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda _: p.schedule(*args, request_id=request), range(2)))
        self.assertEqual(ids[0], ids[1])
        with self.assertRaisesRegex(ValueError, "identical assignment"):
            p.schedule(*args)
        candidates = {row["cid"]: row for row in p.workspace(self.root, self.admin)[2]}
        p.cancel_assignment(self.root, self.admin, candidates[first]["id"])
        candidate_token = p.login(self.root, "first@test.org", self.pw)
        with self.assertRaises(PermissionError):
            p.prepare(self.root, candidate_token, candidates[first]["id"], "fixture")
        p.reschedule_assignment(self.root, self.admin, candidates[second]["id"], today + timedelta(days=1), 11)
        rows = {row["cid"]: row for row in p.workspace(self.root, self.admin)[2]}
        self.assertTrue(rows[first]["cancelled"])
        self.assertEqual(rows[first]["day"], today.isoformat())
        self.assertEqual(rows[second]["id"], candidates[second]["id"])
        self.assertEqual(rows[second]["day"], (today + timedelta(days=1)).isoformat())
        self.assertEqual(rows[second]["minutes"], 11)

    def test_time(self):
        self.assertEqual([p.remaining(5,1,t) for t in (5,64.9,65,70)],[60,1,0,0])

    def test_candidate_email_update_preserves_records(self):
        staff = "staff@test.org"
        p.manage(self.root,self.admin,"create",staff,p.STAFF,self.pw)
        cid = p.register(self.root,"Learner","old@test.org",self.pw)
        token = p.login(self.root,"old@test.org",self.pw)
        p.schedule(self.root,self.admin,"Term","Math",date.today(),10,staff,"Read",[cid])
        assignment = p.workspace(self.root,token)[2][0]["id"]
        p.prepare(self.root,token,assignment,"123",True)
        reference = "evidence/session_123/check.jpg"
        p.finish(self.root,dict(session_id="123",session_duration_s=10,raw_event_count=1,
                                calibration_status="Ready",evidence_references=[reference]))
        paths = [self.root/"reports"/"review_summary_123.json",self.root/reference]
        for path in paths:
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b"existing")
        with registry.connection(self.root) as db:
            previous_hash = db.execute("SELECT digest FROM accounts WHERE cid=?",(cid,)).fetchone()[0]
        previous_assignments = p.workspace(self.root,token)[2]
        p.edit(self.root,self.admin,cid,"Learner",email=" New@Test.org ")
        with self.assertRaises(PermissionError):
            p.workspace(self.root,token)
        with self.assertRaises(ValueError):
            p.login(self.root,"old@test.org",self.pw)
        user,profiles,assignments,_ = p.workspace(self.root,p.login(self.root,"new@test.org",self.pw))
        self.assertEqual((user["cid"],profiles[0]["email"]),(cid,"new@test.org"))
        self.assertEqual(assignments,previous_assignments)
        self.assertEqual([path.read_bytes() for path in paths],[b"existing"]*2)
        with registry.connection(self.root) as db:
            self.assertEqual(db.execute("SELECT digest FROM accounts WHERE cid=?",(cid,)).fetchone()[0],
                             previous_hash)
            self.assertEqual(db.execute("SELECT reference FROM captures WHERE session=?",("123",)).fetchone()[0],
                             reference)

    def test_candidate_email_validation_and_admin_only(self):
        staff = "staff@test.org"
        p.manage(self.root,self.admin,"create",staff,p.STAFF,self.pw)
        examiner = p.login(self.root,staff,self.pw)
        cid = p.register(self.root,"Learner","old@test.org",self.pw,token=examiner)
        candidate = p.login(self.root,"old@test.org",self.pw)
        legacy = dict(zip(registry.FIELDS,["L","Legacy","Legacy@Test.org","School","Exam","Art",30]))
        registry.save(self.root,legacy)
        for actor in (examiner,candidate):
            with self.assertRaises(PermissionError):
                p.edit(self.root,actor,cid,"Learner",email="new@test.org")
        for email in ("invalid"," LEGACY@test.org "," STAFF@test.org "):
            with self.assertRaises(ValueError):
                p.edit(self.root,self.admin,cid,"Unsaved",email=email)
        p.edit(self.root,examiner,cid,"Updated")
        p.edit(self.root,self.admin,"L","Legacy",email="new-legacy@test.org")
        profiles,_,_ = registry.read(self.root)
        profiles = {profile["candidate_id"]:profile for profile in profiles}
        self.assertEqual(profiles["L"],dict(legacy,email="new-legacy@test.org"))
        self.assertEqual((profiles[cid]["email"],profiles[cid]["candidate"]),("old@test.org","Updated"))
        with registry.connection(self.root) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM accounts WHERE cid=?",("L",)).fetchone())

    def test_candidate_email_rolls_back_on_database_error(self):
        import sqlite3
        cid = p.register(self.root,"Learner","old@test.org",self.pw)
        token = p.login(self.root,"old@test.org",self.pw)
        with registry.connection(self.root) as db:
            db.execute("""CREATE TRIGGER refuse_profile_edit BEFORE UPDATE ON candidates
                          BEGIN SELECT RAISE(ABORT,'profile write failed'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            p.edit(self.root,self.admin,cid,"Learner",email="new@test.org")
        user,profiles,_,_ = p.workspace(self.root,token)
        self.assertEqual((user["email"],profiles[0]["email"]),("old@test.org","old@test.org"))

    def test_legacy(self):
        old = dict(zip(registry.FIELDS,["P","Name","old@test.org","School","Exam","Art",30]))
        registry.save(self.root,old)
        registry.link(self.root,"42",old)
        p.migrate(self.root)
        p.activate(self.root,self.admin,"P",self.pw)
        token = p.login(self.root,old["email"],self.pw)
        self.assertEqual(p.workspace(self.root,token)[2],[])
        self.assertEqual(registry.read(self.root)[1]["42"],old)

    def test_excel(self):
        row = data_service.decorate(demo_service.sessions(),[])[0]
        row["candidate"]="=1+2"
        book = load_workbook(BytesIO(report_service.xlsx(row)))
        self.assertEqual(book.active["B3"].data_type,"s")
        events = book["Observations"]
        self.assertEqual(events.freeze_panes,"A2")
        self.assertEqual(events["E2"].number_format,"0.0%")
        self.assertTrue(events.auto_filter.ref)


    def test_workspace_monitor(self):
        self.check_workspace_monitor(consent=True)

    def test_workspace_monitor_no_photos(self):
        self.check_workspace_monitor(consent=False)

    def test_workspace_monitor_ends_after_confirmed_q(self):
        self.check_workspace_monitor(consent=False, end_with_q=True)

    def test_workspace_calibration_can_finalize_and_synchronize(self):
        self.check_workspace_monitor(consent=False, end_with_q=True, calibrate=True)

    def test_local_active_run_rechecks_candidate_authorization(self):
        p.manage(self.root, self.admin, "create", "staff@test.org", p.STAFF, self.pw)
        cid = p.register(self.root, "Synthetic", "candidate@test.org", self.pw)
        p.schedule(self.root, self.admin, "Practice", "Math", date.today(), 1, "staff@test.org", "Read", [cid])
        token = p.login(self.root, "candidate@test.org", self.pw)
        assignment = p.workspace(self.root, token)[2][0]["id"]
        p.prepare(self.root, token, assignment, "active-fixture", False)
        p.check_local_run(self.root, token, "active-fixture")
        p.logout(self.root, token)
        with self.assertRaises(PermissionError):
            p.check_local_run(self.root, token, "active-fixture")

    def check_workspace_monitor(self, consent, end_with_q=False, calibrate=False):
        import runpy
        import os
        import time
        from io import StringIO
        from test_phase7 import EvidenceTests
        fixture = EvidenceTests("test_simulated_combined_session")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        root = fixture.root
        p.setup(root,"Example",self.email,self.pw)
        admin = p.login(root,self.email,self.pw)
        p.manage(root,admin,"create","staff@test.org",p.STAFF,self.pw)
        cid = p.register(root,"A","a@test.org",self.pw)
        p.schedule(root,admin,"Term","Math",date.today(),1,"staff@test.org","Read",[cid])
        token = p.login(root,"a@test.org",self.pw)
        request = dict(token=token,aid=p.workspace(root,token)[2][0]["id"],consent=consent)
        original = runpy.run_path

        def press_q_twice():
            if calibrate:
                yield ord("c")
            yield ord("q")
            time.sleep(0.85)
            yield ord("q")

        def launch(script, *, run_name):
            import cv2
            camera = cv2.VideoCapture.return_value
            camera.read.side_effect = [(True,fixture.img)]*(4 if calibrate else 3)
            with patch("sys.argv",[script,"--workspace"]),patch("sys.stdin",StringIO(json.dumps(request))), \
                 patch.dict(os.environ,PL_DB_USER="mock",PL_DB_PASSWORD=secrets.token_urlsafe()), \
                 patch("services.portal.remaining", return_value=60,
                       side_effect=None if end_with_q else [60,60,59,59,0]):
                original(script,run_name=run_name)
                cv2.VideoCapture.assert_called_once()
                camera.release.assert_called_once()
        with patch("runpy.run_path",side_effect=launch):
            summary, db = fixture.simulate_combined_session(keys=press_q_twice() if end_with_q else ())
        row = p.workspace(root,token)[2][0]
        self.assertTrue(row["completed"])
        self.assertEqual(row["session"],summary["session_id"])
        self.assertNotEqual(row["session"], "17")
        self.assertEqual(summary["mysql_status"], "pending")
        self.assertEqual(summary["end_reason"], "Ended by user" if end_with_q else "Time limit reached")
        if calibrate:
            self.assertTrue(summary["calibration_attempts"])
        if not end_with_q:
            self.assertGreater(summary["raw_event_count"], 0)
        self.assertFalse(list((root/"reports").glob("unified_timeline*")))
        db.finish_session.assert_called_once()
        staff = p.login(root,"staff@test.org",self.pw)
        record = p.reports(root,staff)[0][0]
        self.assertEqual(record["mysql_session_id"], 17)
        self.assertEqual(record["mysql_status"], "saved")
        self.assertEqual(record["candidate_id"],cid)
        if consent:
            self.assertTrue(p.evidence(root,staff,record,record["evidence_references"][0]))
        else:
            self.assertFalse((root/"evidence").exists())
            self.assertFalse(record["evidence_references"])
            self.assertFalse(any(event["evidence"] for event in record["timeline"]))
            self.assertIsNone(p.evidence(root,staff,record,"sample.jpg"))
            self.assertNotIn(b".jpg", report_service.csv_bytes(record))

    def test_role_screens(self):
        from test_dashboard import APP, AppTest, click, dashboard_mode
        staff = "staff@test.org"
        student = "a@test.org"
        p.manage(self.root,self.admin,"create",staff,p.STAFF,self.pw)
        cid = p.register(self.root,"Student",student,self.pw)
        p.schedule(self.root,self.admin,"Term","Math",date.today(),10,staff,"Read",[cid])
        with dashboard_mode(local=True), patch("services.access.local_allowed",return_value=True), \
             patch("dashboard_ui.accounts.ROOT",self.root),patch("dashboard_ui.theme.ROOT",self.root), \
             patch("dashboard_ui.theme.asset",return_value=""),patch("dashboard_ui.landing.asset",return_value=""), \
             patch("services.data_service.mysql_sessions",return_value="Local"):
            for email in (staff,student,self.email):
                app = AppTest.from_file(APP,default_timeout=30).run()
                click(app,"Local workspace")
                app.text_input[0].set_value(email)
                app.text_input[1].set_value(self.pw)
                click(app,"Sign in")
                if email==student:
                    self.assertIn("Start examination",[b.label for b in app.button])
                    self.assertNotIn("Reports",[b.label for b in app.button])
                else:
                    for label in ("Examination","Candidates"):
                        click(app,label)
                    fields = [field for field in app.text_input if field.label=="Edit email"]
                    if email==self.email:
                        self.assertEqual(len(fields),1)
                        fields[0].set_value("renamed@test.org")
                        click(app,"Save candidate")
                        self.assertEqual(app.success[0].value,"Candidate profile updated.")
                        self.assertEqual(p.workspace(self.root,self.admin)[1][0]["email"],"renamed@test.org")
                    else:
                        self.assertEqual(fields,[])
                    for label in ("Add Candidate","Settings"):
                        click(app,label)
                    if email == self.email:
                        self.assertTrue(any("MySQL is disabled" in item.value for item in app.info))
                        self.assertTrue(next(button for button in app.button if button.label == "Retry saved reports").disabled)
                click(app,"Log out")
                self.assertIn("Sign In",[b.label for b in app.button])

