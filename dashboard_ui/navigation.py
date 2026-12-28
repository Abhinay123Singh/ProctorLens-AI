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


def render(demo,source, *, institutional=False, admin=False, simulation=False):
    with st.sidebar:
        brand()
        for group,links in NAV.items():
            if institutional:
                links = [pair for pair in links if pair[0] != "Evidence gallery" and (admin or pair[0] != "Settings")]
            if not links:
                continue
            st.html(f'<div class="eyebrow">{group}</div>')
            for label,icon in links:
                selected = label == st.session_state.page or (label=="Session history" and st.session_state.page=="Session detail")
                button(label,label,"nav_"+icon,primary=selected,icon=icon)
        subtitle = "Synthetic data only" if demo or simulation else source
        workspace = "Demo workspace" if demo or simulation else "Institutional workspace" if institutional else "Local workspace"
        st.html(f'<div class="rail"><strong>{workspace}</strong><br>{subtitle}<br>Human review required</div>')
        if demo:
            st.button("Back to home",on_click=home,icon=":material/home:",width="stretch")
    if demo:
        st.html('<div class="eyebrow">Demo workspace &nbsp; / &nbsp; Synthetic data only</div>')
