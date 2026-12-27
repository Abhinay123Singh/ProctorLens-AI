"""Opt-in synthetic browser-camera workspace. No institutional account access."""
import json
import os
import time

import streamlit as st

from .theme import ROOT, brand


def enabled():
    return os.getenv("PL_BROWSER") == "1" and os.getenv("PL_LOCAL") != "1"


def setting(name):
    value = os.getenv(name)
    if value is not None:
        return value
    try:
        return st.secrets.get(name)
    except FileNotFoundError:
        return None


def rtc_configuration(*, cloud=False):
    # An explicit ICE list takes precedence. Only short-lived relay credentials
    # belong in that list, as it is sent to the browser by WebRTC.
    raw = setting("PL_WEBRTC_ICE_SERVERS")
    if raw is None:
        key = setting("CLOUDFLARE_TURN_KEY_ID")
        token = setting("CLOUDFLARE_TURN_KEY_API_TOKEN")
        if key or token:
            if not isinstance(key, str) or not isinstance(token, str) or not key.strip() or not token.strip():
                raise ValueError("Configure both Cloudflare TURN secrets.")
            # Streamlit exports root-level secrets to the process environment.
            # The supported provider integration retrieves temporary ICE credentials.
            return None
        return {"iceServers": [{"urls": "stun:stun.l.google.com:19302"}] if cloud else []}
    try:
        servers = json.loads(raw)
        if not isinstance(servers, list):
            raise ValueError
        for server in servers:
            if not isinstance(server, dict) or set(server) - {"urls", "username", "credential"}:
                raise ValueError
            urls = server.get("urls")
            urls = [urls] if isinstance(urls, str) else urls
            if not isinstance(urls, list) or not urls or any(
                    not isinstance(url, str) or not url.startswith(("stun:", "stuns:", "turn:", "turns:"))
                    or not url.split(":", 1)[1].strip() or "@" in url for url in urls):
                raise ValueError
            if any(not isinstance(server[field], str) for field in ("username", "credential") if field in server):
                raise ValueError
    except (TypeError, ValueError):
        raise ValueError("PL_WEBRTC_ICE_SERVERS must be a valid JSON list of STUN/TURN server objects.") from None
    return {"iceServers": servers}


class BrowserTransport:
    """Track acknowledgements from the supported WebRTC component context."""

    def __init__(self):
        self.context = None
        self.seen_active = False
        self.seen_playing = False
        self.idle_since = None
        self.stop_sent_at = None
        self.confirmed = False

    def observe(self, context):
        self.context = context
        self.seen_playing |= context.state.playing
        if context.state.playing or context.state.signalling:
            self.seen_active = True
            self.idle_since = None
        elif self.stop_sent_at is not None and self.idle_since is None:
            self.idle_since = time.monotonic()

    def on_change(self, processor):
        if self.context is None:
            return
        if self.context.state.playing or self.context.state.signalling:
            self.observe(self.context)
        elif self.seen_active:
            self.idle_since = time.monotonic()
            if self.seen_playing:
                processor.request_stop("Browser camera disconnected", interrupted=True)

    def request_shutdown(self):
        if self.stop_sent_at is None:
            self.stop_sent_at = time.monotonic()

    def shutdown_confirmed(self, status, now=None):
        now = time.monotonic() if now is None else now
        context = self.context
        # The frontend reports idle at STOPPING, before its delayed peer close.
        # Keep the component mounted through the stop handshake and settling time.
        self.confirmed = bool(
            status["ended"] and self.stop_sent_at is not None and self.idle_since is not None
            and now - max(self.stop_sent_at, self.idle_since) >= 1.5
            and context is not None and not context.state.playing and not context.state.signalling
            and context.input_video_track is None and context.output_video_track is None
            and (not status["started"] or status["media_ended"])
        )
        return self.confirmed


