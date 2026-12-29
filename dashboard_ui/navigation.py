import streamlit as st
from .components import button
from .theme import brand

NAV = {"Workspace":[("Overview","grid_view"),("Candidates","group"),("Examination","videocam")],
       "Review":[("Session history","history"),("Evidence gallery","photo_library"),
                 ("Review center","fact_check"),("Reports","description")],
       "System":[("Settings","settings")]}

CANDIDATE_PAGES = (
    ("My examinations", "assignment"),
    ("System check", "videocam"),
    ("Examination history", "history"),
)


def candidate():
    page = st.session_state.get("page")
    if page not in {label for label, _ in CANDIDATE_PAGES}:
        st.session_state.page = "My examinations"
    with st.sidebar:
        brand()
        for label, icon in CANDIDATE_PAGES:
            button(label, label, f"candidate_{icon}", primary=label == st.session_state.page, icon=icon)
    return st.session_state.page


def home():
    for key in list(st.session_state.keys()):
        del st.session_state[key]


def render(demo,source, *, institutional=False, admin=False, simulation=False):
    with st.sidebar:
        brand()
        for group,links in NAV.items():
            if institutional:
                links = [pair for pair in links if pair[0] != "Evidence gallery" and (admin or pair[0] != "Settings")]
                if group == "Workspace" and not simulation:
                    links.append(("Monitoring sessions", "monitoring"))
            if not links:
                continue
            st.html(f'<div class="eyebrow">{group}</div>')
            for label,icon in links:
                selected = label == st.session_state.page or (label=="Session history" and st.session_state.page=="Session detail")
                captions = {"Candidates": "User management" if admin else "Candidates",
                            "Examination": "Examination management" if admin else "Assigned examinations",
                            "Session history": "Candidate sessions", "Review center": "Review queue",
                            "Settings": "System settings"}
                display = captions.get(label, label) if institutional and not simulation else label
                button(display,label,"nav_"+icon,primary=selected,icon=icon)
        subtitle = "Synthetic data only" if demo or simulation else source
        workspace = "Demo workspace" if demo or simulation else "Institutional workspace" if institutional else "Local workspace"
        st.html(f'<div class="rail"><strong>{workspace}</strong><br>{subtitle}<br>Human review required</div>')
        if demo:
            st.button("Back to home",on_click=home,icon=":material/home:",width="stretch")
    if demo:
        st.html('<div class="eyebrow">Demo workspace &nbsp; / &nbsp; Synthetic data only</div>')
