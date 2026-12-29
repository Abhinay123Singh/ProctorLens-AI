"""Streamlit entry point for a single institution with persistent MySQL storage."""

from datetime import date, datetime, timezone
import logging
from math import ceil
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud_models import ModelUnavailable, configure_runtime

configure_runtime()

import streamlit as st
from dashboard_ui import accounts, browser_monitor, navigation, overview, sessions
from dashboard_ui.components import cards, go
from dashboard_ui.theme import brand, style
from release_source import REPOSITORY, release_requires_revision, source_revision
from services import institution_db, institution_trials, portal, registry

logger = logging.getLogger(__name__)
setting = browser_monitor.setting
WEBCAM_URL = "https://proctorlens-ai.streamlit.app/"


def framing():
    st.set_page_config(page_title="ProctorLens AI · Institutional workspace",
                       page_icon=str(ROOT / "assets" / "logo.svg"), layout="wide")
    style()
    revision = source_revision(ROOT, setting("PL_SOURCE_REVISION"))
    with st.sidebar, st.container(key="project_links"):
        with st.expander("About ProctorLens AI"):
            st.link_button("GitHub source code", f"{REPOSITORY}/tree/{revision}" if revision else REPOSITORY,
                           icon=":material/code:", width="stretch")
            st.caption(f"Source revision {revision}" if revision else "Source revision unavailable")
    if not revision and (setting("PL_REQUIRE_EXACT_SOURCE") == "1" or
                         release_requires_revision(st.context.headers.get("Host", ""))):
        st.error("The exact corresponding source revision is required for this deployment.")
        st.stop()
    if st.context.is_embedded:
        st.error("Open the institutional workspace directly in a browser tab.")
        st.stop()


def login(store):
    brand()
    st.header("Institutional examination workspace")
    st.write("Administrators manage accounts, examiners schedule and review examinations, and candidates take assigned examinations in the browser.")
    with st.expander("Monitoring, consent and privacy"):
        st.write("Camera processing starts only after you consent and grant browser permission. Audio is disabled. "
                 "This workspace stores examination results and review decisions. It does not retain photographs or video. "
                 "Only authorized institutional roles can access the corresponding records. All AI observations require human review.")
    with st.container(width=510, border=True):
        st.subheader("Sign in")
        accounts.show_flash()
        if store is None:
            st.info("Institutional sign-in is unavailable. Contact your administrator for access.")
        else:
            accounts.sign_in(store)
            st.caption("Contact your administrator for an account or help recovering access.")


