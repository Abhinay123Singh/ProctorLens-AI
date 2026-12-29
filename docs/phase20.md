# Phase 20 · Webcam stabilization

Phase 20 updates the shared webcam on `feature/cloud-webcam` and `feature/fullstack-cloud-deployment`. The portfolio dashboard still uses fictional records. A restricted institutional deployment continues to admit and persist examinations through its existing assignment and report services.

## Diagnosis and fixes

The supplied hosted report recorded 6.89 processed FPS, 77.22 ms mean phone inference, and two gaps of 11.73 and 13.24 seconds. It recorded 60.43 seconds of active time and 70.44 seconds elapsed with successful calibration. Phase 19 measured gaps between frames processed by the server. That report alone cannot identify whether the interruptions occurred in capture, network delivery, or processing. It has no selected ICE route or browser playback measurements.

Three code paths explained reproducible failures and diagnostic ambiguity:

- The preview watchdog reset its retry count only when the video element or stream changed. Two recoverable freezes could exhaust the budget for the rest of the trial. The new watchdog restores the budget after eight seconds of uninterrupted presented frames, uses at most two automatic attempts for a stall, and offers **Resume preview**. Changing the iframe or removing the container releases the old video-frame callback. A missing input stream suspends playback retries. Generated-camera tests pause and detach the preview while RTP continues, then verify recovery on the same peer.
- The component's asynchronous processor enqueued received frames while its callback performed AI inference. It could accumulate stale input during a slow analysis call, and its wrapper raised an error after a callback took more than ten seconds. The WebRTC callback now returns immediately with the latest annotated frame and leaves inference to one worker per trial. The worker retains at most one pending input and drops stale frames. The 640 × 480 input path also skips an identity resize. Face, gaze, head pose, hands, gestures, calibration and phone inference continue to use the same models.
- A slow analysis callback and quiet incoming RTP shared the same observed gap. Phase 20 times delivery to the application callback separately from processing. The controls distinguish absent input from slow analysis and preview stalls. Incoming gaps are logged as monitoring-quality events. For reconnectable trials, an interruption can recover within 20 seconds without changing the session ID. The active timer continues during camera recovery after an in-progress calibration is interrupted. A previous successful calibration remains available. A terminal outage finalizes the report once.

The Start control still requests permission only after consent and model preparation. The timer starts after the first valid decoded frame. Startup errors that occur before a valid frame produce no examination report. The interface gives instructions for blocked permissions, an unavailable or busy device, and retry. Camera diagnostics show decoded first-frame status, incoming and processed FPS, measured gaps, mean phone latency and the retry state. The browser’s WebRTC diagnostics can verify whether the selected path actually used a relay.

Turnix API tokens stay on the server. A controlled route retry retains valid temporary ICE credentials and refreshes them within the existing expiry margin. The alternate route and maximum 480 × 360 capture settings remain available. Models still load once per trial, with the existing integrity-checked artifact cache and a visible preparation state before camera start.

## Verification and measurements

Performance measurements use Chromium generated video over a direct loopback ICE connection on the same Windows workstation. FPS in the table comes from the downloaded report and represents frames actually analyzed. Decoded video FPS also includes repeated previews when analysis is busy. Mean phone inference is the measurement recorded by the existing detector. The workstation and generated media differ from the hosted example.

| Duration | Phase 19 processed FPS | Phase 20 processed FPS | Phase 19 mean phone ms | Phase 20 mean phone ms |
| --- | ---: | ---: | ---: | ---: |
| 1 minute | 8.71 | 10.12 | 368.44 | 313.60 |
| 3 minutes | 10.05 | 10.47 | 295.31 | 202.47 |
| 5 minutes | 9.72 | 10.27 | 360.65 | 225.37 |

