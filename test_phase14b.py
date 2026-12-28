"""Synthetic detection, model provisioning and cloud configuration regressions."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import Request

import numpy as np

import cloud_models
from dashboard_ui import browser_monitor
from phone_detection import PhoneDetector
from test_phone_v4 import prediction
from video_processor import _startup_error_detail


class PhoneRetryTests(unittest.TestCase):
    def detector(self, browser):
        with patch("phone_detection.YOLO"):
            detector = PhoneDetector("n", 416, higher=640, prompt_retry=browser)
        self.addCleanup(detector.close)
        return detector

    def test_browser_fallback_retry_confirms_on_next_independent_frame(self):
        detector = self.detector(True)
        frame = np.zeros((100, 200, 3), np.uint8)
        detector.model.side_effect = [prediction(), prediction(.72),
                                      prediction(), prediction(.85), prediction(),
                                      prediction(.89)]
        first, _ = detector._infer(frame, 18, None)
        detector._observe(first, 10, "first")
        self.assertFalse(detector.events)
        second, _ = detector._infer(frame, 19, detector._anchor)
        detector._observe(second, 10.35, "second")
        self.assertEqual(len(detector.events), 1)
        self.assertEqual(detector.first_hits, [10])
        self.assertEqual(detector.events[0]["confidence"], .85)
        self.assertFalse(detector._infer(frame, 20, detector._anchor)[0])
        self.assertEqual(detector.model.call_count, 5)
        fourth, _ = detector._infer(frame, 21, detector._anchor)
        detector._observe(fourth, 10.95, "fourth")
        self.assertEqual(len(detector.events), 1)
        self.assertEqual(detector.event_spans[0][1], 10.95)
        self.assertEqual((detector.conf_threshold, detector.confirm_threshold), (.15, .35))

    def test_local_schedule_and_weak_fallback_unchanged(self):
        frame = np.zeros((100, 200, 3), np.uint8)
        for browser, score in ((False, .85), (True, .25)):
            detector = self.detector(browser)
            detector.model.side_effect = [prediction(), prediction(score), prediction()]
            first, _ = detector._infer(frame, 18, None)
            detector._observe(first, 1, "first")
            second, _ = detector._infer(frame, 19, detector._anchor)
            self.assertFalse(second)
            self.assertEqual(detector.model.call_count, 3)
            self.assertFalse(detector.events)

    def test_browser_schedule_uses_frame_clock(self):
        detector = self.detector(True)
        detector._infer = lambda *args: ([], 5)
        frame = np.zeros((80, 120, 3), np.uint8)
        with patch("phone_detection.time.monotonic", return_value=101):
            detector.detect_phone(frame, frame_stamp=100.9)
        detector._job.result(timeout=2)
        with patch("phone_detection.time.monotonic", return_value=101.4):
            detector.detect_phone(frame, frame_stamp=101.1)
            self.assertIsNone(detector._job)
            self.assertEqual(detector._cycle, 1)
            detector.detect_phone(frame, frame_stamp=101.25)
            self.assertEqual(detector._cycle, 2)


class ProvisioningTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.payload = b"synthetic model bytes"
        manifest = {"models/test.task": ("https://example.invalid/model", len(self.payload),
                                         hashlib.sha256(self.payload).hexdigest())}
        patcher = patch.object(cloud_models, "MODELS", manifest)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_verified_download_and_cache_reuse(self):
        with patch("cloud_models.urlopen", return_value=io.BytesIO(self.payload)) as download:
            cloud_models.ensure_models(self.root)
            cloud_models.ensure_models(self.root)
        download.assert_called_once()
        self.assertEqual((self.root / "models/test.task").read_bytes(), self.payload)
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_concurrent_startups_publish_one_verified_download(self):
        with patch("cloud_models.urlopen", return_value=io.BytesIO(self.payload)) as download:
            with ThreadPoolExecutor(max_workers=4) as pool:
                jobs = [pool.submit(cloud_models.ensure_models, self.root) for _ in range(4)]
                for job in jobs:
                    job.result(timeout=3)
        download.assert_called_once()
        self.assertEqual((self.root / "models/test.task").read_bytes(), self.payload)
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_transient_model_transport_failure_gets_one_retry(self):
        with patch("cloud_models.urlopen", side_effect=[TimeoutError(), io.BytesIO(self.payload)]) as download:
            cloud_models.ensure_models(self.root)
        self.assertEqual(download.call_count, 2)
        self.assertEqual((self.root / "models/test.task").read_bytes(), self.payload)

    def test_download_refuses_redirect_to_cleartext(self):
        request = Request("https://example.invalid/model")
        with self.assertRaisesRegex(cloud_models.ModelUnavailable, "HTTPS"):
            cloud_models.HTTPSRedirects().redirect_request(
                request, None, 302, "Found", {}, "http://example.invalid/model")

    def test_bad_download_and_network_failure_leave_no_artifact(self):
        for response in (io.BytesIO(b"x" * len(self.payload)), io.BytesIO(self.payload + b"x")):
            with patch("cloud_models.urlopen", return_value=response):
                with self.assertRaises(cloud_models.ModelUnavailable):
                    cloud_models.ensure_models(self.root)
            self.assertFalse(list(self.root.rglob("*.part")))
            self.assertFalse((self.root / "models/test.task").exists())
        with patch("cloud_models.urlopen", side_effect=OSError("synthetic network failure")):
            with self.assertRaisesRegex(cloud_models.ModelUnavailable, "unavailable"):
                cloud_models.ensure_models(self.root)
        self.assertFalse(list(self.root.rglob("*.part")))

    def test_existing_unverified_file_is_not_replaced(self):
        path = self.root / "models/test.task"
        path.parent.mkdir()
        path.write_bytes(b"unverified")
        with patch("cloud_models.urlopen") as download:
            with self.assertRaisesRegex(cloud_models.ModelUnavailable, "integrity"):
                cloud_models.ensure_models(self.root)
        download.assert_not_called()
        self.assertEqual(path.read_bytes(), b"unverified")

    def test_mirror_is_verified_after_primary_download_fails(self):
        mirror = "https://mirror.example.invalid/model"
        with patch.dict(cloud_models.MIRRORS, {"models/test.task": (mirror,)}), \
                patch("cloud_models.urlopen", side_effect=[
                    OSError("proxy-secret"), io.BytesIO(self.payload),
                ]) as download, self.assertLogs("cloud_models") as logs:
            cloud_models.ensure_models(self.root)
        self.assertEqual(download.call_args.args[0].full_url, mirror)
        self.assertEqual((self.root / "models/test.task").read_bytes(), self.payload)
        self.assertFalse(list(self.root.rglob("*.part")))
        self.assertNotIn("proxy-secret", "\n".join(logs.output))


class CloudConfigurationTests(unittest.TestCase):
    def test_cloud_phone_interval_is_bounded(self):
        with patch.dict(os.environ, PL_CLOUD_PHONE_INTERVAL_SECONDS="0.8"):
            self.assertEqual(cloud_models.phone_interval(), 0.8)
        for invalid in ("nan", "inf", "0.01", "20", "string"):
            with patch.dict(os.environ, PL_CLOUD_PHONE_INTERVAL_SECONDS=invalid):
                with self.assertRaisesRegex(ValueError, "0.3 and 2"):
                    cloud_models.phone_interval()

    def test_linux_loader_diagnostics_keep_identifiers_and_omit_private_paths(self):
        private = "/private-user/token-123"
        examples = {
            f"{private}/libGLESv2.so.2: cannot open shared object file: No such file or directory":
                "OSError: libGLESv2.so.2: cannot open shared object file: No such file or directory",
            f"{private}/libstdc++.so.6: version `GLIBCXX_3.4.30' not found (required by {private}/runtime.so)":
                "OSError: version 'GLIBCXX_3.4.30' not found",
            f"{private}/runtime.so: undefined symbol: EGL_test_symbol, version GLIBC_2.34":
                "OSError: undefined symbol: EGL_test_symbol, version GLIBC_2.34",
            f"Network unreachable at https://example.invalid/{private}": "OSError",
        }
        for raw, expected in examples.items():
            with self.subTest(expected=expected):
                self.assertEqual(_startup_error_detail(OSError(raw)), expected)

    def test_loopback_cloud_and_explicit_ice(self):
        with patch.object(browser_monitor, "setting", return_value=None):
            self.assertEqual(browser_monitor.rtc_configuration(), {"iceServers": []})
            self.assertTrue(browser_monitor.rtc_configuration(cloud=True)["iceServers"])
        raw = '[{"urls":["stun:stun.example.org:3478","turn:turn.example.org:3478"],"username":"trial","credential":"short-lived"}]'
        with patch.object(browser_monitor, "setting", side_effect={"PL_WEBRTC_ICE_SERVERS": raw}.get):
            self.assertEqual(browser_monitor.rtc_configuration()["iceServers"][0]["username"], "trial")

    def test_provider_and_invalid_configuration(self):
        settings = {"PL_WEBRTC_ICE_SERVERS": "", "CLOUDFLARE_TURN_KEY_ID": "fake-id",
                    "CLOUDFLARE_TURN_KEY_API_TOKEN": "fake-token"}
        first = [{"urls": "turn:relay.example.org:3478", "username": "first", "credential": "first-credential"}]
        next_trial = [dict(first[0], username="second", credential="second-credential")]
        with patch.object(browser_monitor, "setting", side_effect=settings.get), \
                patch("streamlit_webrtc.get_cloudflare_ice_servers",
                      side_effect=[first, next_trial, ValueError("private detail"),
                                   [{"urls": "stun:relay.example.org"}]]) as provider:
            self.assertEqual(browser_monitor.rtc_configuration(cloud=True), {"iceServers": first})
            self.assertEqual(browser_monitor.rtc_configuration(cloud=True), {"iceServers": next_trial})
            for _ in range(2):
                with self.assertLogs(browser_monitor.__name__, level="WARNING") as logs, \
                        self.assertRaisesRegex(ValueError, "camera relay is unavailable") as error:
                    browser_monitor.rtc_configuration(cloud=True)
                self.assertNotIn("private detail", str(error.exception) + str(logs.output))
            self.assertEqual(provider.call_args.args, ("fake-id", "fake-token"))
            with patch.dict(settings, PL_WEBRTC_ICE_SERVERS="[]"):
                provider.reset_mock()
                with self.assertRaisesRegex(ValueError, "disables the configured TURN relay"):
                    browser_monitor.rtc_configuration(cloud=True)
                self.assertEqual(browser_monitor.rtc_configuration(), {"iceServers": []})
                provider.assert_not_called()
        for raw in ('not-json-secret', '{"urls":"stun:example.org"}', '[{"urls":"https://example.org"}]',
                    '[{"urls":"turn:relay.example.org:3478"}]'):
            with patch.object(browser_monitor, "setting", return_value=raw):
                with self.assertRaises(ValueError) as error:
                    browser_monitor.rtc_configuration(cloud=True)
                self.assertNotIn(raw, str(error.exception))

        for key, token in (("trial-id", None), (None, "trial-token"), ("", "")):
            with self.subTest(configured=(key is not None, token is not None)), \
                    patch.object(browser_monitor, "setting", side_effect={
                        "CLOUDFLARE_TURN_KEY_ID": key, "CLOUDFLARE_TURN_KEY_API_TOKEN": token,
                    }.get), self.assertRaisesRegex(ValueError, "Configure both"):
                browser_monitor.rtc_configuration(cloud=True)

    def test_metered_uses_server_side_lookup_and_preserves_udp_port_80(self):
        from aiortc.rtcicetransport import connection_kwargs
        from streamlit_webrtc.config import compile_rtc_configuration

        settings = {"METERED_TURN_DOMAIN": "fixture.metered.live",
                    "METERED_TURN_CREDENTIAL_API_KEY": "fixture-lookup-key"}
        servers = [{"urls": ["turn:relay.example.test:80", "turns:relay.example.test:443?transport=tcp"],
                    "username": "trial", "credential": "temporary-password"}]
        with patch.object(browser_monitor, "setting", side_effect=settings.get), patch("requests.get") as get:
            get.return_value.status_code = 200
            get.return_value.json.return_value = servers
            config = browser_monitor.rtc_configuration(cloud=True)
            self.assertEqual(config, {"iceServers": servers})
            self.assertEqual(get.call_args.kwargs["params"], {"apiKey": "fixture-lookup-key"})
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertNotIn("fixture-lookup-key", str(config))
            relay = connection_kwargs(compile_rtc_configuration(config).iceServers)
            self.assertEqual(relay["turn_server"], ("relay.example.test", 80))
            get.return_value.status_code = 401
            with self.assertRaisesRegex(ValueError, "relay is unavailable"):
                browser_monitor.rtc_configuration(cloud=True)
            with patch.dict(settings, METERED_TURN_DOMAIN="fixture.metered.live.example.test"):
                get.reset_mock()
                with self.assertRaisesRegex(ValueError, "Metered app domain"):
                    browser_monitor.rtc_configuration(cloud=True)
                get.assert_not_called()
            with patch.dict(settings, PL_WEBRTC_ICE_SERVERS="[]", PL_TURN_PROVIDER="metered"):
                with self.assertRaisesRegex(ValueError, "Remove PL_WEBRTC_ICE_SERVERS"):
                    browser_monitor.rtc_configuration(cloud=True)

    def test_cloudflare_issuance_and_aiortc_relay_selection(self):
        from aiortc.rtcicetransport import connection_kwargs
        from streamlit_webrtc import get_cloudflare_ice_servers

        from streamlit_webrtc.config import compile_rtc_configuration
        from streamlit_webrtc.credentials import CLOUDFLARE_CRED_CACHE_TTL, CLOUDFLARE_CRED_TTL

        tls = "turns:turn.cloudflare.com:443?transport=tcp"
        udp = "turn:turn.cloudflare.com:3478?transport=udp"
        stun = "stun:stun.cloudflare.com:3478"
        ice = [{"urls": [stun]}, {"urls": [udp, tls], "username": "trial-user", "credential": "trial-password"}]
        settings = {"CLOUDFLARE_TURN_KEY_ID": "synthetic-test-id", "CLOUDFLARE_TURN_KEY_API_TOKEN": "synthetic-token"}
        get_cloudflare_ice_servers.clear()
        self.addCleanup(get_cloudflare_ice_servers.clear)
        with patch.object(browser_monitor, "setting", side_effect=settings.get), \
                patch("streamlit_webrtc.credentials.urllib.request.urlopen") as open_request:
            response = open_request.return_value.__enter__.return_value
            response.status = 201
            response.read.return_value = json.dumps({"iceServers": ice}).encode()
            config = browser_monitor.rtc_configuration(cloud=True)
        request = open_request.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://rtc.live.cloudflare.com/v1/turn/keys/"
                                           "synthetic-test-id/credentials/generate-ice-servers")
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-token")
        self.assertEqual(json.loads(request.data), {"ttl": CLOUDFLARE_CRED_TTL})
        self.assertGreater(CLOUDFLARE_CRED_TTL - CLOUDFLARE_CRED_CACHE_TTL, 10 * 60)
        self.assertEqual(config["iceServers"][0]["urls"], [tls, udp])
        self.assertEqual(config["iceServers"][1]["urls"], [stun])
        self.assertNotIn("synthetic-token", json.dumps(config))
        server = connection_kwargs(compile_rtc_configuration(config).iceServers)
        self.assertEqual(server["turn_server"], ("turn.cloudflare.com", 443))
        self.assertEqual(server["turn_transport"], "tcp")
        self.assertTrue(server["turn_ssl"])

    def test_cloud_entrypoint_is_synthetic_even_with_local_flag(self):
        from streamlit.testing.v1 import AppTest
        from dashboard_ui.theme import ROOT
        with patch.dict(os.environ, PL_LOCAL="1", PL_WEBRTC_ICE_SERVERS="[]"), \
                patch("services.portal.workspace", side_effect=AssertionError("Institutional access")):
            app = AppTest.from_file(str(ROOT / "cloud/app.py"), default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertIn("Browser webcam trial", [header.value for header in app.header])
        self.assertTrue(any(button.label == "Start browser examination" and button.disabled
                            for button in app.button))

    def test_alternate_route_prefers_existing_tls_443_and_keeps_primary_configuration(self):
        from aiortc.rtcicetransport import connection_kwargs
        from streamlit_webrtc.config import compile_rtc_configuration

        servers = [{"urls": ["stun:relay.example.test:3478", "turn:relay.example.test:80",
                             "turn:relay.example.test:443?transport=tcp",
                             "turns:relay.example.test:443?transport=tcp"],
                    "username": "trial", "credential": "temporary-password"}]
        config = {"iceServers": servers}
        alternate = browser_monitor.alternate_relay_configuration(config)
        primary = connection_kwargs(compile_rtc_configuration(config).iceServers)
        fallback = connection_kwargs(compile_rtc_configuration(alternate).iceServers)
        self.assertEqual(primary["turn_server"], ("relay.example.test", 80))
        self.assertEqual(fallback["turn_server"], ("relay.example.test", 443))
        self.assertEqual(fallback["turn_transport"], "tcp")
        self.assertTrue(fallback["turn_ssl"])
        self.assertEqual(fallback["turn_username"], primary["turn_username"])
        self.assertEqual(fallback["turn_password"], primary["turn_password"])
        self.assertCountEqual([url for server in alternate["iceServers"] for url in browser_monitor.ice_urls(server)],
                              servers[0]["urls"])
        with self.assertRaisesRegex(ValueError, "No alternate TCP/TLS TURN route"):
            browser_monitor.alternate_relay_configuration({"iceServers": [dict(servers[0], urls="turn:relay.example.test:80")]})

    def test_server_turn_diagnostic_reports_allocation_without_credentials(self):
        from types import SimpleNamespace
        from aioice import stun
        from dashboard_ui.relay_diagnostics import check_relay

        config = {"iceServers": [{"urls": "turns:relay.example.test:443?transport=tcp",
                                  "username": "private-user", "credential": "private-password"}]}

        async def allocate(protocol_factory, **kwargs):
            self.assertEqual(kwargs["username"], "private-user")
            self.assertEqual(kwargs["transport"], "tcp")
            self.assertTrue(kwargs["ssl"])
            protocol = protocol_factory()
            transport = SimpleNamespace(close=lambda: protocol.connection_lost(None))
            return transport, protocol

        with patch("aioice.turn.create_turn_endpoint", side_effect=allocate):
            success, message = check_relay(config)
        self.assertTrue(success)
        self.assertIn("TLS port 443", message)
        self.assertIn("succeeded and was released", message)
        self.assertNotIn("private", message)
        self.assertNotIn("relay.example.test", message)

        response = stun.Message(stun.Method.ALLOCATE, stun.Class.ERROR,
                                attributes={"ERROR-CODE": (401, "private-password")})
        with patch("aioice.turn.create_turn_endpoint", side_effect=stun.TransactionFailed(response)):
            success, message = check_relay(config)
        self.assertFalse(success)
        self.assertIn("error 401", message)
        self.assertNotIn("private", message)
        with patch("aioice.turn.create_turn_endpoint", side_effect=TimeoutError):
            success, message = check_relay(config)
        self.assertFalse(success)
        self.assertIn("timed out", message)

    def test_cloud_start_provisioning_failure_is_safe_and_can_retry(self):
        from streamlit.testing.v1 import AppTest
        from dashboard_ui.theme import ROOT

        with patch.dict(os.environ, PL_WEBRTC_ICE_SERVERS="[]"), \
                patch("cloud_models.ensure_models", side_effect=OSError("proxy-secret")) as prepare, \
                self.assertLogs("video_processor", level="ERROR") as logs:
            app = AppTest.from_file(str(ROOT / "cloud/app.py"), default_timeout=30).run()
            app.checkbox[0].check().run()
            for _ in range(2):
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertIn("preparing model files", app.error[0].value)
                self.assertNotIn("proxy-secret", app.error[0].value)
        self.assertEqual(prepare.call_count, 2)
        trace = "\n".join(logs.output)
        self.assertIn("Traceback", trace)
        self.assertIn("OSError", trace)
        self.assertNotIn("proxy-secret", trace)


if __name__ == "__main__":
    unittest.main()
