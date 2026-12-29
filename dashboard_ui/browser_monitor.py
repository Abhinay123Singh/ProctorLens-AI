"""Browser camera setup and controls for synthetic and institutional exams."""
import json
import logging
import os
import re
import time

import streamlit as st

from .theme import ROOT, brand
from .turnix import CredentialCache


logger = logging.getLogger(__name__)
CLOUDFLARE_TLS_RELAY = "turns:turn.cloudflare.com:443?transport=tcp"
TURNIX_CACHE_KEY = "turnix_credential_cache"
PEER_CLOSE_GRACE_SECONDS = 1.5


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


def ice_urls(server):
    urls = server["urls"]
    return [urls] if isinstance(urls, str) else urls


def has_turn(servers):
    return any(url.startswith(("turn:", "turns:")) for server in servers for url in ice_urls(server))


def alternate_relay_configuration(config):
    """Prefer another configured TCP/TLS endpoint using the same relay credential."""
    from aiortc.rtcicetransport import connection_kwargs
    from streamlit_webrtc.config import compile_ice_servers

    primary = None
    alternatives = []
    for server in config["iceServers"]:
        for url in ice_urls(server):
            if not url.startswith(("turn:", "turns:")):
                continue
            try:
                relay = connection_kwargs(compile_ice_servers([dict(server, urls=url)]))
            except ValueError:
                continue
            if "turn_server" not in relay:
                continue
            if primary is None:
                primary = relay
            elif (relay != primary and relay["turn_transport"] == "tcp"
                  and relay["turn_username"] == primary["turn_username"]
                  and relay["turn_password"] == primary["turn_password"]):
                alternatives.append((server, url, relay))
    if not alternatives:
        raise ValueError("No alternate TCP/TLS TURN route is configured. Check the existing relay endpoints in the app settings.")
    selected, url, _ = min(alternatives, key=lambda item: (
        item[2]["turn_server"][1] != 443, not item[2]["turn_ssl"]))
    ordered = [dict(selected, urls=url)]
    for server in config["iceServers"]:
        if server is not selected:
            ordered.append(server)
            continue
        remaining = [address for address in ice_urls(server) if address != url]
        if remaining:
            ordered.append(dict(server, urls=remaining))
    return {"iceServers": ordered}


def validate_ice_servers(servers):
    if not isinstance(servers, list):
        raise ValueError
    for server in servers:
        if not isinstance(server, dict) or "urls" not in server or set(server) - {"urls", "username", "credential"}:
            raise ValueError
        urls = ice_urls(server)
        if not isinstance(urls, list) or not urls or any(
                not isinstance(url, str) or not url.startswith(("stun:", "stuns:", "turn:", "turns:"))
                or not url.split(":", 1)[1] or any(c.isspace() for c in url) or "@" in url for url in urls):
            raise ValueError
        for field in ("username", "credential"):
            if field in server and not isinstance(server[field], str):
                raise ValueError
            if has_turn([server]) and not server.get(field, "").strip():
                raise ValueError


def extended_cloudflare_credentials(key, token):
    from urllib.parse import quote
    import requests

    # Institutional exams can run 120 minutes plus admission and calibration.
    response = requests.post(
        f"https://rtc.live.cloudflare.com/v1/turn/keys/{quote(key, safe='')}/credentials/generate-ice-servers",
        headers={"Authorization": f"Bearer {token}"},
        json={"ttl": 3 * 3600}, timeout=10, allow_redirects=False,
    )
    if response.status_code not in (200, 201):
        raise ValueError
    return response.json()["iceServers"]


