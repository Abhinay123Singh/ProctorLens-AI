from pathlib import Path
import pandas as pd
import streamlit as st
from .components import button
from .theme import ROOT, intro


def candidates(profiles, demo):
    intro("Workspace","Candidates","Register candidates and prepare their examination details.")
    if profiles:
        st.dataframe(pd.DataFrame(profiles),hide_index=True,width="stretch")
    if demo:
        st.info("These learner IDs are synthetic. Registration is available only on the private workstation.")
        return


def examination(profiles, demo):
    intro("Workspace","Examination setup","The monitor runs in a separate window on this Windows workstation.")
    if demo:
        st.info("Synthetic preview. No camera controls, candidate records or database connections are available here.")
    if not profiles:
        st.info("Register a candidate to set up an examination.")
        button("Register candidate","Candidates","register")
        return
    profile = st.selectbox("Candidate",profiles,format_func=lambda p:f"{p['candidate_id']} · {p['candidate']}")
    with st.container(border=True):
        st.text(profile["exam"])
        st.text(" · ".join(str(profile[k]) for k in ("institution","subject") if profile.get(k)) or "Sample examination")
        if profile.get("minutes"):
            st.caption(f"Planned duration: {profile['minutes']} min. End the session manually with Q.")
    st.subheader("Before you begin")
    st.write("1. Allow desktop camera access in Windows and close other camera applications.")
    st.write("2. Use soft front lighting and avoid a bright window behind you.")
    st.write("3. Press C in the camera window and look at the screen center for ten seconds.")
    st.write("4. Press Q twice in that window to finish, save reports and release the camera.")
    if demo:
        return


def settings(demo,source):
    intro("System","Settings","Workspace access, appearance and storage.")
    st.text("Data source · "+source)
    st.write("**Appearance**  Choose Light, Dark or System in the upper-right app menu.")
    if demo:
        st.info("Demo decisions are temporary. Leaving the workspace clears them.")
    else:
        st.write("**Local operator**  Use only on a private, single-user workstation. Do not expose this service through a proxy, tunnel or shared computer.")
        st.write("Examination records come from local reports and optional MySQL. Profiles and review decisions are in .proctorlens/workspace.sqlite3.")
    st.caption("This public preview uses synthetic data only.")
    st.caption("Human review is mandatory. Model confidence describes object detection only.")
