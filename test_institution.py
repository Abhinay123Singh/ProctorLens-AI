"""Headless checks for the institutional entry and cloud transport boundaries."""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pymysql
import pytest
from streamlit.testing.v1 import AppTest

from dashboard_ui.browser_monitor import BrowserTransport
from services import institution_db, institution_trials, portal


def test_entry_is_locked_without_explicit_mode():
    app_file = Path(__file__).with_name("institution") / "app.py"
    with patch.dict("os.environ", PL_INSTITUTION_ENABLED="0"):
        app = AppTest.from_file(str(app_file), default_timeout=30).run()
    assert not app.exception
    assert not app.dataframe
    assert "institution_demo" not in app.session_state
    assert not any(button.label == "Sign in" for button in app.button)
    assert {"Get Started", "Explore Admin", "Explore Examiner", "Explore Candidate"} <= {
        button.label for button in app.button}
    assert any("Institutional sign-in is unavailable" in element.value for element in app.caption)
    links = {item.proto.url for item in app.get("link_button")}
    assert "https://proctorlens-ai.streamlit.app/" in links
    assert "https://github.com/Abhinay123Singh/ProctorLens-AI" in links


@pytest.mark.parametrize("disabled_option", ["server.enableCORS", "server.enableXsrfProtection"])
def test_host_override_blocks_real_institution_but_allows_fictional_workflow(disabled_option):
    import streamlit as st

    original = st.get_option
    app_file = Path(__file__).with_name("institution") / "app.py"
    with patch.dict("os.environ", PL_INSTITUTION_ENABLED="1"), \
            patch("streamlit.get_option", side_effect=lambda key: False if key == disabled_option else original(key)), \
            patch.object(institution_db.InstitutionStore, "from_settings", side_effect=AssertionError("Real database")), \
            patch("services.data_service.load", side_effect=AssertionError("Private files")), \
            patch("services.data_service.mysql_sessions", side_effect=AssertionError("MySQL mirror")):
        app = AppTest.from_file(str(app_file), default_timeout=30)
        app.session_state["token"] = "stale-institutional-ticket"
        app.run()

        def click(label):
            next(button for button in app.button if button.label == label).click().run()
            assert not app.exception and not app.error

        def role(label):
            next(widget for widget in app.selectbox if widget.label == "Demo role").set_value(label).run()
            assert not app.exception and not app.error

        assert not app.exception and not app.error
        click("Explore Admin")
        assert any("Registered candidates" in item.value for item in app.get("html"))
        click("Candidates")
        click("Add Candidate")
        for label, value in {"Full name": "Taylor Sample", "Candidate email": "taylor@example.test"}.items():
            next(widget for widget in app.text_input if widget.label == label).set_value(value)
        click("Create candidate")
        assert any("Taylor Sample" in str(table.value) for table in app.dataframe)
        click("Home")
        click("Get Started")
        assert any("Taylor Sample" in str(table.value) for table in app.dataframe)
        click("Back to Home")
        click("Explore Examiner")
        assert not any(button.label == "Settings" for button in app.button)
        click("Examination")
        for label, value in {"Exam name": "Algebra check", "Subject": "Mathematics", "Instructions": "Solve a sample problem."}.items():
            next(widget for widget in app.text_input if widget.label == label).set_value(value)
        next(widget for widget in app.multiselect if widget.label == "Candidates").set_value(["DEMO-01"])
        click("Schedule examination")
        click("Home")
        click("Explore Candidate")
        live_trial = next(link for link in app.get("link_button") if link.proto.label == "Open live webcam trial")
        assert live_trial.proto.url == "https://proctorlens-ai.streamlit.app/"
        assert any("Algebra check" in str(table.value) for table in app.dataframe)
        assignment = next(widget for widget in app.selectbox if widget.label == "Assignment")
        assert assignment.value["exam"] == "Algebra check"
        assert not any(button.label == "Reports" for button in app.button)
        next(widget for widget in app.checkbox if widget.label.startswith("I am ready")).set_value(True).run()
        click("Start simulated examination")
        click("Back to Home")
        click("Get Started")
        click("Finish simulated examination")
        role("Examiner")
        click("Session history")
        assert len(app.dataframe[0].value) == 2
        click("Review center")
        next(widget for widget in app.selectbox if widget.label == "Decision").set_value("Reviewed")
        next(widget for widget in app.text_area if widget.label == "Reviewer remarks").set_value("Reviewed fictional observation.")
        click("Record review")
        click("Reports")
        assert app.get("iframe")
        click("Back to Home")
        click("Explore Examiner")
        assert app.get("iframe")
        role("Candidate")
        next(widget for widget in app.selectbox if widget.label == "Demo account").set_value("casey@example.test").run()
        assert not app.dataframe
        assert any("No examinations" in item.value for item in app.info)
        click("Home")
        click("Get Started")
        assert next(widget for widget in app.selectbox if widget.label == "Demo account").value == "casey@example.test"

        fresh = AppTest.from_file(str(app_file), default_timeout=30).run()
        next(button for button in fresh.button if button.label == "Get Started").click().run()
        next(button for button in fresh.button if button.label == "Candidates").click().run()
        assert not fresh.exception and not fresh.error
        assert not any("Taylor Sample" in str(table.value) for table in fresh.dataframe)


