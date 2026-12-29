"""Offline tests. All live adapters are replaced or use temporary files."""
import json
import os
from datetime import date
from pathlib import Path
from secrets import token_urlsafe
from shutil import copytree
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

import dashboard
from services import access, data_service, demo_service, evidence_service, portal, registry, report_service

APP = str(Path(__file__).with_name("dashboard.py"))

def test_blank_flash_does_not_render_success():
    from dashboard_ui import accounts

    with patch.object(accounts.st, "session_state", {"flash": None}), patch.object(accounts.st, "success") as display:
        accounts.show_flash()
        display.assert_not_called()


def test_local_signup_signin_and_logout(tmp_path):
    password = token_urlsafe(24)
    admin_email = "admin@example.test"
    candidate_email = "candidate@example.test"
    portal.setup(tmp_path, "Test institution", admin_email, password)
    with dashboard_mode(local=True), patch("services.access.local_allowed", return_value=True), \
            patch("dashboard_ui.accounts.ROOT", tmp_path), patch("dashboard_ui.theme.ROOT", tmp_path), \
            patch("dashboard_ui.theme.asset", return_value=""), \
            patch("dashboard_ui.landing.asset", return_value=""):
        app = AppTest.from_file(APP, default_timeout=30).run()
        click(app, "Sign up")

        def register(confirmation):
            entries = {"Full name": "Sample Candidate", "Candidate email": candidate_email,
                       "Candidate password": password, "Confirm password": confirmation}
            for field in app.text_input:
                field.set_value(entries[field.label])
            next(button for button in app.button if button.label == "Sign up").click().run()

        register(token_urlsafe(24))
        assert app.error[0].value == "Passwords must match."
        register(password)
        assert "registered" in app.success[0].value
        click(app, "Create a candidate account")
        register(password)
        assert app.error[0].value == "Email already registered."
        next(button for button in app.button if button.label == "Back to home").click().run()
        click(app, "Sign In")
        app.text_input[0].set_value(candidate_email)
        app.text_input[1].set_value(token_urlsafe(24))
        next(button for button in app.button if button.label == "Sign in").click().run()
        assert app.error[0].value == portal.SIGN_IN_FAILURE
        app.text_input[0].set_value(candidate_email)
        app.text_input[1].set_value(password)
        next(button for button in app.button if button.label == "Sign in").click().run()
        assert not app.error and not app.exception
        token = app.session_state["token"]
        click(app, "System check")
        click(app, "Examination history")
        assert not any(button.label == "Reports" for button in app.button)
        click(app, "Log out")
        with pytest.raises(PermissionError):
            portal.workspace(tmp_path, token)


def test_report_date_search_and_status_use_local_dates(monkeypatch):
    from dashboard_ui.sessions import filter_records

    monkeypatch.setenv("PL_TIMEZONE", "Asia/Kolkata")
    report = {"session_id": "sample", "candidate_id": "C-101", "exam": "Geometry",
              "started_at": "2026-12-01T20:00:00+00:00", "status": "Reviewed"}
    assert filter_records([report], query="c-101", status="Reviewed",
                          start=date(2026, 12, 2), end=date(2026, 12, 2)) == [report]
    assert not filter_records([report], query="geometry", end=date(2026, 12, 1))
    assert not filter_records([report], status="Pending review")


def dashboard_mode(*, local=False):
    """Keep dashboard AppTest runs off the standalone browser-camera entry path."""
    return patch.dict(os.environ, PL_LOCAL="1" if local else "0", PL_BROWSER="0")


def dashboard_diagnostics(app):
    state = {}
    for key in ("page", "demo"):
        try:
            state[key] = app.session_state[key]
        except (KeyError, AttributeError):
            state[key] = "<unset>"
    return (
        f"Available buttons: {[button.label for button in app.button]!r}; "
        f"page: {state['page']!r}; demo: {state['demo']!r}; "
        f"PL_LOCAL enabled: {os.getenv('PL_LOCAL') == '1'}; "
        f"PL_BROWSER enabled: {os.getenv('PL_BROWSER') == '1'}; "
        f"app exceptions: {[error.message for error in app.exception]!r}; "
        f"app errors: {[error.value for error in app.error]!r}"
    )


