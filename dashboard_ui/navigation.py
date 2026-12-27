import streamlit as st
from .components import button
from .theme import brand

NAV = {"Workspace":[("Overview","grid_view"),("Candidates","group"),("Examination","videocam")],
       "Review":[("Session history","history"),("Evidence gallery","photo_library"),
                 ("Review center","fact_check"),("Reports","description")],
       "System":[("Settings","settings")]}


def home():
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def render(demo,source):
    with st.sidebar:
        brand()
        for group,links in NAV.items():
            st.html(f'<div class="eyebrow">{group}</div>')
            for label,icon in links:
                selected = label == st.session_state.page or (label=="Session history" and st.session_state.page=="Session detail")
                button(label,label,"nav_"+icon,primary=selected,icon=icon)
        subtitle = "Synthetic data only" if demo else source
        st.html(f'<div class="rail"><strong>{"Demo workspace" if demo else "Local workspace"}</strong><br>{subtitle}<br>Human review required</div>')
        if demo:
            st.button("Back to home",on_click=home,icon=":material/home:",width="stretch")
    if demo:
        st.html('<div class="eyebrow">Demo workspace &nbsp; / &nbsp; Synthetic data only</div>')