def test_configuration_never_falls_back_to_the_local_database():
    with pytest.raises(ValueError, match="required"):
        institution_db.InstitutionStore.from_settings({"PL_DB_USER": "legacy-user"}.get)


def test_password_and_loader_errors_do_not_reach_the_browser():
    store = institution_db.InstitutionStore("example.invalid", "example", "user", "private-test-password")
    assert store.password not in repr(store)
    with patch.object(pymysql, "connect", side_effect=pymysql.OperationalError("private error")) as connect:
        with pytest.raises(institution_db.StorageUnavailable, match="unavailable") as error:
            with store.connection():
                pytest.fail("The failed connection entered a transaction")
    assert "private error" not in str(error.value)
    assert error.value.__suppress_context__
    tls = connect.call_args.kwargs["ssl"]
    assert tls.check_hostname
    assert tls.verify_mode.name == "CERT_REQUIRED"
    assert tls.minimum_version.name == "TLSv1_2"


def test_institutional_registration_requires_an_authorized_operator():
    store = institution_db.InstitutionStore("example.invalid", "example", "user", "secret")
    with pytest.raises(PermissionError, match="invitation"):
        portal.register(store, "Candidate", "candidate@example.test", "example-unused-password")
    with pytest.raises(PermissionError, match="consent"):
        institution_trials.BrowserRun(store, "unused", 1, consent=False)


def test_interrupted_negotiation_does_not_end_a_trial():
    processor = Mock()
    context = SimpleNamespace(state=SimpleNamespace(playing=False, signalling=True),
                              input_video_track=None, output_video_track=None)
    transport = BrowserTransport()
    transport.observe(context)
    context.state.signalling = False
    transport.on_change(processor)
    processor.request_stop.assert_not_called()
    context.state.playing = True
    transport.observe(context)
    context.state.playing = False
    transport.on_change(processor)
    processor.request_stop.assert_called_once_with("Browser camera disconnected", interrupted=True)


def test_no_camera_start_can_retry_without_an_acknowledgement():
    transport = BrowserTransport()
    transport.request_shutdown()
    transport.observe(SimpleNamespace(state=SimpleNamespace(playing=False, signalling=False),
                                      input_video_track=None, output_video_track=None))
    status = {"ended": True, "started": False}
    assert not transport.can_reset_setup(status, now=transport.stop_sent_at)
    assert transport.can_reset_setup(status, now=transport.stop_sent_at+2)
    assert not transport.shutdown_confirmed(status, now=transport.stop_sent_at+2)