def candidate(store, token, person, rows):
    demo = isinstance(store, registry.DemoWorkspace)
    page = navigation.candidate()
    if page == "System check":
        st.header("System check")
        st.write("Use a browser with camera access. Close applications that might be using the camera, "
                 "face a light source, and keep your face within the preview.")
        if demo:
            st.info("Camera setup is simulated in this demo.")
        else:
            browser_monitor.camera_readiness()
            st.caption("The assigned examination checks whether your camera can deliver video after you consent and select Start camera.")
        st.button("Go to my examinations", on_click=go, args=("My examinations",))
        return
    if page == "Examination history":
        st.header("Examination history")
        accounts.history(rows, past_only=True)
        return
    st.header("My examinations")
    st.text(f'Welcome, {person["candidate"]} · {person["candidate_id"]}')
    if demo:
        active = next((row for row in rows if row["session"] and not row["completed"]), None)
        if active:
            from institution.demo import finish

            st.subheader(active["exam"])
            calibrated = st.checkbox("Simulate personal calibration", key=f'calibrated_{active["session"]}')
            if st.button("Finish simulated examination", type="primary"):
                finish(store, token, active, calibrated=calibrated)
                accounts.success("Simulated report ready for examiner review.")
            return
    today = (date.today() if demo else datetime.now(timezone.utc).date()).isoformat()
    available = [row for row in rows if not row["cancelled"] and not row["session"] and row["day"] >= today]
    cards([("sessions", "Upcoming assignments", len(available)),
           ("review", "Completed examinations", sum(bool(row["completed"]) for row in rows))])
    if not available:
        st.info("No examinations are available to start.")
        return
    accounts.history(available)
    exam = st.selectbox("Assignment", available,
                        format_func=lambda row: f'{row["day"]}{"" if demo else " UTC"} · {row["exam"]} · '
                                               f'{row["subject"]} · {row["minutes"]} min')
    if not demo:
        st.text(f'Examiner · {exam["examiner"]}')
    st.text(exam["instructions"])
    if demo:
        consent = st.checkbox("I am ready to start this simulated examination.", key=f'demo_ready_{exam["id"]}')
        if st.button("Start simulated examination", type="primary", disabled=not consent or exam["day"] != today):
            portal.prepare(store, token, exam["id"], uuid4().hex)
            st.rerun()
        return
    from video_processor import ExamVideoProcessor, MonitoringStartupError, TrialBusyError

    st.info("Choose your camera in the video controls. When the preview appears, select Calibrate and look "
            "steadily at the center with your eyes open for ten seconds. The countdown pauses during calibration.")
    if exam["day"] != datetime.now(timezone.utc).date().isoformat():
        st.caption("This examination opens on its scheduled UTC date.")
    consent = st.checkbox("I consent to live camera processing and storage of this examination’s report.",
                          key=f'consent_{exam["id"]}')
    if st.button("Start browser examination", type="primary", disabled=not consent or
                 exam["day"] != datetime.now(timezone.utc).date().isoformat()):
        try:
            run = institution_trials.BrowserRun(store, token, exam["id"], consent=consent)
            transport = browser_monitor.prepare_camera(cloud=True, long_running=run.minutes > 45)
            with st.spinner("Preparing monitoring models…"):
                processor = ExamVideoProcessor(ROOT, consent=consent, cloud=True, institutional=run,
                                               recover_setup=transport.cache is not None,
                                               source_revision=source_revision(ROOT, setting("PL_SOURCE_REVISION")))
        except (ValueError, ModelUnavailable, MonitoringStartupError, TrialBusyError) as error:
            st.error(str(error))
            return
        st.session_state.institution_browser = (processor, transport)
        st.rerun()


def staff(store, token, user, people, rows, users):
    admin = user["role"] == portal.ADMIN
    demo = isinstance(store, registry.DemoWorkspace)
    navigation.render(False, "Institutional database", institutional=True, admin=admin, simulation=demo)
    page = st.session_state.get("page", "Overview")
    if page == "Candidates":
        accounts.candidates(token, people, rows, users, root=store)
    elif page == "Examination":
        accounts.exams(token, user, people, rows, users, root=store)
    elif page == "Monitoring sessions" and not demo:
        accounts.monitoring_sessions(store, token, rows)
    elif page == "Settings" and admin:
        accounts.settings(token, user, users, root=store)
        if demo:
            return
        st.subheader("System health")
        institution_db.check(store)
        st.success("Institutional database connected over verified TLS.")
        st.caption("Camera capacity is one active or initializing examination per application process.")
        try:
            capture = browser_monitor.camera_constraints()["video"]
        except ValueError as error:
            st.warning(str(error))
        else:
            st.caption(f"Camera target {capture['width']['ideal']} × {capture['height']['ideal']} "
                       f"at {capture['frameRate']['ideal']} FPS · Audio disabled")
        st.caption("Turnix is selected for this workspace." if setting("PL_TURN_PROVIDER") == "turnix"
                   else "This workspace uses the configured ICE servers.")
        st.subheader("Recent institutional audit history")
        st.dataframe(institution_trials.audit_history(store, token), hide_index=True)
    else:
        if demo:
            records, _, _ = portal.reports(store, token)
            total, pages = len(records), 1
        else:
            total = institution_trials.report_count(store, token)
            pages = max(1, ceil(total / institution_trials.REPORTS_PER_PAGE))
            page_number = st.number_input("Report page", 1, pages,
                                          min(st.session_state.get("institution_report_page", 1), pages),
                                          disabled=pages == 1,
                                          on_change=lambda: st.session_state.update(
                                              institution_report_page=st.session_state.institution_report_page_input),
                                          key="institution_report_page_input")
            records = institution_trials.reports(store, token, offset=(page_number - 1) * institution_trials.REPORTS_PER_PAGE)
        if page == "Session history":
            sessions.history(records)
        elif page in ("Session detail", "Review center", "Reports"):
            if page != "Session detail":
                records = sessions.filters(records, "review_queue" if page == "Review center" else "reports")
            selected = sessions.choose(records)
            if selected and page == "Session detail":
                sessions.detail(selected, institutional=True)
            elif selected and page == "Review center":
                sessions.review(selected, False, root=store, token=token)
            elif selected and page == "Reports":
                sessions.downloads(selected, False, institutional=True)
        else:
            active = {"In Progress", "Ending"}
            today = datetime.now(timezone.utc).date().isoformat()
            metrics = [("sessions", "Scheduled examinations", len({row["exam_id"] for row in rows})),
                       ("pulse", "Active sessions", sum(accounts.assignment_status(row, today) in active for row in rows)),
                       ("review", "Completed sessions", sum(bool(row["completed"]) for row in rows))]
            if admin:
                metrics[0:0] = [
                    ("users", "Registered candidates", len(people)),
                    ("users", "Total examiners", sum(account["role"] == portal.STAFF for account in users)),
                ]
            st.header("Overview")
            cards(metrics)
            overview.render(records, people, demo, paginated=pages > 1, institutional=True)


