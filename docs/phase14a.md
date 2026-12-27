# Phase 14A — Browser webcam trial

The browser trial is an opt-in synthetic mode in the existing `dashboard.py` entry point. It accepts a live video track using Streamlit-WebRTC and PyAV, processes the frames with the same model configuration as the workstation monitor, and returns annotated video.

## Architecture and lifecycle

| Component | Responsibility |
| --- | --- |
| `monitoring_pipeline.py` | Loads the MediaPipe face and hand models and YOLO11n once per run. Owns frame preprocessing, increasing video timestamps, calibration, detection, deduplication, evidence gating, analytics and finalization. |
| `test_combined_phone.py` | DirectShow capture, OpenCV display and keyboard controls, authenticated assignment claim, local report export and optional MySQL mirror. |
| `video_processor.py` | Decodes the newest queued PyAV frame to BGR, calls the pipeline under a session-local lock and encodes the annotated preview. |
| `dashboard_ui/browser_monitor.py` | Explicit camera consent, starting and stopping the trial, calibration, countdown and JSON download. |

The browser requests up to 640 × 480 capture at 15 FPS and no audio. Analysis uses the existing 640 × 480 preprocessing, 416/640 YOLO11n configuration, 0.3-second phone scheduling interval, one inference worker, confidence gates, temporal confirmation, orientation thresholds and calibration rules. One browser trial can hold models in memory per server process. Separate Streamlit sessions get separate processor identities and cannot reuse a finished examination's callback or report.

The countdown begins at the first decoded frame. Calibration pauses it and uses the existing ten-second sampling and 30-second retry cooldown. Stopping, disconnecting or timing out finalizes the report and releases models and worker resources once. A watchdog closes a trial with no initial frame after 45 seconds and an active trial with no processed frame for ten seconds. The browser component is instructed to stop its stream when the trial ends. The frame callback never touches Streamlit widgets or session state.

## Mode selection

| Mode | Environment | Data |
| --- | --- | --- |
| Local workstation | `PL_LOCAL=1` | Existing authenticated local accounts, assignments, SQLite, reports and optional evidence/MySQL. |
| Synthetic dashboard | `PL_LOCAL=0`, `PL_BROWSER=0` | Existing in-memory dashboard fixtures. |
| Synthetic browser trial | `PL_LOCAL=0`, `PL_BROWSER=1` | Generated synthetic candidate ID, in-memory session report, camera consent. |

Local mode takes precedence if both flags are enabled. The trial is deliberately a separate synthetic workspace with no sign-in, assignment changes, database reads or writes, saved photographs, recordings, diagnostic files, or MySQL transactions. Existing institutional role and loopback checks still govern the authenticated local workspace.

## Run locally

