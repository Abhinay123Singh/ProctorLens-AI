"""Deployment entry point dedicated to the synthetic browser trial."""
import os
from pathlib import Path
import sys

# Set resource limits before importing any numerical or model libraries.
for variable in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "2"
os.environ["YOLO_AUTOINSTALL"] = "False"
os.environ["YOLO_OFFLINE"] = "True"

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from dashboard_ui import browser_monitor
from dashboard_ui.theme import style
from release_source import REPOSITORY, release_requires_revision, source_revision


st.set_page_config(page_title="ProctorLens AI · Synthetic browser trial",
                   page_icon=str(ROOT / "assets" / "logo.svg"), layout="wide")
style()
revision = source_revision(ROOT, browser_monitor.setting("PL_SOURCE_REVISION"))
if revision:
    st.link_button("Source code · GNU AGPL-3.0", f"{REPOSITORY}/tree/{revision}")
    st.caption(f"Corresponding source revision {revision} · GNU AGPL-3.0-only")
else:
    st.link_button("Project source · GNU AGPL-3.0", REPOSITORY)
    st.caption("Exact corresponding source is not yet published or verified for this checkout.")
    required = browser_monitor.setting("PL_REQUIRE_EXACT_SOURCE") == "1"
    if required or release_requires_revision(st.context.headers.get("Host", "")):
        st.error("The exact source revision must be available before starting a hosted trial.")
        st.stop()
browser_monitor.render(cloud=True)