def metered_credentials(domain, key):
    import requests

    response = requests.get(f"https://{domain}/api/v1/turn/credentials", params={"apiKey": key},
                            timeout=10, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError
    servers = response.json()
    validate_ice_servers(servers)
    if not has_turn(servers):
        raise ValueError
    # aiortc uses the first supported TURN URL. Keep Metered's returned order.
    return servers


def turnix_cache():
    if TURNIX_CACHE_KEY not in st.session_state:
        st.session_state[TURNIX_CACHE_KEY] = CredentialCache()
    return st.session_state[TURNIX_CACHE_KEY]


def rtc_configuration(*, cloud=False, long_running=False):
    # This configuration is sent to the browser. Use only short-lived TURN credentials.
    provider = setting("PL_TURN_PROVIDER")
    if provider == "turnix":
        lease = turnix_cache().get(setting("TURNIX_API_TOKEN"))
        return {"iceServers": lease.servers}

    raw = setting("PL_WEBRTC_ICE_SERVERS")
    key = setting("CLOUDFLARE_TURN_KEY_ID")
    token = setting("CLOUDFLARE_TURN_KEY_API_TOKEN")
    metered_domain = setting("METERED_TURN_DOMAIN")
    metered_key = setting("METERED_TURN_CREDENTIAL_API_KEY")
    if provider not in (None, "", "explicit", "metered", "cloudflare"):
        raise ValueError("PL_TURN_PROVIDER must be turnix, explicit, metered or cloudflare.")
    has_override = raw is not None and (not isinstance(raw, str) or bool(raw.strip()))
    if has_override and provider in ("metered", "cloudflare"):
        raise ValueError("Remove PL_WEBRTC_ICE_SERVERS to use the selected TURN provider.")
    if has_override:
        try:
            servers = json.loads(raw)
            validate_ice_servers(servers)
        except (TypeError, ValueError):
            raise ValueError("PL_WEBRTC_ICE_SERVERS must be a valid JSON list. "
                             "TURN entries require a username and credential.") from None
        configured_relay = any(value is not None for value in (key, token, metered_domain, metered_key))
        if (provider == "explicit" or cloud and configured_relay) and not has_turn(servers):
            raise ValueError("The explicit ICE configuration disables the configured TURN relay. "
                             "Supply a TURN entry or select a provider without an ICE override.")
        return {"iceServers": servers}

    if provider == "explicit":
        raise ValueError("Set PL_WEBRTC_ICE_SERVERS for the explicit TURN provider.")
    metered = metered_domain is not None or metered_key is not None
    cloudflare = key is not None or token is not None
    if not provider and metered and cloudflare:
        raise ValueError("Select metered or cloudflare in PL_TURN_PROVIDER.")
    if provider == "metered" or (not provider and metered):
        if (not isinstance(metered_domain, str)
                or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.metered\.live", metered_domain)
                or not isinstance(metered_key, str) or not metered_key.strip()):
            raise ValueError("Configure the Metered app domain and TURN credential API key.")
        try:
            servers = metered_credentials(metered_domain, metered_key.strip())
        except Exception as error:
            logger.warning("Metered TURN configuration failed (%s)", type(error).__name__)
            raise ValueError("The camera relay is unavailable. Retry or contact the deployment operator.") from None
        logger.info("Metered TURN configuration ready for browser trial")
        return {"iceServers": servers}

    if provider != "cloudflare" and not cloudflare:
        return {"iceServers": [{"urls": "stun:stun.l.google.com:19302"}] if cloud else []}
    if not all(isinstance(value, str) and value.strip() for value in (key, token)):
        raise ValueError("Configure both Cloudflare TURN secrets.")

    # Resolve once for this trial so both peers use the same current credentials.
    # The provider helper caches credentials for less than their lifetime.
    from streamlit_webrtc import get_cloudflare_ice_servers

    provider = extended_cloudflare_credentials if long_running else get_cloudflare_ice_servers
    try:
        servers = provider(key.strip(), token.strip())
        validate_ice_servers(servers)
        if not has_turn(servers):
            raise ValueError
    except Exception as error:
        logger.warning("Cloudflare TURN credential setup failed (%s)", type(error).__name__)
        raise ValueError("The camera relay is unavailable. Retry or contact the deployment operator.") from None
    # aiortc uses the first supported TURN URL. The browser retains alternatives.
    servers = sorted(servers, key=lambda server: CLOUDFLARE_TLS_RELAY not in ice_urls(server))
    if CLOUDFLARE_TLS_RELAY in ice_urls(servers[0]):
        urls = sorted(ice_urls(servers[0]), key=lambda url: url != CLOUDFLARE_TLS_RELAY)
        servers[0] = dict(servers[0], urls=urls)
    logger.info("Cloudflare TURN credentials ready for browser trial")
    return {"iceServers": servers}


def camera_readiness():
    st.html("""
        <p id="pl-camera-readiness" role="status">Camera permission status is unavailable.</p>
        <script>
        (async () => {
          const status = document.getElementById('pl-camera-readiness');
          if (!status) return;
          if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
            status.textContent = 'Camera access requires HTTPS or a local browser with camera support.';
            return;
          }
          try {
            const permission = await navigator.permissions.query({name: 'camera'});
            const messages = {
              granted: 'This browser allows camera access for this site.',
              denied: 'Camera access is blocked. Allow it in your browser’s site settings before starting.',
              prompt: 'Your browser will ask for camera access when you start the camera.'
            };
            const show = () => { status.textContent = messages[permission.state]; };
            show();
            permission.addEventListener('change', show, {once: true});
          } catch {
            status.textContent = 'This browser reports camera access when you start the camera.';
          }
        })();
        </script>
    """, unsafe_allow_javascript=True)


def camera_constraints(*, reduced=False):
    bounds = {"WIDTH": (320, 640), "HEIGHT": (240, 480), "FPS": (10, 15)}
    result = {}
    for name, (minimum, maximum) in bounds.items():
        raw = setting(f"PL_WEBRTC_{name}")
        try:
            value = maximum if raw is None else int(raw)
            if isinstance(raw, (float, bool)) or not minimum <= value <= maximum:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"PL_WEBRTC_{name} must be an integer from {minimum} to {maximum}.") from None
        key = "frameRate" if name == "FPS" else name.lower()
        if reduced and name in ("WIDTH", "HEIGHT"):
            value = min(value, 480 if name == "WIDTH" else 360)
        result[key] = {"ideal": 12 if name == "FPS" and raw is None else value, "max": value}
    return {"video": result, "audio": False}