The first annotated image appeared 3.73, 3.84 and 2.82 seconds after pressing the native camera Start button in the Phase 20 trials. These times exclude model preparation. All three trials recorded zero input gaps and each downloaded one report after timer expiry. Phase 19’s one-minute trial recorded 2.60 seconds between processed frames across two gaps. The metrics use different observation points.

Phase 20 averaged 11.89, 11.96 and 11.81 decoded preview FPS over the sampled media windows. The five-minute trial included a four-second interval at 5.49 decoded FPS. Two observations of the same application process during that trial reported 1,072.6 and 1,067.9 MiB of private memory. This is a workstation measurement with a generated scene and natural CPU load variation. Longer production memory behavior and live relay performance remain unverified.

To repeat a generated-camera measurement on Windows, start the default webcam entry point with the loopback ICE fixture. Then run the browser harness in another terminal from the same branch. Available durations are `1`, `3` and `5`.

```powershell
$env:PL_WEBRTC_ICE_SERVERS = '[]'
python -m streamlit run cloud/app.py --server.address 127.0.0.1 --server.port 8502
```

```powershell
$env:PL_BROWSER_TEST_DURATION = '5'
node test_browser_lifecycle.cjs
```

## Security and remaining limitations

Both apps still require consent before capture, keep audio disabled, and apply the existing evidence-consent and role controls. The standby preview and pending frame are held in memory. The watchdog only accesses the app’s same-origin WebRTC iframe and changes playback on its existing stream. Camera diagnostics and JSON reports contain numeric metrics and state labels. The app uses one active browser examination per process.