def completion(status, transport, *, institutional=False):
    if status["ended"]:
        st.subheader("Examination completed" if status["started"] else "Examination did not start")
    else:
        st.subheader("Ending examination")
    if transport.confirmed:
        st.success("Camera stopped · WebRTC session closed")
    elif transport.stop_sent_at is not None and time.monotonic() - transport.stop_sent_at > 8:
        st.warning("Camera shutdown is unconfirmed. If the camera indicator remains on, "
                   "close this browser tab after downloading the report.")
    else:
        st.info("Stopping camera and releasing monitoring resources…")
    if status["error"]:
        st.error(status["error"])
    if status["end_reason"]:
        st.write(f"Completion reason — {status['end_reason']}")
    summary = status["summary"]
    if summary is not None:
        duration, observations, episodes, calibration = st.columns(4)
        duration.metric("Examination duration", f"{summary['session_duration_s']:.1f}s")
        observations.metric("Raw observations", summary["raw_event_count"])
        episodes.metric("Unique episodes", summary["unique_episodes"])
        calibration.metric("Calibration status", summary["calibration_status"])
        st.caption("All observations require human review. They do not establish misconduct.")
        if institutional:
            if status["storage_pending"]:
                st.error("Report storage is unconfirmed. Keep this page open and retry saving.")
            else:
                st.success("Examination report saved for authorized reviewers.")
        else:
            st.download_button("Download JSON report", json.dumps(summary, indent=2, allow_nan=False),
                               file_name=f"browser_trial_{summary['session_id']}.json",
                               mime="application/json", on_click="ignore")


def render(*, cloud=False):
    from cloud_models import ModelUnavailable
    from video_processor import ExamVideoProcessor, MonitoringStartupError, TrialBusyError

    brand()
    st.header("Browser webcam trial")
    st.write("Synthetic Candidate · Browser test workspace")
    processor = st.session_state.get("browser_processor")
    if processor is None:
        try:
            config = rtc_configuration(cloud=cloud)
        except ValueError as error:
            st.error(str(error))
            return
        st.info("Your browser sends live camera frames to this application server for analysis. "
                "Audio is disabled. No photographs or video recordings are saved. "
                "The synthetic report is kept in server memory for this browser session until you leave or reset it.")
        st.caption("Evidence capture is disabled in synthetic trials because they run without an "
                   "institutional evidence workspace, per-exam photo consent or authorized reviewer.")
        st.write("**Calibration guide**")
        st.write("Sit facing the camera with your face fully visible, even lighting and the camera near eye level. "
                 "After the preview appears, select Calibrate and look steadily at the screen center with your "
                 "eyes open for ten seconds. The examination countdown pauses during sampling. "
                 "You can recalibrate after the cooldown.")
        if cloud and config is not None and not any(
                url.startswith(("turn:", "turns:"))
                for item in config["iceServers"]
                for url in ([item["urls"]] if isinstance(item["urls"], str) else item["urls"])):
            st.caption("This deployment uses STUN without a TURN relay. Some remote networks may require TURN.")
        consent = st.checkbox("I consent to live webcam processing for this synthetic trial.")
        minutes = st.number_input("Examination duration (minutes)", min_value=1, max_value=10, value=3)
        if st.button("Start browser examination", type="primary", disabled=not consent):
            try:
                with st.spinner("Preparing monitoring models…"):
                    st.session_state.browser_processor = ExamVideoProcessor(
                        ROOT, consent=consent, minutes=int(minutes), cloud=cloud)
                    st.session_state.browser_transport = BrowserTransport()
                    st.session_state.browser_rtc_config = config
            except (ModelUnavailable, MonitoringStartupError, TrialBusyError) as error:
                st.error(str(error))
                return
            st.rerun()
        return

    def reset():
        del st.session_state.browser_processor
        del st.session_state.browser_transport
        del st.session_state.browser_rtc_config

    render_active(processor, st.session_state.browser_transport, st.session_state.browser_rtc_config, reset)