class BrowserTransport:
    """Track acknowledgements from the supported WebRTC component context."""

    def __init__(self, config=None, *, alternate=False, cache=None, media_constraints=None):
        self.config = config
        self.cache = cache
        self.media_constraints = media_constraints
        self.alternate = alternate
        self.retry_at = None
        self.retry_used = False
        self.retry_ready = False
        self.retry_error = None
        self.context = None
        self.seen_active = False
        self.seen_playing = False
        self.idle_since = None
        self.stop_sent_at = None
        self.stop_confirmation = False
        self.confirmed = False
        self.last_connection_state = None

    def observe(self, context):
        self.context = context
        state = (context.state.signalling, context.state.playing,
                 context.input_video_track is not None, context.output_video_track is not None)
        if state != self.last_connection_state:
            logger.info("WebRTC signalling=%s playing=%s input_track=%s output_track=%s", *state)
            self.last_connection_state = state
        self.seen_playing |= context.state.playing
        if context.state.playing or context.state.signalling:
            self.seen_active = True
            self.idle_since = None
        elif self.seen_active and self.idle_since is None:
            self.idle_since = time.monotonic()

    def on_change(self, processor):
        if self.context is None:
            return
        previous_idle = self.idle_since
        self.observe(self.context)
        if self.idle_since is not None and previous_idle is None:
            if processor.reconnect is True and self.seen_active or self.cache and self.seen_playing:
                processor.connection_lost()
            elif self.seen_playing:
                processor.request_stop("Browser camera disconnected", interrupted=True)

    def request_retry(self, processor):
        if self.retry_used or not processor.allow_camera_retry():
            return
        self.retry_used = True
        self.retry_at = time.monotonic()

    def retry_settled(self, now=None):
        now = time.monotonic() if now is None else now
        return (self.retry_at is not None and self.idle_without_tracks()
                and now - max(self.retry_at, self.idle_since or 0) >= PEER_CLOSE_GRACE_SECONDS)

    def refresh(self):
        config = {"iceServers": self.cache.get(setting("TURNIX_API_TOKEN")).servers}
        if self.alternate or self.retry_at is not None:
            try:
                config = alternate_relay_configuration(config)
            except ValueError:
                if self.alternate:
                    raise
        self.config = config

    def request_shutdown(self):
        if self.stop_sent_at is None:
            self.stop_sent_at = time.monotonic()

    def idle_without_tracks(self):
        context = self.context
        return (context is not None and not context.state.playing and not context.state.signalling
                and context.input_video_track is None and context.output_video_track is None)

    def can_reset_setup(self, status, now=None):
        now = time.monotonic() if now is None else now
        return (status["ended"] and not status["started"] and not self.seen_active
                and self.stop_sent_at is not None and now - self.stop_sent_at >= PEER_CLOSE_GRACE_SECONDS
                and self.idle_without_tracks())

    def can_return(self, status, now=None):
        now = time.monotonic() if now is None else now
        return self.can_reset_setup(status, now) or (
            status["ended"] and self.stop_sent_at is not None and self.idle_since is not None
            and now - max(self.stop_sent_at, self.idle_since) >= 10
            and self.idle_without_tracks()
        )

    def shutdown_confirmed(self, status, now=None):
        now = time.monotonic() if now is None else now
        # The frontend reports idle at STOPPING, before its delayed peer close.
        # Keep the component mounted through the stop handshake and settling time.
        self.confirmed = bool(
            status["ended"] and self.stop_sent_at is not None and self.idle_since is not None
            and now - max(self.stop_sent_at, self.idle_since) >= PEER_CLOSE_GRACE_SECONDS
            and self.idle_without_tracks()
            and (not status["started"] or status["media_ended"])
        )
        return self.confirmed


