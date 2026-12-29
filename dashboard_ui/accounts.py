from datetime import date
from datetime import datetime, timezone
import sqlite3
import time
from secrets import token_urlsafe
from uuid import uuid4
import streamlit as st
from services import portal as api, monitor
from services.registry import DemoWorkspace
from services.institution_db import InstitutionStore
from .components import go
from .theme import ROOT, brand, intro
from . import navigation

def success(message):
    st.session_state.flash = message
    st.rerun()

def show_flash():
    message = st.session_state.pop("flash", None)
    if isinstance(message, str) and message.strip():
        st.success(message)

def registration(token=None, *, root=None):
    root = ROOT if root is None else root
    version = st.session_state.get("registration",0)
    with st.form(f"registration_{version}", clear_on_submit=True):
        name = st.text_input("Full name", max_chars=160, autocomplete="name")
        demo = isinstance(root, DemoWorkspace)
        email = st.text_input("Candidate email", max_chars=160,
                              placeholder="learner@example.test" if demo else None, autocomplete="email")
        cid = st.text_input("Candidate ID (leave blank to generate)", max_chars=48) if token else ""
        password = token_urlsafe(24) if demo else st.text_input(
            "Candidate password", type="password", max_chars=256, autocomplete="new-password",
            help="Use 12–256 characters.")
        confirmation = password if demo else st.text_input(
            "Confirm password", type="password", max_chars=256, autocomplete="new-password")
        if st.form_submit_button("Create candidate" if token else "Sign up", type="primary"):
            if password != confirmation:
                raise ValueError("Passwords must match.")
            if demo:
                email = fictional_email(email)
            with st.spinner("Creating candidate account…"):
                cid = api.register(root,name,email,password,cid,token)
            st.session_state.registration = version+1
            if not token:
                st.session_state.page = "Sign in"
            success(f"Candidate {cid} registered." if demo else f"Candidate {cid} registered. Sign in with the registered email.")


def fictional_email(value):
    email = api.address(value)
    if not email.endswith("@example.test"):
        raise ValueError("Use a fictional address ending in @example.test.")
    return email

def sign_in(root):
    try:
        with st.form("login",clear_on_submit=True):
            email = st.text_input("Email address", max_chars=320, autocomplete="username")
            password = st.text_input("Password", type="password", max_chars=256, autocomplete="current-password")
            if st.form_submit_button("Sign in",type="primary"):
                if not email.strip() or not password:
                    raise ValueError("Enter your email address and password.")
                with st.spinner("Signing in…"):
                    token = api.login(root,email,password)
                navigation.home()
                st.session_state.token = token
                st.session_state.page = "Overview"
                st.rerun()
    except ValueError as exc:
        st.error(str(exc))


def access(*, signup=False):
    brand()
    try:
        api.migrate(ROOT)
        show_flash()
        if signup:
            st.header("Create a candidate account")
            try:
                registration()
            except ValueError as exc:
                st.error(str(exc))
            st.button("Already registered? Sign in", on_click=go, args=("Sign in",))
        else:
            st.header("Sign in")
            sign_in(ROOT)
            st.caption("Contact your administrator if you need to recover access to your account.")
            st.button("Create a candidate account", on_click=go, args=("Sign up",))
    except ValueError as exc:
        st.error(str(exc))
    except sqlite3.Error:
        st.error("Account storage unavailable. Contact the administrator.")


def profile(u,token, *, root=None):
    root = ROOT if root is None else root
    with st.sidebar:
        with st.expander("My profile",expanded=True):
            st.text(u["email"])
            st.text(u["role"]+" · "+u["institution"])
            st.caption("Choose Light, Dark or System from the appearance selector in the upper-right app menu.")
            if not isinstance(root, DemoWorkspace):
                with st.form("change_password", clear_on_submit=True):
                    current = st.text_input("Current password", type="password", max_chars=256)
                    new = st.text_input("New password", type="password", max_chars=256)
                    if st.form_submit_button("Change password"):
                        api.change_password(root, token, current, new)
                        navigation.home()
                        st.session_state.flash = "Password changed. Sign in with your new password."
                        st.rerun()
            if st.button("Log out",width="stretch"):
                api.logout(root,token)
                navigation.home()
                st.rerun()