Gitleaks found zero leaks in repository history and the Phase 20 changes. The strict dependency audit reported CVE-2026-137940 in Pillow 13.0.0. Upstream rates it Low and lists 13.1.0 as the fixed version. PyPI still offered 13.0.0 during verification. The strict dependency audit remains enabled. [Upstream advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) · [PyPI releases](https://pypi.org/project/pillow/#history)

| Check | Local result |
| --- | --- |
| Fullstack Python suite | 187 passed and 18 subtests passed |
| Webcam Python suite | 158 passed and 21 subtests passed |
| Chrome on loopback | Paused and detached preview recovery, budget reset after continuous playback, bounded attempts with a manual resume, calibration and temporary input loss |
| Edge on loopback | Peer replacement preserved the exam timer and closed both camera tracks and peers |
| Brave on loopback | Permission denied, missing device and busy device each left no report or live track. A subsequent generated-camera trial completed and shut down cleanly. |
| Mocked Turnix | Eligible lease reused during a controlled retry, with 480 × 360 capture observed. Expiry and refresh are covered by the credential-cache tests. |

The browser tests used generated video. Physical camera acceptance and authenticated hosted verification remain open. Signed-out requests to both deployments redirect to Streamlit sign-in.

## Finalization checks (2026-12-29)

- Both original Phase 20 revisions have local recovery branches: `backup/phase20-finalization-fullstack` and `backup/phase20-finalization-webcam`.
- Hand labels now distinguish low-confidence results and explicitly support mirrored input. Finger geometry uses the finger's own base joint and checks the thumb's position relative to the palm. Browser phone inference can retry the previous location on the next independent sample after a strong full-frame detection. The existing confirmation threshold and single inference worker remain in use.
- The fullstack regression suite passed 190 tests and 18 subtests. The webcam suite passed 161 tests and 21 subtests, including the added hand geometry and intermittent phone regressions.
- The generated-camera Chrome harness passed paused and detached preview recovery, the two-attempt limit and manual resume, temporary input interruption, calibration pause/resume, manual stop, timer expiry, repeated trial cleanup and peer replacement with the same timer and report. The observed ICE connection was direct loopback UDP.
- A local DirectShow probe opened camera index 0 twice and released it after each attempt. Each three-second capture returned three valid frames. This confirms startup and reopening at the capture layer. Physical browser preview, calibration, sustained capture quality and live relay acceptance still require an interactive trial.
- PyPI still reports Pillow 13.0.0 as its latest release. The upstream advisory identifies 13.1.0 as the first patched release, so the strict audit cannot pass with the currently published packages. Upgrade the shared `requirements-dashboard.txt` Pillow lower bound to 13.1.0 when the compatible wheels are published, then repeat CI and reboot both Streamlit apps.

### Additional hosted physical-camera report

The supplied three-minute trial completed on December 29, 2026 at 05:22:29 UTC. It recorded 180.085 seconds active, 190.098 seconds elapsed, a successful 10.013-second calibration, 9.38 analyzed FPS and 104.97 ms mean phone inference. The ten recorded gaps totaled 18.893 seconds (9.94% of elapsed time) and merged into nine review episodes. The longest raw gap was 2.883 seconds. This report predates the finalization commits and lacks the Phase 20 decoded-input fields and the exact deployed revision, so it cannot attribute the gaps to transport, analysis or presentation.

The follow-up report format records the exact source revision and gap observation point, and distinguishes decoded callback gaps from gaps between completed analyses. Both use the existing one-second report threshold. Their durations may overlap, so they must not be added. The browser playback diagnostics display the watchdog resume count separately. Incoming callback metrics do not independently establish packet loss or an ICE route. An optional 480 × 360 capture setting can now be selected before starting without changing the selected relay. This can be compared against the original capture setting in the next hosted trial. The new capture setting has a smaller image, which can affect detection of small objects.

Follow-up regression results were 192 tests and 18 subtests on fullstack, and 163 tests and 21 subtests on webcam. A one-minute generated-camera loopback trial negotiated 480 × 360, recorded zero decoded-input gaps, averaged 6.98 analyzed FPS and 10.86 decoded preview FPS, and downloaded a report with the new diagnostic fields. A second reduced-resolution trial replaced the peer while retaining the timer and closed both camera tracks and peers on completion. These measurements establish local operation; the effect on hosted physical-camera interruptions remains to be measured.

The initial finalization commits passed Docker, secret scanning and the institutional job on the fullstack branch, and Docker and secret scanning on the webcam branch. Both Linux jobs reached the installed-dependency audit and failed there. See [fullstack CI](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52456679619) and [webcam CI](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52456679650).

## Hosted acceptance

1. In the Streamlit owner workspace, confirm the [webcam app](https://proctorlens-ai.streamlit.app/) uses `feature/cloud-webcam` and `cloud/app.py`. Confirm the [dashboard](https://proctorlens-ai-dashboard.streamlit.app/) uses `feature/fullstack-cloud-deployment` and `institution/app.py` in demo mode. Keep the existing Turnix server secrets. Compare the displayed source revision with the published GitHub branch tip and inspect **Manage app** logs after the next cold start.
2. Open the webcam app directly over HTTPS in Chrome, Edge and Brave. Use a consented physical webcam. Deny site camera access once, correct it in browser site settings, then select **Start camera**. If the device is busy, close the other camera app and retry. Confirm the countdown waits for the first valid frame and the annotated preview becomes visible.
3. Run one-, three-, and five-minute trials. During a trial calibrate, verify the active countdown pauses and resumes, then briefly interrupt the camera and recover inside the displayed deadline. Verify the same countdown and calibration progress. When video alone stalls, use **Resume preview** after automatic recovery runs out. Camera diagnostics help distinguish input, processing and preview issues.
4. Repeat from a network that needs TURN. In Chromium, open `chrome://webrtc-internals` or `edge://webrtc-internals` and inspect the selected candidate pair. A `relay` candidate confirms relay use. Keep addresses, SDP and credentials out of acceptance notes.
5. Let one trial expire and stop another manually. Confirm the browser camera indicator turns off and the JSON download records one session, its completion reason and its input gaps. On the restricted institutional host, also verify the assigned examiner can retrieve the same saved session and an unrelated examiner cannot. [Deployment guide](deployment.md)