def test_long_institutional_exam_receives_fresh_turn_credentials():
    from dashboard_ui import browser_monitor
    from aiortc.rtcicetransport import connection_kwargs
    from streamlit_webrtc.config import compile_rtc_configuration

    settings = {"CLOUDFLARE_TURN_KEY_ID": "fixture-id", "CLOUDFLARE_TURN_KEY_API_TOKEN": "fixture-key"}
    tls = "turns:turn.cloudflare.com:443?transport=tcp"
    udp = "turn:turn.cloudflare.com:3478?transport=udp"
    with patch.object(browser_monitor, "setting", side_effect=settings.get), patch("requests.post") as post:
        post.return_value.status_code = 201
        post.return_value.json.return_value = {"iceServers": [
            {"urls": [udp, tls], "username": "fixture-user", "credential": "temporary-secret"}
        ]}
        config = browser_monitor.rtc_configuration(cloud=True, long_running=True)
        browser_monitor.rtc_configuration(cloud=True, long_running=True)
    assert post.call_count == 2
    assert post.call_args.kwargs["json"] == {"ttl": 10800}
    assert post.call_args.kwargs["allow_redirects"] is False
    assert config["iceServers"][0]["urls"] == [tls, udp]
    assert "fixture-key" not in str(config)
    server = connection_kwargs(compile_rtc_configuration(config).iceServers)
    assert server["turn_ssl"] and server["turn_server"] == ("turn.cloudflare.com", 443)


def test_transaction_rolls_back_and_reconnects_after_interruption():
    store = institution_db.InstitutionStore("example.invalid", "example", "user", "secret")
    connection = Mock()
    cursor = Mock()
    cursor.fetchone.return_value = {"Value": "TLS_AES_128_GCM_SHA256"}

    @contextmanager
    def handshake():
        yield cursor

    connection.cursor.side_effect = handshake
    with patch.object(pymysql, "connect", return_value=connection):
        with pytest.raises(institution_db.StorageUnavailable):
            with store.connection():
                raise pymysql.OperationalError("lost connection")
        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()
        with store.connection():
            pass
    connection.commit.assert_called_once()
    assert connection.close.call_count == 2


def test_idempotent_read_retries_only_transient_failures():
    transient = institution_db.StorageUnavailable("read interrupted", transient=True)
    lookup = Mock(side_effect=[transient, "recovered"])
    assert institution_db.read_with_retry(lookup) == "recovered"
    assert lookup.call_count == 2
    permanent = Mock(side_effect=institution_db.StorageUnavailable("invalid database trust"))
    with pytest.raises(institution_db.StorageUnavailable):
        institution_db.read_with_retry(permanent)
    permanent.assert_called_once()


def test_active_exam_keeps_transport_mounted_without_a_workspace_read():
    file = Path(__file__).with_name("institution") / "app.py"
    env = dict(PL_INSTITUTION_ENABLED="1", PL_INSTITUTION_DB_HOST="example.test",
               PL_INSTITUTION_DB_NAME="test", PL_INSTITUTION_DB_USER="test",
               PL_INSTITUTION_DB_PASSWORD="synthetic-password")
    app = AppTest.from_file(str(file), default_timeout=30)
    app.session_state["token"] = "synthetic-ticket"
    details = {"exam": "History exam", "candidate": "Test Candidate", "candidate_id": "SYN-A",
               "subject": "History", "day": "2026-12-28", "minutes": 15, "instructions": "Answer all questions.",
               "examiner": "examiner@example.test"}
    processor = SimpleNamespace(institutional=SimpleNamespace(details=details))
    app.session_state["institution_browser"] = (processor, "transport")
    with patch.dict("os.environ", env), patch.object(portal, "workspace") as workspace, \
            patch("dashboard_ui.browser_monitor.render_active") as mounted:
        app.run()
    assert not app.exception
    workspace.assert_not_called()
    assert mounted.call_args.args[:2] == (processor, "transport")
    assert mounted.call_args.kwargs == {"institutional": True, "remote": True}
    assert app.header[0].value == "History exam"
    assert any(item.value == "Answer all questions." for item in app.text)
    assert any(item.value == "Examiner · examiner@example.test" for item in app.text)


def test_active_run_access_retries_a_transient_check():
    run = institution_trials.BrowserRun.__new__(institution_trials.BrowserRun)
    transient = institution_db.StorageUnavailable("DB unreachable", transient=True)
    with patch.object(run, "_check", side_effect=[transient, None]) as check:
        run.check()
    assert check.call_count == 2