def settings(token,u,users, *, root=None):
    root = ROOT if root is None else root
    if u["role"]!=api.ADMIN:
        st.info("Manage your appearance in My profile. Contact an administrator for account changes.")
        return
    st.subheader("Institution")
    name = st.text_input("Institution name",u["institution"])
    if st.button("Save institution"):
        api.manage(root,token,"institution",name)
        success("Institution updated.")
    st.subheader("Accounts")
    st.dataframe(users,hide_index=True)
    with st.form("staff",clear_on_submit=True):
        email = st.text_input("Staff email")
        role = st.selectbox("Staff role",[api.STAFF,api.ADMIN])
        demo = isinstance(root, DemoWorkspace)
        password = token_urlsafe(24) if demo else st.text_input("Password (12–256 characters)",type="password")
        if st.form_submit_button("Create staff account"):
            if demo:
                email = fictional_email(email)
            api.manage(root,token,"create",email,role,password)
            success("Account created.")
    others = [a for a in users if a["email"]!=u["email"]]
    if others:
        target = st.selectbox("Manage account",others,format_func=lambda a:a["email"])
        choices = [api.STUDENT] if target["role"]==api.STUDENT else [api.STAFF,api.ADMIN]
        role = st.selectbox("Set access",choices+["Disabled"],index=None)
        confirmed = role != "Disabled" or st.checkbox(
            "Disable sign-in and revoke this account’s sessions", key=f"disable_{target['email']}")
        if st.button("Apply access",disabled=not role or not confirmed):
            api.manage(root,token,"update",target["email"],role)
            success("Access updated. Previous sign-ins revoked.")
        if not isinstance(root, DemoWorkspace):
            with st.form("password_reset", clear_on_submit=True):
                temporary = st.text_input("New account password", type="password", max_chars=256,
                                          autocomplete="new-password", help="Use 12–256 characters.")
                confirmed_reset = st.checkbox("Revoke this account’s existing sessions",
                                              key=f"reset_{target['email']}")
                if st.form_submit_button("Reset selected account password"):
                    if not confirmed_reset:
                        raise ValueError("Confirm the password reset and session revocation.")
                    api.manage(root, token, "reset", target["email"], password=temporary)
                    success("Password reset. Deliver it privately to the account owner.")

    if not isinstance(root, (InstitutionStore, DemoWorkspace)):
        from collections import Counter
        import os
        from database import configured, requested, queued_status, retry

        st.subheader("Workstation MySQL mirror")
        statuses = Counter(item["mysql_status"] for item in queued_status(root).values())
        st.caption(f'{statuses["saved"]} synchronized · {statuses["pending"]} pending · {statuses["failed"]} failed')
        application_account = configured() and os.getenv("PL_DB_USER", "").casefold() != "root"
        if not application_account:
            st.info("Configure a complete, dedicated MySQL application account in the dashboard process environment."
                    if requested() else "MySQL is disabled. Examination reports are saved locally.")
        if st.button("Retry saved reports", disabled=not application_account or not (statuses["pending"] or statuses["failed"])):
            with api.authorized(root, token, api.ADMIN):
                pass
            results = Counter(retry(root).values())
            st.info(f'{results["saved"]} synchronized · {results["pending"]} pending · {results["failed"]} failed this attempt')


def assignment_status(row, today):
    if row["completed"]:
        return "Completed"
    if row["cancelled"]:
        return "Cancelled"
    if row["session"]:
        if "deadline" not in row or (row["deadline"] or 0) > time.time():
            return "Ending" if row.get("end_requested") else "In Progress"
        return "Interrupted"
    return "Expired" if row["day"] < today else "Scheduled"


def history(rows, *, past_only=False):
    if rows:
        today = (datetime.now(timezone.utc).date() if "deadline" in rows[0] else date.today()).isoformat()
        if past_only:
            rows = [row for row in rows if assignment_status(row, today) != "Scheduled"]
    if rows:
        st.dataframe([{"Exam":a["exam"],"Date":a["day"],"Session":a["session"] or "—",
                       "Status":assignment_status(a, today),
                       "Planned (min)":a["minutes"],
                       "Total elapsed (s)":str(round(a["seconds"],1)) if a["seconds"] is not None else "—",
                       "Observations":str(a["observations"]) if a["completed"] else "—",
                       "Calibration":a["calibration"] or "Pending"} for a in rows],hide_index=True)
    else:
        st.caption("No examinations in your history." if past_only else "No assignments yet.")


def monitoring_sessions(root, token, rows):
    from services.institution_trials import request_end

    st.subheader("Monitoring sessions")
    today = datetime.now(timezone.utc).date().isoformat()
    started = [row for row in rows if row["session"]]
    if not started:
        st.info("No examination sessions have started.")
        return
    active = {row["session"]: row for row in started if assignment_status(row, today) == "In Progress"}
    with st.form("end_browser_exam"):
        run = st.selectbox("Active examination to end", list(active), index=None,
                           format_func=lambda sid: f'{active[sid]["exam"]} · {active[sid]["cid"]}')
        confirmed = st.checkbox("End this examination and save observations collected so far.", disabled=not active)
        if st.form_submit_button("Request examination end", disabled=not active):
            if not run or not confirmed:
                raise ValueError("Select the active examination and confirm ending it.")
            request_end(root, token, run)
            success("End requested. The camera will close and the report will appear after it is saved.")
    st.dataframe([{"Session": row["session"], "Candidate ID": row["cid"], "Exam": row["exam"],
                   "Status": assignment_status(row, today)} for row in started],
                 hide_index=True, width="stretch")

