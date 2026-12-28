"""Session-scoped fictional data for the institutional dashboard components."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from secrets import token_urlsafe
import time
from uuid import uuid4

import streamlit as st

from dashboard_ui import accounts
from dashboard_ui.theme import brand
from services import institution_trials, portal, registry
from session_analytics import SessionAnalytics


ADMIN = "admin@example.test"
EXAMINER = "examiner@example.test"
CANDIDATE = "riley@example.test"


@contextmanager
def preview_ticket(store, email):
    token = token_urlsafe(32)
    now = time.time()
    with registry.connection(store) as db:
        db.execute("INSERT INTO tickets VALUES (?,?,?,?)", (portal.digest(token), email, now + 60, now + 60))
    try:
        yield token
    finally:
        portal.logout(store, token)


def finish(store, token, row, *, calibrated):
    sid = row["session"]
    portal.check_local_run(store, token, sid)
    _, snapshots, _ = registry.read(store)
    analytics = SessionAnalytics(sid, 0)
    analytics.wall_start = datetime.fromisoformat(row["started"])
    analytics.started_at = analytics.wall_start.isoformat()
    if calibrated:
        analytics.request(0)
        analytics.resume(10, "success")
    analytics.frames = 540
    summary = analytics.summary([
        dict(event="Head Deviation", start_s=18, duration=4),
        dict(event="Frequent Finger Changes", start_s=32, duration=3),
    ], duration=45, latency=115)
    summary.update(snapshots[sid], synthetic=True, automatic_evidence_consent=False,
                   evidence_count=0, evidence_references=[], end_reason="Simulated examination completed")
    portal.finish(store, summary)


def seed():
    store = registry.DemoWorkspace()
    portal.setup(store, "ProctorLens Sample Academy", ADMIN, token_urlsafe(24))
    with preview_ticket(store, ADMIN) as token:
        portal.manage(store, token, "create", EXAMINER, portal.STAFF, token_urlsafe(24))
        cid = portal.register(store, "Riley Sample", CANDIDATE, token_urlsafe(24), "DEMO-01", token)
        portal.register(store, "Casey Sample", "casey@example.test", token_urlsafe(24), "DEMO-02", token)
        institution_trials.assign_roster(store, token, cid, EXAMINER)
    with preview_ticket(store, EXAMINER) as token:
        for exam in ("Practice assessment", "Quantitative reasoning"):
            portal.schedule(store, token, exam, "Mathematics", date.today(), 30, EXAMINER,
                            "Read the sample instructions and complete the simulated examination.", [cid])
    with preview_ticket(store, CANDIDATE) as token:
        _, _, rows, _ = portal.workspace(store, token)
        assignment = next(row for row in rows if row["exam"] == "Practice assessment")
        portal.prepare(store, token, assignment["id"], uuid4().hex)
        _, _, rows, _ = portal.workspace(store, token)
        finish(store, token, next(row for row in rows if row["id"] == assignment["id"]), calibrated=True)
    return store


def reset_view():
    st.session_state.page = "Overview"
    for key in ("selected", "add", "schedule_request"):
        st.session_state.pop(key, None)


def render(staff, candidate):
    if "institution_demo" not in st.session_state:
        st.session_state.institution_demo = seed()
    store = st.session_state.institution_demo
    st.session_state.setdefault("page", "Overview")
    with st.sidebar:
        role_label = st.radio("Demo role", ("Admin", "Examiner", "Candidate"), horizontal=True,
                              on_change=reset_view)
        role = {"Admin": portal.ADMIN, "Examiner": portal.STAFF, "Candidate": portal.STUDENT}[role_label]
        with registry.connection(store) as db:
            identities = [row["email"] for row in db.execute(
                "SELECT email FROM accounts WHERE role=? AND enabled=1 ORDER BY email", (role,))]
        if not identities:
            st.info("No active fictional accounts for this role.")
            return
        preferred = {"Admin": ADMIN, "Examiner": EXAMINER, "Candidate": CANDIDATE}[role_label]
        email = st.selectbox("Demo account", identities, key=f"demo_account_{role_label}",
                             index=identities.index(preferred) if preferred in identities else 0,
                             on_change=reset_view)
        with st.expander("My profile"):
            st.text(email)
            st.text(f"{role} · Fictional account")
    st.info("Fictional records in this browser session. Institutional sign-in is unavailable here. Use sample information in forms.")
    with preview_ticket(store, email) as token:
        user, people, rows, users = portal.workspace(store, token)
        accounts.show_flash()
        try:
            if role == portal.STUDENT:
                brand()
                candidate(store, token, people[0], rows)
            else:
                staff(store, token, user, people, rows, users)
        except (ValueError, PermissionError) as error:
            st.error(str(error))
