import streamlit as st
from .components import cards, button
from .theme import brand, asset


def sign_in(local):
    if local:
        st.session_state.page = "Sign in"
        st.rerun()
    else:
        st.write("Institutional sign-in is not connected. This preview uses synthetic sessions only. Ask the operator for access on a trusted local workstation.")
        button("Explore Demo","Overview","dialog_demo",primary=True)


def render(local):
    with st.container(key="nav"):
        a,b,c,d = st.columns([4,1.5,1.5,1.5],vertical_alignment="center")
        with a:
            brand()
        with b:
            st.html('<a style="color:var(--pl-ink);text-decoration:none;font-weight:600" href="#features" target="_self">Features</a>')
        with c:
            st.html('<a style="color:var(--pl-ink);text-decoration:none;font-weight:600" href="#workflow" target="_self">How it works</a>')
        with d:
            if st.button("Sign In",width="stretch",icon=":material/login:"):
                sign_in(local)
    with st.container(key="hero"):
        left,right = st.columns([1,1.1],vertical_alignment="center",gap="large")
        with left:
            st.html("""<div class="eyebrow">Exam monitoring &amp; review</div>
                <h1 class="hero">Intelligent Vision.<br><span>Smarter Proctoring.</span></h1>
                <div class="lead">Follow an exam from camera setup to human review. See what was observed, when it happened and which moments need a closer look.</div>""")
            with st.container(horizontal=True):
                if st.button("Explore Demo",type="primary",icon=":material/arrow_forward:"):
                    st.session_state.demo = True
                    st.session_state.page = "Overview"
                    st.rerun()
                if local:
                    if st.button("Local workspace",icon=":material/lock:"):
                        sign_in(True)
                else:
                    if st.button("Workspace access", icon=":material/lock:"):
                        sign_in(False)
            st.caption("Synthetic sessions only in the demo. No camera or account required.")
        with right:
            st.html(f'<img style="width:100%;display:block" alt="Illustration of a calibrated session with an observation timeline" src="{asset("review.svg")}">')
    st.html('<h2 id="features">One workspace for the examination team</h2>')
    cards([("eye","Monitor with context","Calibrate for each candidate and separate visibility problems from behavioral observations."),
           ("review","Review the timeline","Inspect duration, model confidence and available evidence before recording a decision."),
           ("chart","Report with clarity","Compare session performance and export a record of reviewer remarks and decisions.")],True)
    st.html('<h2 id="workflow">How it works</h2>')
    for col,(number,title,detail) in zip(st.columns(3),[
            ("01","Prepare","Register the exam, check lighting and ask for evidence consent."),
            ("02","Observe","Start the local camera and calibrate for ten seconds."),
            ("03","Review","Open a session, inspect the evidence and record your findings.")]):
        with col:
            st.html(f'<div class="eyebrow">{number} / {title}</div><div class="muted">{detail}</div>')
    with st.container(key="notice"):
        st.subheader("People make the decisions")
        st.write("Optional evidence stays on the local workstation. Observations guide a human review and cannot establish misconduct on their own.")
    st.divider()
    st.caption("ProctorLens AI   ·   Intelligent Vision. Smarter Proctoring.   /   Local-first examination review")


def portfolio(open_workspace, current_role, webcam_url, repository):
    with st.container(key="hero"):
        text, visual = st.columns([1, 1], gap="large", vertical_alignment="center")
        with text:
            brand()
            st.html('<h1 class="hero">Exam monitoring.<br><span>Human review.</span></h1>')
            st.html('<p class="lead">ProctorLens AI turns exam observations into timelines that examiners can '
                    'review in context. Explore scheduling, monitoring and reporting with fictional records.</p>')
            with st.container(horizontal=True):
                st.button("Get Started", type="primary", icon=":material/arrow_forward:",
                          on_click=open_workspace, args=(current_role,))
                st.link_button("Live AI Webcam Monitoring", webcam_url, icon=":material/videocam:")
                st.link_button("GitHub", repository, icon=":material/code:")
        with visual:
            st.html(f'<img style="width:100%;display:block" alt="Exam monitoring and an observation timeline" '
                    f'src="{asset("review.svg")}">')

    st.header("Choose a role")
    roles = (
        ("Admin", "manage_accounts", "Manage fictional candidates and staff, schedule examinations and view workspace analytics."),
        ("Examiner", "fact_check", "Schedule assignments, review observations and download reports."),
        ("Candidate", "assignment", "Open an assigned exam, try simulated calibration and complete a session."),
    )
    for column, (role, icon, description) in zip(st.columns(3, gap="medium"), roles):
        with column.container(border=True, height="stretch"):
            st.subheader(role)
            st.write(description)
            st.button(f"Explore {role}", icon=f":material/{icon}:", width="stretch",
                      on_click=open_workspace, args=(role,))

    st.header("AI monitoring features")
    cards([("eye", "Personal calibration", "Estimate face presence, head orientation and gaze from facial landmarks."),
           ("shield", "Object and hand observations", "Use YOLO for phone detections and hand landmarks for movement context."),
           ("review", "Timelines and reports", "Group observations by time, record examiner decisions and export reports.")], True)
    st.header("Technology stack")
    st.write("Python and Streamlit for the dashboard · OpenCV, MediaPipe and YOLO for computer vision · "
             "WebRTC for live video · SQLite and MySQL for workspace storage")
    st.caption("Institutional sign-in is unavailable in this demo. Fictional changes stay in your browser session. "
               "The separate live webcam trial generates its own downloadable report. Monitoring observations require human review.")