def prepare_camera(*, cloud=False, alternate=False, long_running=False, reduced=False):
    constraints = camera_constraints(reduced=reduced)
    cache = turnix_cache() if setting("PL_TURN_PROVIDER") == "turnix" else None
    config = rtc_configuration(cloud=cloud, long_running=long_running)
    if alternate:
        config = alternate_relay_configuration(config)
        logger.info("Browser camera using an alternate configured TCP/TLS TURN route")
    return BrowserTransport(config, alternate=alternate, cache=cache, media_constraints=constraints)


def completion(status, transport, *, institutional=False, can_reset_setup=False):
    if status["ended"]:
        st.subheader("Examination completed" if status["started"] else "Examination did not start")
    else:
        st.subheader("Ending examination")
    if transport.confirmed:
        st.success("Camera stopped · WebRTC session closed")
    elif can_reset_setup:
        st.info("Check browser camera permissions and device availability before starting a new trial.")
    elif transport.stop_sent_at is not None and time.monotonic() - transport.stop_sent_at > 8:
        st.warning("Camera shutdown is unconfirmed. If the camera indicator remains on, "
                   "close this browser tab after downloading the report.")
    else:
        st.info("Stopping camera and releasing monitoring resources…")
    if status["error"]:
        st.error(status["error"])
    if status["end_reason"]:
        st.write(f"Completion reason — {status['end_reason']}")
    if not status["started"] and status["end_reason"] in (
            "Camera permission or connection timed out", "Camera disconnected before the first frame"):
        st.info("Allow camera access in your browser’s site settings and check that a camera is connected "
                "and available. If permission was granted but the preview stayed blank, check your network "
                "or ask the deployment operator to check the camera relay.")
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


