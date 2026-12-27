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