From the repository root in PowerShell, with the existing virtual environment and `models/face_landmarker.task`, `models/hand_landmarker.task` and `yolo11n.pt` present:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PL_LOCAL = '0'
$env:PL_BROWSER = '1'
$env:PL_WEBRTC_ICE_SERVERS = '[]'
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8501
```

Open http://127.0.0.1:8501 in a browser. Select a duration, confirm live webcam processing, select **Start browser examination**, then **Start camera** in the WebRTC component and allow browser camera access. When the preview appears, select **Calibrate**, look at the center with eyes open for ten seconds, and check the paused countdown. Select **Stop Examination** or wait for expiry, verify the camera shutdown status, and download the synthetic JSON. Start a new trial to verify fresh session state. For the original local workspace, set `PL_BROWSER=0` and `PL_LOCAL=1`.

## Verification

```powershell
.\venv\Scripts\python.exe -B -m unittest test_phase12 test_phase11 test_phase10 test_phase9 test_dashboard test_personal_calibration test_phase7 test_phone_v3 test_phone_v4 test_review_engine test_session_analytics test_browser_webcam
.\venv\Scripts\python.exe -m pip check
```

The final combined suite passed **97 tests (89 existing and 8 new)** in 17.651 seconds with zero failures or skips. Dependency compatibility passed with `pip check`, and `git diff --check` passed. Focused browser tests use generated PyAV frames, mocked model responses and real shared analytics to check consent, capacity, decoded output, phone confirmation, calibration, concurrent cleanup, timeout, interruption, processing failure and session isolation.

An additional targeted loopback check used headless Chrome with its generated fake-media device, actual local MediaPipe and YOLO models, Streamlit-WebRTC 0.79.1 and PyAV 19.1. It reached active monitoring, received a 1120 × 480 processed video stream, started calibration, stopped the examination and made the synthetic JSON available with interrupted calibration. The server was stopped afterward. This verified the browser transport on the development workstation using synthetic frames. At the end of Phase 14A, physical webcam operation and successful real-face calibration through WebRTC remained unverified.

## Remaining cloud deployment work

- Provision the ignored MediaPipe and YOLO model assets using a controlled deployment mechanism. Validate Linux-compatible Python, package wheels and OpenCV system libraries in the Community Cloud build.
- Configure HTTPS and ICE connectivity. For a remote prototype, set `PL_WEBRTC_ICE_SERVERS` to a JSON array containing STUN and, when needed, TURN server settings. Supply credentials using deployment environment secrets and use appropriately scoped TURN credentials. Loopback testing used no external ICE servers.
- Measure hosting CPU/memory usage, inference throughput and end-to-end latency using the cloud runtime and remote networks. The current cap is intentionally one trial per process.
- Bind authenticated browser streams to scoped candidate assignments and validated session tickets before enabling real examinations. Design durable storage, recovery, retention, evidence consent and access control for remote data.
- Perform targeted physical browser testing, including camera permission denial/revocation, successful calibration, countdown expiry, browser interruption, and new trial creation. Hosted WebRTC connectivity and cloud persistence require separate validation and deployment approval.

Phase 14A is a browser-camera milestone for synthetic examinations. Institutional remote monitoring and Community Cloud deployment are pending.

## Phase 14A.1 — Stabilization and privacy

The follow-up physical browser trial demonstrated live streaming, landmarks, inference, countdown expiry and a downloadable report. Its camera indicator and webcam LED stayed on after the preview disappeared. Investigation of the installed Streamlit-WebRTC 0.79.1 frontend identified a startup race when automatic desired playback is requested on mount. A diagnostic headless run initiated six camera tracks and six peer connections before negotiation settled. The frontend reports its idle state at the start of STOPPING, before its delayed peer close, so a disappearing preview or idle state alone is insufficient evidence of shutdown.

The browser now mounts the component with its supported native **Start camera** action. The media component stays in the main app run and the controls use a one-second fragment, avoiding repeated component reconciliation during negotiation and inference. The fragment triggers a full app run when stop is requested. The app passes `desired_playing_state=False` while the component stays mounted. The view waits for a frontend idle transition, backend media cleanup and a 1.5-second settling interval before showing the WebRTC shutdown acknowledgement and permitting a new trial. The completed JSON stays available during shutdown. If the acknowledgement is missing, the UI indicates that shutdown is unconfirmed and instructs the operator to close the tab after downloading any report.

Stop and calibration requests are queued without waiting for inference. A short status-snapshot lock keeps the timer and controls responsive while the session lock serializes detector changes and finalization. No queued frames are analyzed after stop is requested. The watchdog, frame callback and media-ended callback share a first-stop-reason and single-finalization guard. The pending YOLO worker is drained before its model reference is released and MediaPipe is closed. The browser displays calibration progress, completion, failure and the paused countdown. Local keyboard messages and all detection and timing thresholds are preserved.

### Targeted verification

The final combined regression run passed **102/102 tests (97 existing and 5 new)** in 47.053 seconds, with zero failures or skips. `pip check` reported no broken requirements. The stabilization tests cover nonblocking stop, watchdog expiry, browser media-ended events, successful calibration pause and resume, and the shutdown acknowledgement gate. An optional local Chrome integration test instruments generated browser camera tracks and peer connections. It retains references to the original tracks even if a component disappears, and checks that every track reports `ended` and every peer reports `closed`. It uses Node.js 22 or newer and installed Chrome. Start the synthetic app on port 8502 in one PowerShell terminal, then run the test in another.

```powershell
$env:PL_LOCAL = '0'
$env:PL_BROWSER = '1'
$env:PL_WEBRTC_ICE_SERVERS = '[]'
.\venv\Scripts\python.exe -B -m streamlit run dashboard.py --server.address 127.0.0.1 --server.port 8502
```

```powershell
node test_browser_lifecycle.cjs
```

The generated-device integration run passed manual stop, calibration pause and resume (the generated image produced an expected insufficient-samples result), a second trial in the same browser, and the genuine one-minute automatic timeout. Each trial acquired exactly one camera track and one peer connection. After each completion all acquired tracks reported `ended`, all peers reported `closed`, and the JSON download remained available. The independent native browser-side Stop camera check also passed, finalizing with the browser-disconnected reason:

```powershell
$env:PL_BROWSER_TEST_DISCONNECT_ONLY = '1'
node test_browser_lifecycle.cjs
Remove-Item Env:PL_BROWSER_TEST_DISCONNECT_ONLY
```

For physical confirmation, use a normal browser and one-minute trials. Check the browser camera indicator and webcam LED after both **Stop Examination** and automatic timeout, then download the report and start a new trial. Test calibration, permission denial and tab closure. Browser or hardware indicators cannot be read from the Python server. A permission prompt that is still pending or a lost browser connection may prevent an acknowledgement. In that case cancel the prompt or close the tab. Real hardware LED shutdown and cloud performance remain to be verified.