def render(*, cloud=False, source_revision=None):
    from cloud_models import ModelUnavailable
    from video_processor import ExamVideoProcessor, MonitoringStartupError, TrialBusyError

    brand()
    st.header("Browser webcam trial")
    st.write("Synthetic Candidate · Browser test workspace")
    st.caption("This trial analyzes your live camera separately from dashboard simulations. Download its report here.")
    if st.context.is_embedded:
        st.info("Open the webcam trial directly in a browser tab to grant camera access.")
        return
    processor = st.session_state.get("browser_processor")
    if processor is None:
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
        consent = st.checkbox("I consent to live webcam processing for this synthetic trial.")
        minutes = st.number_input("Examination duration (minutes)", min_value=1, max_value=10, value=3)
        alternate_relay = cloud and st.checkbox("Try alternate TCP/TLS camera relay",
                                               help="Use another configured route if the normal connection timed out. Uses the existing relay credential.")
        reduced = cloud and st.checkbox("Lower camera bandwidth (480 × 360)",
                                        help="Try this on unstable networks before starting. It keeps the selected relay route and may reduce detail in the image.")
        if st.button("Start browser examination", type="primary", disabled=not consent):
            try:
                transport = prepare_camera(cloud=cloud, alternate=alternate_relay, reduced=reduced)
                logger.info("Browser camera ICE configuration: TURN configured=%s", has_turn(transport.config["iceServers"]))
                with st.spinner("Preparing monitoring models…"):
                    st.session_state.browser_processor = ExamVideoProcessor(
                        ROOT, consent=consent, minutes=int(minutes), cloud=cloud, reconnect=True,
                        source_revision=source_revision)
                    st.session_state.browser_transport = transport
            except (ValueError, ModelUnavailable, MonitoringStartupError, TrialBusyError) as error:
                st.error(str(error))
                return
            st.rerun()
        if cloud and st.button("Check TURN relay from server", disabled=setting("PL_TURN_PROVIDER") == "turnix" and not consent,
                               help="Tests the selected camera network route without opening your camera."):
            from .relay_diagnostics import check_relay

            try:
                config = rtc_configuration(cloud=True)
                if alternate_relay:
                    config = alternate_relay_configuration(config)
                with st.spinner("Checking relay allocation…"):
                    successful, message = check_relay(config)
            except ValueError as error:
                st.error(str(error))
            else:
                logger.info("TURN relay diagnostic: %s", message)
                (st.success if successful else st.warning)(message)
        return

    def reset():
        del st.session_state.browser_processor
        transport = st.session_state.pop("browser_transport")
        if transport.cache:
            transport.cache.discard()

    render_active(processor, st.session_state.browser_transport, reset, remote=cloud)


