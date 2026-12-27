from datetime import date
from datetime import datetime, timezone
import sqlite3
import time
import streamlit as st
from services import portal as api, monitor
from services.institution_db import InstitutionStore
from .theme import ROOT, brand, intro
from . import navigation

def success(message):
    st.session_state.flash = message
    st.rerun()

def registration(token=None, *, root=None):
    root = ROOT if root is None else root
    version = st.session_state.get("registration",0)
    with st.form(f"registration_{version}"):
        name = st.text_input("Full name")
        email = st.text_input("Candidate email")
        cid = st.text_input("Candidate ID (leave blank to generate)") if token else ""
        password = st.text_input("Candidate password",type="password",help="Use 12–256 characters.")
        if st.form_submit_button("Create candidate",type="primary"):
            cid = api.register(root,name,email,password,cid,token)
            st.session_state.registration = version+1
            success(f"Candidate {cid} registered. Sign in with the registered email.")

def sign_in(root):
    try:
        with st.form("login",clear_on_submit=True):
            email = st.text_input("Email")
            password = st.text_input("Password",type="password")
            if st.form_submit_button("Sign in",type="primary"):
                token = api.login(root,email,password)
                navigation.home()
                st.session_state.token = token
                st.session_state.page = "Overview"
                st.rerun()
    except ValueError as exc:
        st.error(str(exc))


def access():
    brand()
    try:
        api.migrate(ROOT)
        if "flash" in st.session_state:
            st.success(st.session_state.pop("flash"))
        login,register = st.tabs(["Sign in","Register as candidate"])
        with login:
            sign_in(ROOT)
            st.caption("Use the eye icon to show your password. Password recovery is unavailable.")
        with register:
            registration()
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
            if isinstance(root, InstitutionStore):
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
        password = st.text_input("Password (12–256 characters)",type="password")
        if st.form_submit_button("Create staff account"):
            api.manage(root,token,"create",email,role,password)
            success("Account created.")
    others = [a for a in users if a["email"]!=u["email"]]
    if others:
        target = st.selectbox("Manage account",others,format_func=lambda a:a["email"])
        choices = [api.STUDENT] if target["role"]==api.STUDENT else [api.STAFF,api.ADMIN]
        role = st.selectbox("Set access",choices+["Disabled"],index=None)
        if st.button("Apply access",disabled=not role):
            api.manage(root,token,"update",target["email"],role)
            success("Access updated. Previous sign-ins revoked.")
        if isinstance(root, InstitutionStore):
            with st.form("password_reset", clear_on_submit=True):
                temporary = st.text_input("New account password", type="password", max_chars=256)
                if st.form_submit_button("Reset selected account password"):
                    api.manage(root, token, "reset", target["email"], password=temporary)
                    success("Password reset. Deliver it privately to the account owner.")

def history(rows):
    if rows:
        def state(row):
            if row["completed"]:
                return "Completed"
            if row.get("cancelled"):
                return "Cancelled"
            if row["session"]:
                return "In progress" if (row.get("deadline") or 0) > time.time() else "Interrupted"
            return "Scheduled"
        st.dataframe([{"Exam":a["exam"],"Date":a["day"],"Session":a["session"] or "Scheduled",
                       **({"Status":state(a)} if "cancelled" in a else {}),
                       "Planned (min)":a["minutes"],
                       "Total elapsed (s)":str(round(a["seconds"],1)) if a["seconds"] is not None else "—",
                       "Observations":str(a["observations"]) if a["completed"] else "—",
                       "Calibration":a["calibration"] or "Pending"} for a in rows],hide_index=True)
    else:
        st.caption("No assignments yet.")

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
        if users and isinstance(root, InstitutionStore):
            from services.institution_trials import assign_roster
            examiners = [user["email"] for user in users if user["enabled"] and user["role"] == api.STAFF]
            examiner = st.selectbox("Roster examiner", examiners, key=f"roster_{cid}", index=None)
            if st.button("Assign roster examiner", disabled=examiner is None):
                assign_roster(root, token, cid, examiner)
                success("Roster examiner updated.")

def exams(token,u,people,rows,users, *, root=None):
    root = ROOT if root is None else root
    cloud = isinstance(root, InstitutionStore)
    from services.institution_trials import MAX_MINUTES, cancel
    st.subheader("Schedule an examination")
    staff = [a["email"] for a in users if a["enabled"] and a["role"]==api.STAFF] if u["role"]==api.ADMIN else [u["email"]]
    if not staff:
        st.info("Create an examiner in Settings first.")
    available = {a["cid"] for a in users if a["enabled"]}
    names = {p["candidate_id"]:p["candidate"] for p in people if not p["archived"]
             and (not users or p["candidate_id"] in available)}
    with st.form("exam"):
        title = st.text_input("Exam name")
        subject = st.text_input("Subject")
        day = st.date_input("Exam date (UTC)" if cloud else "Exam date",
                            min_value=datetime.now(timezone.utc).date() if cloud else date.today())
        minutes = st.number_input("Planned minutes",1,MAX_MINUTES if cloud else 720,60)
        examiner = st.selectbox("Examiner",staff)
        instructions = st.text_input("Instructions",max_chars=2000)
        ids = st.multiselect("Candidates",list(names),format_func=lambda k:k+" · "+names[k])
        if st.form_submit_button("Schedule examination",type="primary"):
            api.schedule(root,token,title,subject,day,minutes,examiner,instructions,ids)
            success("Examination assigned.")
    st.subheader("Assignments")
    st.dataframe([{k.title():str(v) if v is not None else "—" for k,v in r.items()
                   if k in ("cid","exam","subject","examiner","day","minutes","session")} for r in rows],
                 hide_index=True)
    if cloud:
        active = {row["exam_id"]: f'{row["day"]} · {row["exam"]}' for row in rows if not row["cancelled"]}
        with st.form("cancel_exam"):
            exam = st.selectbox("Examination to cancel", list(active), format_func=active.get, index=None)
            if st.form_submit_button("Cancel examination", disabled=exam is None):
                cancel(root, token, exam)
                success("Examination cancelled.")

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
    brand()
    st.header("My examinations")
    st.text(person["candidate"]+" · "+person["candidate_id"]+" · "+person["email"])
    if "failure" in st.session_state:
        st.error(st.session_state.pop("failure"))
    history(rows)
    if "monitor_process" in st.session_state:
        watch(token,st.session_state.aid)
        return
    upcoming = [a for a in rows if not a["session"]]
    if not upcoming:
        return
    a = st.selectbox("Assignment",upcoming,format_func=lambda a:f'{a["day"]} · {a["exam"]} · {a["subject"]} · {a["minutes"]} min')
    st.text(a["instructions"])
    st.info("Close other camera apps. In the camera window, press C once and look at the center for ten seconds with your eyes open. The exam timer pauses during calibration. To end early, press Q, release it, wait one second, then press Q again within five seconds.")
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
