"""Opt-in integration checks against two disposable MySQL schemas over TLS."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from streamlit.testing.v1 import AppTest

from institution.admin import import_legacy
from services import institution_db, institution_trials as exams, portal, registry


BROWSER_CASES = {
    "candidate": ("Browser automation", "Ended by user"),
    "timer": ("Browser timer", "Time limit reached"),
    "staff": ("Browser staff completion", "Ended by authorized examination staff"),
}


def denied(operation, expected=PermissionError):
    try:
        operation()
    except expected:
        return
    raise AssertionError("The operation should have been rejected")


def summary(sid):
    return {"session_id": sid, "candidate_id": "untrusted-test-value", "started_at": exams.utc_now(),
            "session_duration_s": 24, "pause_s": 0, "raw_event_count": 1, "calibration_status": "success",
            "timeline": [{"id": "fixture-event", "event": "Integration test observation", "evidence": []}]}


def sign_in_app(email, password):
    application = Path(__file__).with_name("app.py")
    app = AppTest.from_file(str(application), default_timeout=30).run()
    assert not app.exception and not app.error
    app.text_input[0].set_value(email)
    app.text_input[1].set_value(password)
    next(button for button in app.button if button.label == "Sign in").click().run()
    assert not app.exception and not app.error, [error.value for error in app.error]
    return app


def main():
    if os.getenv("PL_INSTITUTION_VERIFY") != "disposable-schemas":
        raise SystemExit("Use dedicated empty synthetic test schemas and enable PL_INSTITUTION_VERIFY.")
    store = institution_db.InstitutionStore.from_settings(os.getenv)
    if sys.argv[1:]:
        mode = sys.argv[1]
        case = os.getenv("PL_TEST_BROWSER_END", "candidate")
        title, reason = BROWSER_CASES[case]
        credentials = json.loads(Path(os.environ["PL_TEST_BROWSER_FIXTURE"]).read_text(encoding="utf-8"))
        examiner = "examiner@example.test"
        token = portal.login(store, examiner, credentials["password"])
        if mode == "--prepare-browser":
            portal.schedule(store, token, title, "Generated media", datetime.now(timezone.utc).date(), 1, examiner,
                            "Use generated camera media only", ["SYN-A"])
        elif mode == "--request-browser-end" and case == "staff":
            active, = [row for row in portal.workspace(store, token)[2] if row["exam"] == title and row["session"]]
            exams.request_end(store, token, active["session"])
        elif mode == "--browser-result":
            from services.report_service import json_view, pdf, xlsx

            report, = [row for row in portal.reports(store, token)[0] if row["exam"] == title]
            assignment, = [row for row in portal.workspace(store, token)[2] if row["exam"] == title]
            assert report["candidate_id"] == "SYN-A" and report["browser_camera_consent"] is True
            assert report["examiner"] == examiner and report["exam_id"] == assignment["exam_id"]
            assert report["session_id"] == assignment["session"] and report["assignment_id"] == assignment["id"]
            assert report["synthetic"] is False and not report["evidence_count"]
            assert report["average_webcam_fps"] > 0 and report["raw_event_count"] > 0
            assert report["calibration_attempts"] and report["end_reason"] == reason
            admin = portal.login(store, "admin@example.test", credentials["password"])
            assert any(row["session_id"] == report["session_id"] for row in portal.reports(store, admin)[0])
            exported = json_view(report)
            assert (exported["session_id"], exported["assignment_id"], exported["examiner"]) == (
                assignment["session"], assignment["id"], examiner)
            assert pdf(report).startswith(b"%PDF") and xlsx(report).startswith(b"PK")
            print(f"PASS: authorized examiner and admin retrieved the generated-camera report ({case})")
        else:
            raise SystemExit("Unknown browser verification command.")
        return
    beta = replace(store, name=os.environ["PL_TEST_SECOND_SCHEMA"], user=os.environ["PL_TEST_SECOND_USER"],
                   password=os.environ["PL_TEST_SECOND_PASSWORD"])
    if (store.name, store.user) == (beta.name, beta.user) or store.name == beta.name or store.user == beta.user:
        raise SystemExit("Each test institution requires an independent schema and account.")
    denied(lambda: institution_db.check(replace(store, host="127.0.0.1")), institution_db.StorageUnavailable)
    denied(lambda: institution_db.check(replace(store, name=beta.name)), institution_db.StorageUnavailable)
    password = token_urlsafe(24)
    admin, examiner, unrelated, candidate, peer = [f"{name}@example.test" for name in
                                                   ("admin", "examiner", "other", "candidate", "peer")]
    today = datetime.now(timezone.utc).date()
    portal.setup(store, "Synthetic institution A", admin, password)
    denied(lambda: portal.setup(store, "Second bootstrap", admin, password), ValueError)
    institution_db.check(store)
    denied(lambda: portal.login(store, admin, "incorrect"), ValueError)
    admin_token = portal.login(store, admin, password)
    for address in (examiner, unrelated):
        portal.manage(store, admin_token, "create", address, portal.STAFF, password)
    cid = portal.register(store, "Test candidate", candidate, password, "SYN-A", admin_token)
    portal.register(store, "Another test candidate", peer, password, "SYN-B", admin_token)
    staff_token = portal.login(store, examiner, password)
    denied(lambda: portal.schedule(store, staff_token, "Blocked", "Scope", today, 1, examiner, "Test", [cid]), ValueError)
    exams.assign_roster(store, admin_token, cid, examiner)
    other_token = portal.login(store, unrelated, password)
    denied(lambda: exams.assign_roster(store, staff_token, cid, unrelated))
    portal.schedule(store, staff_token, "Review test", "Testing", today, 1, examiner, "Only synthetic inputs", [cid])
    user_token = portal.login(store, candidate, password)
    peer_token = portal.login(store, peer, password)
    aid = portal.workspace(store, user_token)[2][0]["id"]
    denied(lambda: exams.BrowserRun(store, peer_token, aid, consent=True))
    denied(lambda: exams.BrowserRun(store, user_token, aid, consent=False))
    denied(lambda: portal.reports(store, user_token))
    denied(lambda: portal.manage(store, user_token, "create", "blocked@example.test", portal.ADMIN, password))
    grants = [exams.BrowserRun(store, user_token, aid, consent=True) for _ in range(2)]
    assert not portal.workspace(store, user_token)[2][0]["session"], "Preflight must not consume the assignment"

    def claim(grant):
        try:
            grant.start(uuid4().hex, False)
            return grant
        except PermissionError:
            return None

    with ThreadPoolExecutor(2) as pool:
        winners = [grant for grant in pool.map(claim, grants) if grant]
    assert len(winners) == 1
    run = winners[0]
    assert run.check() is False
    denied(lambda: exams.request_end(store, other_token, run.session))
    denied(lambda: exams.request_end(store, user_token, run.session))
    exams.request_end(store, staff_token, run.session)
    exams.request_end(store, staff_token, run.session)
    assert run.check() is True
    assert sum(row["action"] == "browser_exam_end_requested" and row["subject"] == run.session
               for row in exams.audit_history(store, admin_token)) == 1
    denied(lambda: run.finish(summary(uuid4().hex)))
    real_store = run.store
    run.store = replace(store, port=1)
    denied(lambda: run.finish(summary(run.session)), institution_db.StorageUnavailable)
    run.store = real_store
    run.finish(summary(run.session))
    denied(lambda: exams.request_end(store, staff_token, run.session))
    run.finish(dict(summary(run.session), session_duration_s=99))
    denied(lambda: portal.review(store, other_token, run.session, "fixture-event", "Reviewed", "Unauthorized"))
    portal.review(store, staff_token, run.session, "fixture-event", "Reviewed", "Verified integration fixture")
    portal.review(store, staff_token, run.session, "fixture-event", "Reviewed", "Verified integration fixture")
    record, = portal.reports(replace(store), staff_token)[0]
    assert record["candidate_id"] == cid and record["session_duration_s"] == 24
    assert record["reviewer_remarks"] == ["Verified integration fixture"] and not record["evidence_count"]
    assert portal.reports(store, other_token)[0] == []
    assert any(row["action"] == "browser_exam_completed" for row in exams.audit_history(store, admin_token))

    with patch.dict(os.environ, PL_INSTITUTION_ENABLED="1"):
        for email, expected in ((admin, "System settings"), (examiner, "Reports"), (candidate, "Log out")):
            app = sign_in_app(email, password)
            assert expected in [button.label for button in app.button]
            if email == candidate:
                assert not any(button.label == "Reports" for button in app.button)
            elif email == examiner:
                next(button for button in app.button if button.label == "Reports").click().run()
                iframe, = app.get("iframe")
                assert not app.exception and not app.error
                assert "data:application/json;base64," in iframe.proto.srcdoc
                assert not app.get("download_button")
    portal.manage(store, admin_token, "reset", peer, password=token_urlsafe(24))
    denied(lambda: portal.workspace(store, peer_token))
    portal.manage(store, admin_token, "update", peer, "Disabled")
    denied(lambda: portal.login(store, peer, password), ValueError)
    with store.connection() as db:
        db.execute("UPDATE tickets SET expires=0 WHERE digest=?", (portal.digest(other_token),))
    denied(lambda: portal.workspace(store, other_token))
    portal.schedule(store, staff_token, "Cancellation test", "Testing", today, 1, examiner, "Fixture", [cid])
    cancelled = next(row for row in portal.workspace(store, user_token)[2] if row["exam"] == "Cancellation test")
    portal.cancel_assignment(store, staff_token, cancelled["id"])
    denied(lambda: exams.BrowserRun(store, user_token, cancelled["id"], consent=True))

    portal.schedule(store, staff_token, "Admission retry", "Testing", today, 1, examiner, "Fixture", [cid])
    retry_assignment = next(row for row in portal.workspace(store, user_token)[2] if row["exam"] == "Admission retry")
    admitted = exams.BrowserRun(store, user_token, retry_assignment["id"], consent=True)
    original_claim = admitted._claim
    attempts = 0

    def claim_after_lost_receipt(session):
        nonlocal attempts
        attempts += 1
        snapshot = original_claim(session)
        if attempts == 1:
            raise institution_db.StorageUnavailable("Synthetic commit receipt loss", transient=True)
        return snapshot

    retry_session = uuid4().hex
    with patch.object(admitted, "_claim", side_effect=claim_after_lost_receipt):
        assert admitted.start(retry_session, False)["assignment_id"] == retry_assignment["id"]
    assert attempts == 2
    denied(lambda: exams.BrowserRun(store, user_token, retry_assignment["id"], consent=True))
    admitted.finish(summary(retry_session))
    assert sum(row["session_id"] == retry_session for row in portal.reports(store, staff_token)[0]) == 1

    # Exercise the deployed v2 upgrade path as well as the clean install on alpha.
    with beta.connection() as db:
        for statement in institution_db.SCHEMA[:-len(institution_db.RUN_CONTROL_SCHEMA)]:
            db.execute(statement)
        db.execute("INSERT INTO pl_schema(id,version) VALUES(1,2)")
    institution_db.migrate(beta)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        portal.setup(root, "Synthetic institution B", admin, password)
        legacy_admin = portal.login(root, admin, password)
        portal.manage(root, legacy_admin, "create", examiner, portal.STAFF, password)
        legacy_cid = portal.register(root, "Legacy test candidate", candidate, password, "LEGACY-CANDIDATE", legacy_admin)
        portal.schedule(root, legacy_admin, "Migrated exam", "Synthetic data", date.today(), 1, examiner,
                        "Migration fixture", [legacy_cid])
        legacy_user = portal.login(root, candidate, password)
        legacy_aid = portal.workspace(root, legacy_user)[2][0]["id"]
        legacy_sid = uuid4().hex
        portal.prepare(root, legacy_user, legacy_aid, legacy_sid)
        legacy_report = summary(legacy_sid)
        portal.finish(root, legacy_report)
        (root / "reports").mkdir()
        (root / "reports" / f"review_summary_{legacy_sid}.json").write_text(json.dumps(legacy_report), encoding="utf-8")
        registry.record(root, legacy_sid, "fixture-event", "Reviewed", "Legacy synthetic review", examiner)
        source = root / ".proctorlens" / "workspace.sqlite3"
        original = source.read_bytes()
        assert import_legacy(beta, root) == 1 and source.read_bytes() == original
    beta_token = portal.login(beta, admin, password)
    assert portal.workspace(beta, beta_token)[0]["institution"] == "Synthetic institution B"
    denied(lambda: portal.workspace(beta, admin_token))
    denied(lambda: portal.workspace(store, beta_token))
    migrated, = portal.reports(beta, beta_token)[0]
    assert migrated["candidate_id"] == legacy_cid and migrated["reviewer_remarks"] == ["Legacy synthetic review"]

    if destination := os.getenv("PL_TEST_BROWSER_FIXTURE"):
        portal.schedule(store, staff_token, "Browser automation", "Generated media", today, 1, examiner,
                        "Use generated camera media only", [cid])
        Path(destination).write_text(json.dumps({"email": candidate, "password": password}), encoding="utf-8")
    print("PASS: MySQL TLS, roles, schedule, consent gate, concurrent starts, restart, report storage, "
          "idempotent review, database interruption, cancellation, cross-institution isolation and read-only import")


if __name__ == "__main__":
    main()