def render_active(processor, transport, reset, *, institutional=False, remote=False):
    from streamlit_webrtc import WebRtcMode, webrtc_streamer

    reset_label = "Return to my examinations" if institutional else "New browser trial"
    status = processor.status()
    refresh_for_retry = not status["stopping"] and transport.retry_settled()
    lease = transport.cache.lease if transport.cache else None
    if transport.cache and not status["stopping"] and (
            refresh_for_retry or ((transport.context is None or transport.idle_without_tracks())
                                  and (lease is None or lease.needs_refresh()))):
        try:
            transport.refresh()
            if refresh_for_retry:
                transport.media_constraints = camera_constraints(reduced=True)
        except ValueError as error:
            transport.retry_error = str(error)
            processor.request_stop("Camera relay credentials unavailable", interrupted=True)
        finally:
            if refresh_for_retry:
                transport.retry_at = None
                transport.retry_ready = transport.retry_error is None
                if transport.retry_ready:
                    transport.context = None
                    transport.idle_since = None

    if not institutional:
        st.caption("Camera network configuration: " + ("TURN relay configured" if has_turn(transport.config["iceServers"])
                   else "Direct connection / STUN only") + ". The selected connection path depends on the network.")

    def retry_report(status):
        if institutional and status["storage_pending"] and st.button("Retry saving report", type="primary"):
            from services.institution_db import StorageUnavailable

            try:
                processor.retry_storage()
            except (StorageUnavailable, PermissionError, ValueError):
                st.error("The report could not be saved. Contact your administrator if this persists.")
            else:
                st.rerun()

    if transport.confirmed:
        status = processor.status()
        if transport.retry_error:
            st.error(transport.retry_error)
        completion(status, transport, institutional=institutional)
        retry_report(status)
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
            if transport.retry_error:
                st.error(transport.retry_error)
            if status["stopping"]:
                can_reset_setup = transport.can_reset_setup(status)
                completion(status, transport, institutional=institutional, can_reset_setup=can_reset_setup)
                retry_report(status)
                if st.button(reset_label, disabled=not transport.can_return(status) or
                             (institutional and status["storage_pending"])):
                    reset()
                    st.rerun()
            else:
                timer, calibrate, stop = st.columns([1, 1, 1])
                remaining = status["remaining"]
                if remaining is None:
                    timer.metric("Remaining", "Waiting")
                else:
                    minutes, seconds = divmod(remaining, 60)
                    timer.metric("Remaining (paused)" if status["calibration_active"] else "Remaining",
                                 f"{minutes:02d}:{seconds:02d}")
                    if institutional:
                        elapsed_minutes, elapsed_seconds = divmod(status["elapsed"], 60)
                        timer.caption(f"Elapsed {elapsed_minutes:02d}:{elapsed_seconds:02d}")
                if calibrate.button("Calibrate", width="stretch",
                                    disabled=not status["can_calibrate"] or status["calibration_pending"]):
                    processor.request_calibration()
                if institutional and status["started"]:
                    if stop.button("Stop Examination", width="stretch"):
                        transport.stop_confirmation = True
                    if transport.stop_confirmation:
                        st.warning("End this examination and submit the report for review?")
                        submit, cancel = st.columns(2)
                        if submit.button("End and submit", type="primary"):
                            processor.request_stop()
                        if cancel.button("Keep monitoring"):
                            transport.stop_confirmation = False
                            st.rerun(scope="fragment")
                elif stop.button("Stop Examination", type="primary", width="stretch"):
                    processor.request_stop()
                if transport.retry_at is not None:
                    st.info("Closing the camera connection and preparing another route…")
                elif transport.retry_ready and (status["reconnecting"] or not status["started"]):
                    st.info("Camera route prepared with lower video resolution. Select Start camera in the video area.")
                elif (transport.cache and not transport.retry_used
                      and (status["reconnecting"] or status["input_stalled"] or
                           not status["received_frames"] and status["recovery_seconds"] <= 33)):
                    st.warning("Camera input is delayed. You can try another camera connection.")
                    if st.button("Retry camera connection"):
                        transport.request_retry(processor)
                        st.rerun()
                elif status["reconnecting"] and transport.idle_without_tracks():
                    st.warning(f"Camera disconnected. Select Start camera to retry within the current examination "
                               f"({status['recovery_seconds']}s left).")
                if not status["started"]:
                    if transport.context and (transport.context.state.signalling or transport.context.state.playing):
                        st.info(f"Connecting camera. Waiting for the first valid frame "
                                f"({status['recovery_seconds']}s left). The exam timer has not started.")
                    else:
                        st.info("Select Start camera in the video area and allow camera access when prompted.")
                        st.caption("If access is blocked, allow the camera in your browser’s site settings. "
                                   "If the camera is busy, close other apps or tabs that use it, then select Start camera again.")
                    if remote and not has_turn(transport.config["iceServers"]):
                        st.caption("Some remote networks require a TURN camera relay. Contact the deployment "
                                   "operator if the preview does not connect.")
                elif status["reconnecting"] or status["input_stalled"]:
                    st.warning(f"Camera frames stopped arriving. Waiting for the connection to recover "
                               f"({status['recovery_seconds']}s left)." +
                               (" The examination timer continues." if processor.reconnect else ""))
                elif status["frame_stalled"]:
                    st.warning("Camera frames are arriving. Analysis is catching up on the latest frame.")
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
                if status["started"] and not (status["reconnecting"] or status["frame_stalled"]):
                    fps = status["processed_fps"]
                    st.caption("Camera connected · Monitoring" + (f" · {fps:.1f} processed FPS" if fps is not None else ""))
                st.html(f'<span data-camera-input="{"flowing" if status["received_frames"] and not status["input_stalled"] else "waiting"}" hidden></span>')
                with st.expander("Camera diagnostics"):
                    st.html('<p data-camera-permission>Camera permission status is unavailable.</p>')
                    incoming = status["incoming_fps"]
                    processed = status["processed_fps"]
                    if incoming is not None:
                        st.text(f"Incoming average {incoming:.1f} FPS · Processed average {processed or 0:.1f} FPS")
                    if status["phone_latency_ms"] is not None:
                        st.text(f"Mean phone inference {status['phone_latency_ms']:.1f} ms")
                    st.text(f"Input gaps {status['input_gaps']} · {status['gap_seconds']:.1f} seconds")
                    st.text(f"Processing gaps {status['processing_gap_count']} · {status['processing_gap_s']:.1f} seconds")
                    st.html('<p data-preview-diagnostics>Waiting for browser playback diagnostics.</p>')
                    st.text("First frame decoded" if status["started"] else "Waiting for first decoded frame")
                    st.text("Camera route retry used" if transport.retry_used else "Camera route retry available"
                            if transport.cache else "Browser camera restart available while recovering")
        status = processor.status()
        if not initial_render and (transport.shutdown_confirmed(status) or transport.retry_settled()
                                   or status["stopping"] and transport.stop_sent_at is None):
            st.rerun()

    controls()
    initial_render = False
    status = processor.status()
    if status["stopping"]:
        transport.request_shutdown()
    retry_peer = transport.retry_ready

    def receive_frame(frame):
        if transport.retry_at is not None or retry_peer != transport.retry_ready:
            return processor.waiting_preview
        return processor.offer_frame(frame)

    try:
        with st.container(key="annotated-camera"):
            st.html(ROOT / "dashboard_ui" / "preview_watchdog.html", unsafe_allow_javascript=True)
            context = webrtc_streamer(
                key="browser-camera-" + processor.key + ("-retry" if retry_peer else ""),
                mode=WebRtcMode.SENDRECV,
                rtc_configuration=transport.config,
                media_stream_constraints=transport.media_constraints,
                # The native Start action initiates a single getUserMedia request.
                desired_playing_state=False if status["stopping"] or transport.retry_at is not None else None,
                video_frame_callback=receive_frame,
                on_video_ended=lambda: processor.on_ended() if retry_peer == transport.retry_ready else None,
                on_change=lambda: transport.on_change(processor) if retry_peer == transport.retry_ready else None,
                async_processing=False,
                sendback_audio=False,
                video_html_attrs={"autoPlay": True, "muted": True, "playsInline": True, "controls": False,
                                  "style": {"width": "100%", "height": "auto", "aspectRatio": "7 / 3",
                                            "objectFit": "contain", "display": "block"}},
                media_toggle_controls=False,
                translations={"start": "Start camera", "stop": "Stop camera"},
            )
    except Exception as error:
        logger.warning("Browser WebRTC connection failed (%s)", type(error).__name__)
        if transport.cache and not transport.retry_used and not status["stopping"]:
            processor.connection_lost()
            st.warning("WebRTC signalling failed. Use Retry camera connection to prepare a fresh route.")
            return
        processor.request_stop("WebRTC connection error", interrupted=True)
        st.error("The WebRTC connection failed. Attempting to stop the camera.")
        return
    transport.observe(context)
    if transport.shutdown_confirmed(processor.status()):
        st.rerun()
