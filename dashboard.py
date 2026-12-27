"""Run with Streamlit. Importing this file never starts a camera or a database."""
import sqlite3
import streamlit as st
from dashboard_ui import landing, navigation, overview, sessions, workspace
from dashboard_ui.theme import ROOT, style
from services.access import local_allowed
from services.data_service import decorate
from services import demo_service, portal
from dashboard_ui import accounts


def data(demo):
    if demo:
        if "sample" not in st.session_state:
            st.session_state.sample = demo_service.sessions()
            st.session_state.practice = []
        rows = st.session_state.sample
        profiles = {s["candidate_id"]:{k:s[k] for k in ("candidate_id","candidate","exam")} for s in rows}
        return decorate(rows,st.session_state.practice),list(profiles.values()),"Synthetic data"
    raise PermissionError


def main():
    st.set_page_config(page_title="ProctorLens AI",page_icon=str(ROOT/"assets"/"logo.svg"),
                       layout="wide",initial_sidebar_state="auto")
    style()
    from dashboard_ui import browser_monitor
    if browser_monitor.enabled():
        browser_monitor.render()
        return
    local = local_allowed(st)
    page = st.session_state.setdefault("page","Home")
    if page=="Sign in" and local:
        with st.container(horizontal_alignment="center"):
            with st.container(width=510,border=True):
                accounts.access()
                st.button("Back to home",on_click=navigation.home)
        return
    if page == "Home":
        landing.render(local)
        return
    demo = not local or st.session_state.get("demo",False)
    if demo:
        records,profiles,source = data(True)
    else:
        token = st.session_state.get("token")
        if not token:
            landing.render(True)
            return
        try:
            user,profiles,rows,users = portal.workspace(ROOT,token)
        except PermissionError:
            navigation.home()
            st.warning("Session expired. Please sign in again.")
            landing.render(True)
            return
        accounts.profile(user,token)
        if "flash" in st.session_state:
            st.success(st.session_state.pop("flash"))
        if user["role"]==portal.STUDENT:
            accounts.student(token,profiles[0],rows)
            return
        records,source,errors = portal.reports(ROOT,token)
        if errors:
            st.warning(f"{len(errors)} reports skipped.")
    navigation.render(demo,source)
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    if page == "Overview":
        overview.render(records,profiles,demo)
    elif page == "Candidates":
        workspace.candidates(profiles,True) if demo else accounts.candidates(token,profiles,rows,users)
    elif page == "Examination":
        workspace.examination(profiles,True) if demo else accounts.exams(token,user,profiles,rows,users)
    elif page == "Session history":
        sessions.history(records)
    elif page == "Settings":
        workspace.settings(True,source) if demo else accounts.settings(token,user,users)
    else:
        selected = sessions.choose(records)
        if selected:
            if page == "Session detail":
                sessions.detail(selected)
            elif page == "Evidence gallery":
                sessions.gallery(selected,demo)
            elif page == "Review center":
                sessions.review(selected,demo)
            elif page == "Reports":
                sessions.downloads(selected,demo)


if __name__ == "__main__":
    try:
        main()
    except PermissionError:
        st.error("Access denied. Check your role and assignments.")
    except (ValueError,RuntimeError) as exc:
        st.error(str(exc))
    except (OSError,sqlite3.Error):
        st.error("The workspace could not read or save local data. Check folder permissions and report formats, then refresh.")