def render_active(processor, transport, config, reset, *, institutional=False):
    from streamlit_webrtc import WebRtcMode, webrtc_streamer
    from services.institution_db import StorageUnavailable

    reset_label = "Return to my examinations" if institutional else "New browser trial"
    if transport.confirmed:
        status = processor.status()
        completion(status, transport, institutional=institutional)
        if institutional and status["storage_pending"] and st.button("Retry saving report", type="primary"):
            try:
                processor.retry_storage()
            except (StorageUnavailable, PermissionError, ValueError):
                st.error("The report could not be saved. Contact your administrator if this persists.")
            else:
                st.rerun()
        if st.button(reset_label, disabled=institutional and status["storage_pending"]):
            reset()
            st.rerun()
        return

    initial_render = True

    @st.fragment(run_every=1)
    def controls():
        status = processor.status()
        # Only the controls poll. Signalling is reconciled by full app runs,
        # including component events, so timer reruns cannot interrupt an offer.
        with st.container():
            if status["stopping"]:
                completion(status, transport, institutional=institutional)
                st.button(reset_label, disabled=True)
            else:
                timer, calibrate, stop = st.columns([1, 1, 1])
                remaining = status["remaining"]
                if remaining is None:
                    timer.metric("Remaining", "Waiting")
                else:
                    minutes, seconds = divmod(remaining, 60)
                    timer.metric("Remaining (paused)" if status["calibration_active"] else "Remaining",
                                 f"{minutes:02d}:{seconds:02d}")
                if calibrate.button("Calibrate", width="stretch",
                                    disabled=not status["can_calibrate"] or status["calibration_pending"]):
                    processor.request_calibration()
                if stop.button("Stop Examination", type="primary", width="stretch"):
                    processor.request_stop()
                if not status["started"]:
                    st.info("Select Start camera in the video area and allow camera access when prompted.")
                elif status["calibration_active"]:
                    st.progress(status["calibration_progress"], text=status["calibration_message"])
                    st.caption("Countdown paused during calibration.")
                elif status["calibration_pending"]:
                    st.info("Calibration requested; waiting for the next frame.")
                elif status["calibration_success"] is True:
                    st.success(status["calibration_message"])
                elif status["calibration_success"] is False:
                    st.warning(status["calibration_message"])
                else:
                    st.caption("Select Calibrate and look at the center with eyes open for ten seconds.")
        status = processor.status()
        if not initial_render and (transport.shutdown_confirmed(status) or
                                   status["stopping"] and transport.stop_sent_at is None):
            st.rerun()

    controls()
    initial_render = False
    status = processor.status()
    if status["stopping"]:
        transport.request_shutdown()
    try:
        context = webrtc_streamer(
            key="browser-camera-" + processor.key,
            mode=WebRtcMode.SENDRECV,
            rtc_configuration=config,
            media_stream_constraints={
                "video": {"width": {"ideal": 640, "max": 640},
                          "height": {"ideal": 480, "max": 480},
                          "frameRate": {"ideal": 12, "max": 15}},
                "audio": False,
            },
            # The native Start action initiates a single getUserMedia request.
            # An automatic True on initial mount can start multiple peers before
            # the frontend has moved out of its initial STOPPED state.
            desired_playing_state=False if status["stopping"] else None,
            queued_video_frames_callback=processor.recv_queued,
            on_video_ended=processor.on_ended,
            on_change=lambda: transport.on_change(processor),
            async_processing=True,
            sendback_audio=False,
            media_toggle_controls=False,
            translations={"start": "Start camera", "stop": "Stop camera"},
        )
    except Exception as error:
        processor.request_stop(f"WebRTC connection error ({type(error).__name__})", interrupted=True)
        st.error("The WebRTC connection failed. Attempting to stop the camera.")
        return
    transport.observe(context)
    if transport.shutdown_confirmed(processor.status()):
        st.rerun()
