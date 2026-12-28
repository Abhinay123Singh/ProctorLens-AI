"""Session-scoped fictional data for the institutional dashboard components."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from secrets import token_urlsafe
import time
from uuid import uuid4

import streamlit as st

from dashboard_ui import accounts, landing
from dashboard_ui.theme import brand
from services import institution_trials, portal, registry
from session_analytics import SessionAnalytics


ADMIN = "admin@example.test"
EXAMINER = "examiner@example.test"
CANDIDATE = "riley@example.test"
ROLES = {"Admin": portal.ADMIN, "Examiner": portal.STAFF, "Candidate": portal.STUDENT}
PREFERRED = {"Admin": ADMIN, "Examiner": EXAMINER, "Candidate": CANDIDATE}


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


def show_home():
    st.session_state.institution_demo_home = True


def open_workspace(role):
    if st.session_state.get("institution_demo_role") != role:
        reset_view()
    st.session_state.institution_demo_role = role
    st.session_state.institution_demo_home = False


def remember_account(role_label, widget_key):
    st.session_state.institution_demo_accounts[role_label] = st.session_state[widget_key]
    reset_view()


def render(staff, candidate, webcam_url, repository):
    current_role = st.session_state.get("institution_demo_role", "Admin")
    if st.session_state.get("institution_demo_home", True):
        landing.portfolio(open_workspace, current_role, webcam_url, repository)
        return
    if "institution_demo" not in st.session_state:
        st.session_state.institution_demo = seed()
    store = st.session_state.institution_demo
    st.session_state.setdefault("page", "Overview")
    accounts_by_role = st.session_state.setdefault("institution_demo_accounts", {})
    st.button("Back to Home", icon=":material/arrow_back:", on_click=show_home)
    with st.sidebar, st.container(key="demo_controls"):
        st.button("Home", icon=":material/home:", on_click=show_home, width="stretch")
        st.html('<div class="eyebrow">Demo workspace</div>')
        role_label = st.selectbox("Demo role", tuple(ROLES), key="demo_role_menu",
                                  index=tuple(ROLES).index(current_role),
                                  on_change=lambda: open_workspace(st.session_state.demo_role_menu))
        role = ROLES[role_label]
        with registry.connection(store) as db:
            identities = [row["email"] for row in db.execute(
                "SELECT email FROM accounts WHERE role=? AND enabled=1 ORDER BY email", (role,))]
        if not identities:
            st.info("No active fictional accounts for this role.")
            return
        preferred = accounts_by_role.get(role_label, PREFERRED[role_label])
        account_key = f"demo_account_{role_label}"
        email = st.selectbox("Demo account", identities, key=account_key,
                             index=identities.index(preferred) if preferred in identities else 0,
                             on_change=remember_account, args=(role_label, account_key))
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
                st.link_button("Open live webcam trial", webcam_url, icon=":material/videocam:")
                candidate(store, token, people[0], rows)
            else:
                staff(store, token, user, people, rows, users)
        except (ValueError, PermissionError) as error:
            st.error(str(error))
