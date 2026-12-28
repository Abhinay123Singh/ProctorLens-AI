"""Fictional role walkthrough backed only by the current Streamlit session."""
import streamlit as st

from dashboard_ui.theme import brand


def render():
    brand()
    st.header("Synthetic examination dashboard")
    st.info("Institutional sign-in is unavailable. This demo uses fictional records and simulated examinations.")
    role = st.radio("Demo role", ("Admin", "Examiner", "Candidate"), horizontal=True)
    demo = st.session_state.setdefault("institution_demo", {"candidate": False, "exam": None, "status": None})

    if role == "Admin":
        st.subheader("Fictional roster")
        st.write("Examiner · Morgan Sample")
        if st.button("Add sample candidate", disabled=demo["candidate"]):
            demo["candidate"] = True
        if demo["candidate"]:
            st.write("Candidate · Riley Sample")
        return

    if not demo["candidate"]:
        st.info("Switch to Admin and add the sample candidate to begin.")
        return

    if role == "Examiner":
        st.subheader("Assignments and review")
        if demo["exam"] is None:
            exam = st.selectbox("Sample examination", ("Quantitative reasoning", "Computer science"))
            if st.button("Assign to Riley Sample"):
                demo.update(exam=exam, status="Scheduled")
        if demo["exam"] is not None:
            st.write(f'{demo["exam"]} · Riley Sample · {demo["status"]}')
        if demo["status"] in ("Completed", "Reviewed"):
            st.write("Simulated result · One head-direction observation for human review")
            if st.button("Mark simulated result as reviewed", disabled=demo["status"] == "Reviewed"):
                demo["status"] = "Reviewed"
                st.rerun()
        return

    st.subheader("My sample examination")
    if demo["exam"] is None:
        st.info("Switch to Examiner to schedule the sample examination.")
        return
    if demo["status"] == "Scheduled" and st.button("Start simulated examination"):
        demo["status"] = "In progress"
    if demo["status"] == "In progress" and st.button("Finish simulated examination"):
        demo["status"] = "Completed"
    st.write(f'{demo["exam"]} · {demo["status"]}')