def main():
    framing()
    enabled = setting("PL_INSTITUTION_ENABLED") == "1"
    cors = st.get_option("server.enableCORS") is True
    xsrf = st.get_option("server.enableXsrfProtection") is True
    if not (enabled and cors and xsrf):
        if enabled:
            logger.warning("Institutional admission blocked by server settings (CORS=%s, XSRF=%s)", cors, xsrf)
        from institution.demo import render

        render(staff, candidate, WEBCAM_URL, REPOSITORY)
        return
    run_institution()


def institutional_workspace():
    try:
        store = institution_db.InstitutionStore.from_settings(setting)
    except (TypeError, ValueError):
        logger.warning("Institutional database settings are incomplete or invalid")
        login(None)
        return
    token = st.session_state.get("token")
    if not token:
        login(store)
        return
    if active := st.session_state.get("institution_browser"):
        # The run checks its bound assignment and ticket on admission and during
        # monitoring. Keep the camera and save controls mounted during DB outages.
        def reset():
            del st.session_state.institution_browser
            if active[1].cache:
                active[1].cache.discard()

        processor, transport = active
        details = processor.institutional.details
        st.header(details["exam"])
        st.text(f'{details["candidate"]} · {details["candidate_id"]}')
        st.caption(f'{details["subject"]} · {details["day"]} UTC · {details["minutes"]} minutes')
        st.text(f'Examiner · {details["examiner"]}')
        with st.expander("Examination instructions"):
            st.text(details["instructions"])
        browser_monitor.render_active(processor, transport, reset, institutional=True, remote=True)
        return
    user, people, rows, users = institution_db.read_with_retry(portal.workspace, store, token)
    accounts.profile(user, token, root=store)
    accounts.show_flash()
    if user["role"] == portal.STUDENT:
        if not people or people[0]["archived"]:
            raise PermissionError("Candidate profile is unavailable.")
        candidate(store, token, people[0], rows)
    else:
        staff(store, token, user, people, rows, users)


def run_institution():
    try:
        institutional_workspace()
    except PermissionError:
        if active := st.session_state.get("institution_browser"):
            active[0].request_stop("Institutional authorization ended", interrupted=True)
        if st.session_state.get("token"):
            try:
                portal.workspace(institution_db.InstitutionStore.from_settings(setting), st.session_state.token)
            except (PermissionError, ValueError, institution_db.StorageUnavailable):
                navigation.home()
        st.error("Access denied. Sign in with an authorized account or check the assignment.")
    except institution_db.StorageUnavailable as error:
        if active := st.session_state.get("institution_browser"):
            active[0].request_stop("Institutional database connection interrupted", interrupted=True)
        logger.warning("Institutional database operation unavailable")
        st.error(str(error))
        if st.button("Retry database connection"):
            st.rerun()
    except ValueError as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
