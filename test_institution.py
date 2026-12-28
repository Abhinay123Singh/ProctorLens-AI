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
    assert not app.text_input
    assert any("sign-in is unavailable" in element.value for element in app.info)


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


def test_no_camera_start_can_acknowledge_shutdown_and_retry():
    transport = BrowserTransport()
    transport.request_shutdown()
    transport.observe(SimpleNamespace(state=SimpleNamespace(playing=False, signalling=False),
                                      input_video_track=None, output_video_track=None))
    assert transport.shutdown_confirmed({"ended": True, "started": False}, now=transport.idle_since+2)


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
    app.session_state["institution_browser"] = ("processor", "transport", {"iceServers": []})
    with patch.dict("os.environ", env), patch.object(portal, "workspace") as workspace, \
            patch("dashboard_ui.browser_monitor.render_active") as mounted:
        app.run()
    assert not app.exception
    workspace.assert_not_called()
    assert mounted.call_args.args[:3] == ("processor", "transport", {"iceServers": []})
    assert mounted.call_args.kwargs == {"institutional": True, "remote": True}


def test_active_run_access_retries_a_transient_check():
    run = institution_trials.BrowserRun.__new__(institution_trials.BrowserRun)
    transient = institution_db.StorageUnavailable("DB unreachable", transient=True)
    with patch.object(run, "_check", side_effect=[transient, None]) as check:
        run.check()
    assert check.call_count == 2
