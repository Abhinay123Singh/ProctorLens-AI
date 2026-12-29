"""Deployment entry point dedicated to the synthetic browser trial."""
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud_models import configure_runtime

configure_runtime()

import streamlit as st
from streamlit.logger import get_logger
from dashboard_ui import browser_monitor
from dashboard_ui.theme import style
from release_source import REPOSITORY, release_requires_revision, source_revision


for logger_name in ("cloud_models", "dashboard_ui.browser_monitor", "video_processor"):
    get_logger(logger_name).setLevel(logging.INFO)

st.set_page_config(page_title="ProctorLens AI · Synthetic browser trial",
                   page_icon=str(ROOT / "assets" / "logo.svg"), layout="wide")
style()
st.link_button("Return to Dashboard", "https://proctorlens-ai-dashboard.streamlit.app/", icon=":material/arrow_back:")
archive_revision = browser_monitor.setting("PL_SOURCE_REVISION")
revision = source_revision(ROOT, archive_revision)
if revision and (ROOT / ".git").exists() and archive_revision and str(archive_revision).lower() != revision:
    get_logger(__name__).warning("Ignoring PL_SOURCE_REVISION for a Git checkout. The app displays its actual commit.")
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
browser_monitor.render(cloud=True, source_revision=revision)