def click(app, label):
    if app.exception or app.error:
        raise AssertionError(f"App failed before clicking {label!r}. {dashboard_diagnostics(app)}")
    button = next((button for button in app.button if button.label == label), None)
    if button is None:
        raise AssertionError(f"Button {label!r} is missing. {dashboard_diagnostics(app)}")
    button.click().run()
    if app.exception or app.error:
        raise AssertionError(f"App failed after clicking {label!r}. {dashboard_diagnostics(app)}")


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.reports = self.root/"reports"
        self.reports.mkdir()

    def test_missing_and_empty(self):
        self.assertEqual(data_service.load(self.root),({},[]))
        self.assertEqual(data_service.decorate([],[]),[])
        (self.reports/"review_summary_local-a.json").write_text("{}")
        rows,_ = data_service.load(self.root)
        self.assertIsNone(rows["local-a"]["raw_event_count"])
        self.assertIsNone(rows["local-a"]["average_webcam_fps"])

    def test_legacy_and_malformed(self):
        (self.reports/"review_summary_2.json").write_text("bad")
        (self.reports/"review_timeline_2.csv").write_text("event,duration,confidence\nNo Face,5,\n")
        rows,errors = data_service.load(self.root)
        self.assertTrue(errors)
        self.assertEqual(rows["2"]["timeline"][0]["duration"],5)
        self.assertIsNone(rows["2"]["timeline"][0]["confidence"])

    def test_path_validation(self):
        path=self.root/"evidence"/"session_a"
        path.mkdir(parents=True)
        Image.new("RGB",(24,24)).save(path/"image.jpg")
        good="evidence/session_a/image.jpg"
        record=dict(session_id="a",timeline=[dict(evidence=[good])])
        self.assertTrue(evidence_service.image(self.root,record,good))
        for bad in ("../image.jpg","evidence/session_b/image.jpg","evidence/session_a/../../image.jpg",
                    str(path/"image.jpg"),"evidence/session_a/image.jpg:secret"):
            self.assertIsNone(evidence_service.resolve(self.root,"a",bad))
        self.assertIsNone(evidence_service.resolve(self.root,"b",good))
        self.assertIsNone(evidence_service.image(self.root,{**record,"synthetic":True},good))

    def test_registry_and_audit(self):
        row=dict(zip(registry.FIELDS,["A-7","Sample Learner","example@example.test","Example","Test","Math",42]))
        with self.assertRaises(ValueError):
            registry.validate(dict(row,email="invalid"))
        registry.save(self.root,row)
        registry.link(self.root,"x",row)
        registry.save(self.root,dict(row,subject="Art"),True)
        for state in ("Reviewed","Needs clarification"):
            registry.record(self.root,"x","1",state,"Example remark","Operator")
        profiles,exams,audit=registry.read(self.root)
        self.assertEqual(exams["x"]["subject"],"Math")
        self.assertEqual(profiles[0]["subject"],"Art")
        self.assertEqual(len(audit),2)
        self.assertEqual(data_service.decorate([dict(session_id="x",timeline=[dict(id=1)])],audit)[0]["status"],"Needs clarification")

    def test_reports(self):
        row=data_service.decorate(demo_service.sessions(),[])[0]
        self.assertTrue(report_service.pdf(row).startswith(b"%PDF"))
        self.assertIn(b"confidence",report_service.csv_bytes(row))
        self.assertIn("session_id",json.dumps(row))

    def test_access_boundary(self):
        context=SimpleNamespace(headers={"Host":"127.0.0.1:8501","Origin":"http://127.0.0.1:8501"},
                                ip_address=None,is_embedded=False)
        st=SimpleNamespace(context=context,get_option=lambda k:"127.0.0.1")
        with patch.dict(os.environ,PL_LOCAL="1"):
            self.assertTrue(access.local_allowed(st))
            context.headers["X-Forwarded-For"]="127.0.0.1"
            self.assertFalse(access.local_allowed(st))
            st.get_option=lambda k:"0.0.0.0"
            self.assertFalse(access.local_allowed(st))

    def test_demo_navigation_isolated(self):
        with patch.dict(os.environ, PL_BROWSER="1"), dashboard_mode(), \
             patch("services.registry.read",side_effect=AssertionError), \
             patch("services.monitor.launch",side_effect=AssertionError),patch("services.evidence_service.image",side_effect=AssertionError), \
             patch("services.data_service.load",side_effect=AssertionError),patch("services.data_service.mysql_sessions",side_effect=AssertionError):
            app=AppTest.from_file(APP,default_timeout=30).run()
            if app.exception:
                self.fail(dashboard_diagnostics(app))
            click(app,"Explore Demo")
            self.assertEqual(len(app.get("plotly_chart")),7)
            click(app,next(b.label for b in app.button if b.label.startswith("Open DEMO")))
            for item in ("Candidates","Examination","Session history","Evidence gallery",
                         "Review center","Reports","Settings","Overview","Back to home"):
                click(app,item)
                self.assertFalse(app.get("download_button"))

    def test_local_pages(self):
        from services import portal
        import secrets
        password = secrets.token_urlsafe()
        portal.setup(self.root,"Example","test@example.test",password)
        sample=demo_service.sessions()[0]
        (self.reports/"review_summary_DEMO-042.json").write_text(json.dumps(sample))
        copytree(Path(APP).with_name("assets"), self.root/"assets")
        with patch.dict(os.environ, PL_BROWSER="1"), dashboard_mode(local=True), \
             patch("services.access.local_allowed",return_value=True),patch("services.data_service.mysql_sessions",return_value="Local reports"), \
             patch("dashboard_ui.theme.ROOT",self.root),patch("dashboard_ui.sessions.ROOT",self.root), \
             patch("dashboard_ui.workspace.ROOT",self.root),patch("dashboard_ui.accounts.ROOT",self.root):
            app=AppTest.from_file(APP,default_timeout=30).run()
            click(app,"Local workspace")
            self.assertFalse(app.get("download_button"))
            app.text_input[0].set_value("test@example.test")
            app.text_input[1].set_value(password)
            click(app,"Sign in")
            click(app,"Reports")
            self.assertEqual(len(app.get("download_button")),4)
            click(app,"Candidates")
            click(app,"Review center")

            app.text_area[0].set_value("Synthetic verification")
            click(app,"Record review")
            self.assertEqual(len(registry.read(self.root)[2]),1)

    def test_imports_do_not_start_hardware_or_database(self):
        import importlib
        with patch("cv2.VideoCapture",side_effect=AssertionError), \
             patch("pymysql.connect",side_effect=AssertionError), \
             patch("subprocess.Popen",side_effect=AssertionError):
            importlib.import_module("test_combined_phone")
            importlib.reload(dashboard)

    def test_exclusive_monitor(self):
        from services.monitor import busy,acquire
        lock = acquire(self.root)
        self.assertIsNotNone(lock)
        try:
            self.assertTrue(busy(self.root))
        finally:
            lock.close()
        self.assertFalse(busy(self.root))

    def test_config_and_fallback(self):
        import tomllib
        settings=tomllib.loads((Path(APP).parent/".streamlit/config.toml").read_text(encoding="utf-8"))
        self.assertEqual(settings["server"]["address"],"127.0.0.1")
        with patch.dict(os.environ,PL_DB_USER="example",PL_DB_PASSWORD="temporary"), \
             patch("pymysql.connect",side_effect=OSError):
            self.assertIn("unavailable",data_service.mysql_sessions({}))

    def test_review_demo_and_sign_in(self):
        with dashboard_mode(),patch("services.registry.record",side_effect=AssertionError):
            app=AppTest.from_file(APP,default_timeout=30).run()
            click(app,"Sign In")
            self.assertEqual(len(app.text_input),0)
            app=AppTest.from_file(APP,default_timeout=30).run()
            click(app,"Explore Demo")
            click(app,"Review center")
            app.text_area[0].set_value("Practice only")
            click(app,"Record review")
            self.assertEqual(len(app.session_state["practice"]),1)
