"""Turnix provisioning, Streamlit session caching and camera recovery regressions."""

from datetime import datetime, timezone
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from dashboard_ui import browser_monitor, turnix


TOKEN = "test-provider-token"
URLS = ["turn:eu-central.turnix.test:3478?transport=udp",
        "turn:eu-central.turnix.test:3478?transport=tcp",
        "turns:eu-central.turnix.test:443?transport=udp",
        "turns:eu-central.turnix.test:443?transport=tcp"]


def response(*, status=200, seconds=3600, headers=None, payload=None, username="trial-user"):
    if payload is None:
        payload = {
            "iceServers": [{"urls": "stun:stun.turnix.test:3478"},
                           {"urls": URLS, "username": username, "credential": "temporary-password"}],
            "expiresAt": datetime.fromtimestamp(time.time() + seconds, timezone.utc).isoformat(),
            "unexpected": TOKEN,
        }
    return Mock(status_code=status, headers=headers or {}, json=Mock(return_value=payload))


class TurnixTests(TestCase):
    def test_request_caches_per_session_and_refreshes_at_margin(self):
        cache = turnix.CredentialCache()
        with patch.object(turnix.requests, "post", side_effect=[response(), response(username="new-user"), response()]) as post:
            first = cache.get(TOKEN)
            post.assert_called_once_with(turnix.ENDPOINT, headers={"Authorization": f"Bearer {TOKEN}",
                                         "Content-Type": "application/json"}, json={"ttl": 3600},
                                         timeout=(3.05, 5), allow_redirects=False)
            self.assertIs(cache.get(TOKEN), first)
            self.assertEqual(first.servers[1]["urls"], URLS)
            self.assertNotIn(TOKEN, repr(first.servers))
            first.expires_at = time.time() + 59
            self.assertEqual(cache.get(TOKEN).servers[1]["username"], "new-user")
            self.assertIsNot(turnix.CredentialCache().get(TOKEN), cache.lease)
            self.assertEqual(post.call_count, 3)

    def test_explicit_turnix_ignores_metered_and_preserves_all_browser_routes(self):
        from aiortc.rtcicetransport import connection_kwargs
        from streamlit_webrtc.config import compile_ice_servers

        settings = {"PL_TURN_PROVIDER": "turnix", "TURNIX_API_TOKEN": TOKEN,
                    "PL_WEBRTC_ICE_SERVERS": "legacy static override"}
        with patch.object(browser_monitor, "setting", side_effect=settings.get), \
                patch.object(browser_monitor, "turnix_cache", return_value=turnix.CredentialCache()), \
                patch.object(turnix.requests, "post", return_value=response()):
            config = browser_monitor.rtc_configuration(cloud=True)
        self.assertEqual(set(config), {"iceServers"})
        self.assertEqual(config["iceServers"][1]["urls"], URLS)
        self.assertNotIn(TOKEN, repr(config))
        primary = connection_kwargs(compile_ice_servers(config["iceServers"]))
        self.assertEqual(primary["turn_transport"], "udp")
        alternate = browser_monitor.alternate_relay_configuration(config)
        fallback = connection_kwargs(compile_ice_servers(alternate["iceServers"]))
        self.assertEqual(fallback["turn_transport"], "tcp")
        self.assertTrue(fallback["turn_ssl"])
        self.assertEqual(fallback["turn_server"][1], 443)

    def test_missing_token_and_invalid_or_expired_response(self):
        bad_payloads = [response(seconds=-1), response(seconds=30), response(payload={}),
                        response(username=TOKEN), response(payload={"expiresAt": "tomorrow", "iceServers": []})]
        bad_url = response()
        bad_url.json.return_value["iceServers"][1]["urls"] = ["turn:bad.test:3478?transport=http"]
        bad_payloads.append(bad_url)
        with patch.object(turnix.requests, "post", side_effect=bad_payloads) as post:
            with self.assertRaisesRegex(turnix.TurnixError, "Set TURNIX_API_TOKEN"):
                turnix.CredentialCache().get("  ")
            post.assert_not_called()
            for invalid in bad_payloads:
                with self.subTest(response=bad_payloads.index(invalid)):
                    with self.assertRaisesRegex(turnix.TurnixError, "invalid or expired") as error:
                        turnix.CredentialCache().get(TOKEN)
                    self.assertNotIn(TOKEN, str(error.exception))

    def test_failure_messages_do_not_reveal_provider_response_or_token(self):
        failures = [(response(status=401), "denied"), (response(status=403), "denied"),
                    (response(status=429, payload={"error": "Usage limit exceeded", "message": TOKEN}), "quota"),
                    (response(status=429, headers={"Retry-After": "120"}, payload={"error": TOKEN}), "rate limiting"),
                    (response(status=503), "temporarily unavailable"), (response(status=307), "rejected"),
                    (requests.Timeout(TOKEN), "did not respond"), (requests.ConnectionError(TOKEN), "could not be reached")]
        for result, message in failures:
            with self.subTest(message=message), patch.object(turnix.requests, "post", side_effect=[result]) as post:
                cache = turnix.CredentialCache()
                for _ in range(2):
                    with self.assertRaisesRegex(turnix.TurnixError, message) as error:
                        cache.get(TOKEN)
                    self.assertNotIn(TOKEN, str(error.exception))
                post.assert_called_once()

    def test_retry_after_expires_without_sleeping(self):
        with patch.object(turnix.requests, "post", side_effect=[
                response(status=429, headers={"Retry-After": "120"}, payload={"error": "Rate limited"}), response()]) as post, \
                patch.object(turnix.time, "monotonic", side_effect=[0, 119, 120]):
            cache = turnix.CredentialCache()
            for _ in range(2):
                with self.assertRaisesRegex(turnix.TurnixError, "rate limiting"):
                    cache.get(TOKEN)
            self.assertEqual(cache.get(TOKEN).servers[1]["username"], "trial-user")
            self.assertEqual(post.call_count, 2)

    def test_streamlit_reruns_reuse_lease_and_a_new_session_fetches_its_own(self):
        from streamlit.testing.v1 import AppTest

        script = """
import streamlit as st
from dashboard_ui.browser_monitor import rtc_configuration

config = rtc_configuration(cloud=True)
st.write(len(config['iceServers']))
"""
        settings = {"PL_TURN_PROVIDER": "turnix", "TURNIX_API_TOKEN": TOKEN}
        with patch.object(browser_monitor, "setting", side_effect=settings.get), \
                patch.object(turnix.requests, "post", side_effect=[response(), response()]) as post:
            app = AppTest.from_string(script).run().run()
            other = AppTest.from_string(script).run()
        self.assertFalse(app.exception)
        self.assertFalse(other.exception)
        self.assertEqual(post.call_count, 2)
        self.assertNotIn(TOKEN, repr(app.markdown))

    def test_retry_waits_for_tracks_and_reuses_lease_until_refresh_margin(self):
        processor = Mock()
        processor.allow_camera_retry.return_value = True
        cache = turnix.CredentialCache()
        transport = browser_monitor.BrowserTransport(cache=cache)
        context = SimpleNamespace(state=SimpleNamespace(playing=True, signalling=False),
                                  input_video_track=object(), output_video_track=object())
        transport.observe(context)
        with patch.object(browser_monitor, "setting", return_value=TOKEN), \
                patch.object(turnix.requests, "post", side_effect=[response(), response(username="fresh-user")]) as post:
            transport.refresh()
            transport.request_retry(processor)
            transport.request_retry(processor)
            processor.allow_camera_retry.assert_called_once()
            self.assertFalse(transport.retry_settled(now=transport.retry_at + 5))
            context.state.playing = False
            context.input_video_track = context.output_video_track = None
            transport.observe(context)
            self.assertFalse(transport.retry_settled(now=transport.idle_since))
            self.assertTrue(transport.retry_settled(now=transport.idle_since + 2))
            post.assert_called_once()
            lease = cache.lease
            transport.refresh()
            self.assertIs(cache.lease, lease)
            post.assert_called_once()
            lease.expires_at = 0
            transport.refresh()
        self.assertEqual(transport.config["iceServers"][0]["username"], "fresh-user")
        self.assertEqual(transport.config["iceServers"][0]["urls"], URLS[-1])
        self.assertEqual(post.call_count, 2)

    def test_camera_bandwidth_constraints_disable_audio_and_validate_settings(self):
        with patch.object(browser_monitor, "setting", return_value=None):
            default = browser_monitor.camera_constraints()
            fallback = browser_monitor.camera_constraints(reduced=True)
        self.assertEqual(fallback["video"]["width"], {"ideal": 480, "max": 480})
        self.assertEqual(fallback["video"]["height"], {"ideal": 360, "max": 360})
        self.assertFalse(fallback["audio"])
        self.assertEqual(default["video"]["frameRate"], {"ideal": 12, "max": 15})
        self.assertFalse(default["audio"])
        with patch.object(browser_monitor, "setting", side_effect={"PL_WEBRTC_FPS": "10"}.get):
            self.assertEqual(browser_monitor.camera_constraints()["video"]["frameRate"], {"ideal": 10, "max": 10})
        with patch.object(browser_monitor, "setting", side_effect={"PL_WEBRTC_FPS": "60"}.get):
            with self.assertRaisesRegex(ValueError, "PL_WEBRTC_FPS"):
                browser_monitor.camera_constraints()

    def test_reduced_capture_keeps_the_selected_ice_route(self):
        config = {"iceServers": []}
        with patch.object(browser_monitor, "setting", return_value=None), \
                patch.object(browser_monitor, "rtc_configuration", return_value=config):
            transport = browser_monitor.prepare_camera(cloud=True, reduced=True)
        self.assertIs(transport.config, config)
        self.assertEqual(transport.media_constraints["video"]["width"]["max"], 480)
        self.assertEqual(transport.media_constraints["video"]["height"]["max"], 360)
        self.assertFalse(transport.media_constraints["audio"])


if __name__ == "__main__":
    # Loopback integration fixture. The browser still uses real WebRTC and the
    # real monitoring pipeline, with host ICE candidates on the local machine.
    import os
    import sys
    from itertools import count
    from streamlit.web import cli

    serial = count(1)
    real_post = requests.post

    def mock_turnix(url, *args, **kwargs):
        if url != turnix.ENDPOINT:
            return real_post(url, *args, **kwargs)
        issued = response(username=f"mock-turnix-{next(serial)}")
        issued.json.return_value["iceServers"] = [{
            "urls": ["turn:127.0.0.1:9?transport=udp", "turns:127.0.0.1:9?transport=tcp"],
            "username": issued.json.return_value["iceServers"][1]["username"],
            "credential": "temporary-test-password",
        }]
        return issued

    os.environ.update(PL_TURN_PROVIDER="turnix", TURNIX_API_TOKEN=TOKEN)
    with patch.object(turnix.requests, "post", side_effect=mock_turnix):
        sys.argv[1:1] = ["run", "cloud/app.py", "--server.address=127.0.0.1", "--server.headless=true"]
        cli.main()