def candidates(token,people,rows,users, *, root=None):
    root = ROOT if root is None else root
    intro("Directory","Candidates","Search the roster, open a profile or register a candidate.")
    if st.button("Add Candidate",type="primary"):
        st.session_state.add = True
    if st.session_state.get("add"):
        registration(token, root=root)
    query = st.text_input("Search by name, email or ID").casefold()
    people = [p for p in people if query in " ".join(str(p.get(k,"")) for k in
                                                    ("candidate","candidate_id","email")).casefold()]
    if not people:
        st.info("No matching candidates.")
        return
    st.dataframe([{"Candidate ID":p["candidate_id"],"Full name":p["candidate"],"Email":p["email"],
                   "Institution":p["institution"],"Status":"Archived" if p["archived"] else "Active"}
                  for p in people],hide_index=True,width="stretch")
    p = st.selectbox("View profile",people,format_func=lambda p:p["candidate_id"]+" · "+p["candidate"])
    cid = p["candidate_id"]
    st.text(p["email"]+" · "+p["institution"])
    history([r for r in rows if r["cid"]==cid])
    if not p["archived"]:
        if users and not any(a["cid"]==cid for a in users):
            with st.form("activate_"+cid,clear_on_submit=True):
                verified = st.checkbox("I verified this existing candidate and their email in person.")
                password = st.text_input("New candidate password",type="password")
                if st.form_submit_button("Enable candidate login"):
                    if not verified:
                        raise ValueError("Verify the candidate before enabling login.")
                    api.activate(root,token,cid,password)
                    success("Candidate login enabled. Historical sessions remain unchanged.")
        name = st.text_input("Edit full name",p["candidate"],key="name_"+cid)
        email = st.text_input("Edit email",p["email"],key="email_"+cid) if users else None
        if st.button("Save candidate"):
            try:
                if email is not None and isinstance(root, DemoWorkspace):
                    email = fictional_email(email)
                api.edit(root,token,cid,name,email=email)
            except (ValueError,PermissionError) as exc:
                st.error(str(exc))
            except (sqlite3.Error,OSError):
                st.error("Could not save the candidate profile. No changes were applied. Try again.")
            else:
                success("Candidate profile updated.")
        confirm = st.checkbox("Archive this candidate and disable sign-in",key="archive_"+cid)
        if st.button("Archive candidate",disabled=not confirm):
            api.edit(root,token,cid,p["candidate"],True)
            success("Candidate archived.")
        if users and isinstance(root, (InstitutionStore, DemoWorkspace)):
            from services.institution_trials import assign_roster
            examiners = [user["email"] for user in users if user["enabled"] and user["role"] == api.STAFF]
            examiner = st.selectbox("Roster examiner", examiners, key=f"roster_{cid}", index=None)
            if st.button("Assign roster examiner", disabled=examiner is None):
                assign_roster(root, token, cid, examiner)
                success("Roster examiner updated.")

def exams(token,u,people,rows,users, *, root=None):
    root = ROOT if root is None else root
    cloud = isinstance(root, InstitutionStore)
    from services.institution_trials import MAX_MINUTES
    today = datetime.now(timezone.utc).date() if cloud else date.today()
    maximum = MAX_MINUTES if cloud else 720
    st.subheader("Schedule an examination")
    staff = [a["email"] for a in users if a["enabled"] and a["role"]==api.STAFF] if u["role"]==api.ADMIN else [u["email"]]
    if not staff:
        st.info("Create an examiner in Settings first.")
    available = {a["cid"] for a in users if a["enabled"]}
    names = {p["candidate_id"]:p["candidate"] for p in people if not p["archived"]
             and (not users or p["candidate_id"] in available)}
    if "schedule_request" not in st.session_state:
        st.session_state.schedule_request = uuid4().hex
    request_id = st.session_state.schedule_request
    with st.form("exam_" + request_id):
        title = st.text_input("Exam name")
        subject = st.text_input("Subject")
        day = st.date_input("Exam date (UTC)" if cloud else "Exam date",
                            min_value=today)
        minutes = st.number_input("Planned minutes",1,maximum,60)
        examiner = st.selectbox("Examiner",staff)
        instructions = st.text_input("Instructions",max_chars=2000)
        ids = st.multiselect("Candidates",list(names),format_func=lambda k:k+" · "+names[k])
        retake = st.checkbox("Confirm an intentional retake if an identical assignment already exists.")
        if st.form_submit_button("Schedule examination",type="primary"):
            api.schedule(root,token,title,subject,day,minutes,examiner,instructions,ids,
                         retake=retake, request_id=request_id)
            del st.session_state.schedule_request
            success("Examination assigned.")
    st.subheader("Assignments")
    if not rows:
        st.info("You have no assigned examinations." if u["role"] == api.STAFF else "No assignments have been scheduled.")
        return
    st.dataframe([{"Candidate ID": row["cid"], "Exam": row["exam"], "Subject": row["subject"],
                   "Examiner": row["examiner"], "Date": row["day"], "Minutes": row["minutes"],
                   "Status": assignment_status(row, today.isoformat()), "Session": row["session"] or "—"}
                  for row in rows], hide_index=True)
    eligible = {row["id"]: row for row in rows if not row["cancelled"] and not row["session"]}
    selected = st.selectbox("Assignment to manage", list(eligible), index=None,
                            format_func=lambda key: f'{eligible[key]["day"]} · {eligible[key]["exam"]} '
                                                    f'· {eligible[key]["cid"]} · #{key}')
    if selected is None:
        return
    confirm = st.checkbox("Cancel this candidate’s selected assignment", key=f"cancel_{selected}")
    if st.button("Cancel assignment", disabled=not confirm):
        api.cancel_assignment(root, token, selected)
        success("Assignment cancelled.")
    with st.form(f"reschedule_{selected}"):
        existing = eligible[selected]
        new_day = st.date_input("New examination date", max(today, date.fromisoformat(existing["day"])),
                                min_value=today)
        new_minutes = st.number_input("New planned minutes", 1, maximum, existing["minutes"])
        if st.form_submit_button("Reschedule assignment"):
            api.reschedule_assignment(root, token, selected, new_day, new_minutes)
            success("Assignment schedule saved.")

@st.fragment(run_every=2)
def watch(token,aid):
    proc = st.session_state.monitor_process
    _,_,rows,_ = api.workspace(ROOT,token)
    row = next(a for a in rows if a["id"]==aid)
    exit_code = proc.poll()
    if exit_code is None:
        st.info("Camera ready. Follow the countdown in OpenCV." if row["session"] else "Checking camera and loading models…")
    else:
        del st.session_state.monitor_process
        if row["completed"] and exit_code == 0:
            st.session_state.flash = f'Examination complete · {row["seconds"]:.0f} seconds elapsed · {row["observations"]} observations · Calibration {row["calibration"]}'
        elif row["completed"]:
            st.session_state.failure = "The monitor stopped with an error. Check the session report in the review workspace."
        else:
            st.session_state.failure = "Monitor stopped without a summary. Check camera, models and storage."
        st.rerun()

def student(token,person,rows):
    if "monitor_process" in st.session_state:
        st.header("Examination in progress")
        watch(token,st.session_state.aid)
        return
    page = navigation.candidate()
    if page == "System check":
        st.header("System check")
        st.write("Enable desktop camera access in Windows, close other camera applications, and check your lighting. "
                 "The monitor verifies camera access when you start your assigned examination.")
        st.button("Go to my examinations", on_click=go, args=("My examinations",))
        return
    if page == "Examination history":
        st.header("Examination history")
        history(rows, past_only=True)
        return
    st.header("My examinations")
    st.text(person["candidate"]+" · "+person["candidate_id"]+" · "+person["email"])
    if "failure" in st.session_state:
        st.error(st.session_state.pop("failure"))
    upcoming = [a for a in rows if not a["session"] and not a["cancelled"] and a["day"] >= date.today().isoformat()]
    if not upcoming:
        st.info("No examinations are available to start.")
        return
    a = st.selectbox("Assignment",upcoming,format_func=lambda a:f'{a["day"]} · {a["exam"]} · {a["subject"]} · {a["minutes"]} min')
    st.text(a["instructions"])
    st.info("Close other camera apps. In the camera window, press C once and look at the center for ten seconds with your eyes open. The exam timer pauses during calibration. To end early, press Q, release it, wait one second, then press Q again within five seconds.")
    st.caption("Optional photos cover eligible phone, orientation, absence and multiple-face observations. "
               "Finger movements are recorded as context without automatic photos.")
    with st.form(f'start_{a["id"]}'):
        ready = st.checkbox("I have read the instructions and am ready for webcam monitoring.")
        consent = st.radio("Save optional webcam evidence locally until manually removed?",
                           ["No photos","I consent to evidence photos"],index=None)
        if st.form_submit_button("Start examination",type="primary",disabled=a["day"]!=date.today().isoformat()):
            if not ready or not consent:
                raise ValueError("Confirm readiness and choose an evidence option.")
            st.session_state.monitor_process = monitor.launch(ROOT,token,a["id"],consent.startswith("I "))
            st.session_state.aid = a["id"]
            st.rerun()
