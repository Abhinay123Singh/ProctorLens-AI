# Phase 16 production stabilization

## Findings and fixes

| Area | Root cause or finding | Phase 16 change |
| --- | --- | --- |
| Access to the deployed camera page | Both the advertised HTTPS landing URL and its health route returned HTTP 303 to Streamlit sign-in on 2026-12-28. This blocks anonymous visitors before the camera UI. The running branch, entry point and sharing settings require owner access to confirm. | Documented signed-out access and source revision checks. The supplied trial export shows that a separate session reached the inference pipeline. The cause for visitors who get past platform sign-in still requires a hosted reproduction. |
| Webcam architecture and TURN | `cloud/app.py` and `institution/app.py` already use browser camera capture via WebRTC. Server-side `VideoCapture` is used by the separate Windows desktop monitor. The WebRTC library could fall back to STUN after Cloudflare TURN credential failures, and its cached browser configuration could retain expired automatic credentials. The environment template set an explicit empty ICE list, which overrides provider configuration. | Resolve and validate Cloudflare’s short-lived credentials when a consented trial starts. Use that configuration for both peers. Show a retryable error if the configured relay cannot issue a usable response. The template now leaves the ICE override unset. |
| Camera controls and recovery | A waiting trial did not distinguish setup guidance from a running examination. A failed or lost connection could require an operator to determine whether permissions, the device, or the network was responsible. | Added direct-tab and startup guidance, a remote relay hint, and timeout recovery instructions. Kept bounded frame intake, no audio, one exam per process, the one-click WebRTC start, and confirmed shutdown controls. |
| Institutional lifecycle | Every full rerun of an active examination fetched the workspace first. A transient database error could unmount the camera component and hide report retry controls. An undecodable frame could also consume a single-use assignment before conversion. | Keep active controls mounted using the server-bound run, check authorization on admission and periodically, retry a transient access check once, and allow saving a pending report while transport shuts down. Decode before claiming an assignment and record authorization failures distinctly from camera gaps. |
| AI and diagnostics | The browser preview showed developer diagnostics and labeled paused gesture tracking as missing hands. | Keep face, gaze, landmarks, gestures, calibration and phone inference on the shared pipeline. Show the phone observation status in the browser preview and label paused gesture tracking accurately. Existing review thresholds and timeline grouping were preserved. |
| Evidence and reports | The workstation had an explicit session cleanup command but lacked a configurable age limit on retrieving stored evidence. Downloads could be copied into the working tree unintentionally. | Add workstation JPEG availability by modification time, apply the limit to previews including PDF evidence, and ignore downloaded report names. Existing session-scoped file cleanup is available to the operator. Report summaries and exported copies have a separate institutional retention policy. |
| Integration CI | The latest institutional job failed before its tests because fixed host port 33316 was already bound. | Use a Docker-assigned loopback port, an explicit TLS readiness check, and cleanup tied to the disposable container ID. [Baseline verification run](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52151299645) |

## Verification

| Check | Result |
| --- | --- |
| Python and dependencies | Workstation Python 3.14.7 passed 149 tests and 4 subtests, including browser transport, calibration, review scoring, report exports, evidence and authorization. Installed dependency compatibility passed with `pip check`. |
| Real CPU inference | Both cold and warm Windows smoke trials verified the pinned MediaPipe face and hand artifacts and YOLO11n, processed generated frames, completed CPU inference, and released monitoring resources. Cold model startup took 24.84 seconds with downloads. Warm startup took 0.25 seconds. First YOLO samples took 864.89 ms and 328.39 ms, respectively. |
| Browser media | Loopback headless Chrome with generated video verified an annotated preview, calibration pause and resume, manual stop, a second trial, automatic timeout, the report and track/peer cleanup. Chrome also verified simulated permission denial and a missing camera, with cleanup and an available retry. Loopback headless Edge verified a browser-initiated disconnect, report completion and cleanup. |
| Workstation startup | The loopback dashboard returned HTTP 200 and a healthy Streamlit endpoint. |
| Institutional database and browser | MySQL 8.4 on loopback passed with two disposable schemas and verified TLS. The suite exercised candidate registration, sign-in and role boundaries, scheduled assignments, concurrent starts, cancellation, reconnects, duplicate finalization and review, cross-institution isolation and read-only import. A generated-camera Chrome session signed in as a candidate, ran the examination, closed the camera and peer, and saved the report. A separate process signed in as the examiner and read two observations at 7.16 processed FPS. |
| Earlier supplied trial export | The synthetic export dated 2026-12-27 reports 9.73 processed FPS, 98.17 ms mean phone inference latency, successful calibration, three review episodes, and zero frame gaps. It contains no camera-source or deployed-revision provenance. The file was inspected locally and excluded from the change. |
| Linux and containers | The baseline GitHub revision passed Docker checks and the redacted secret scan. The baseline Linux job reached the strict audit and reported Pillow CVE-2026-137940. The latest PyPI release was 13.0.0 on 2026-12-28 and the indicated 13.1.0 release returned HTTP 404. The strict gate remains in place. Linux and Docker checks on the Phase 16 revision await a new GitHub run. [Upstream advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) |
| Production and physical camera | The public profile listed the app. Its public URL redirected to Streamlit sign-in. The guest profile provided no owner settings or logs. Deployment of the corrected code, live TURN verification and physical-camera acceptance remain pending. |

## Modified files

- Browser startup and inference lifecycle — `dashboard_ui/browser_monitor.py`, `video_processor.py`, `monitoring_pipeline.py`.
- Institutional lifecycle and CI — `institution/app.py`, `services/institution_trials.py`, `.github/scripts/verify-institution.sh`.
- Evidence availability and private artifacts — `services/evidence_service.py`, `.env.example`, `.gitignore`.
- Regression coverage — `test_browser_lifecycle.cjs`, `test_browser_webcam.py`, `test_institution.py`, `test_phase14b.py`, `test_phase7.py`.
- Documentation — `README.md`, `docs/database.md`, `docs/deployment.md`, `PHASE_16_REPORT.md`.

## Deployment and remaining limits

The existing production workflow uses Community Cloud with separate synthetic and institutional entry points. The Docker images provide an existing fallback if the primary host cannot meet the HTTPS, TURN, persistent MySQL or network isolation requirements. The operator must confirm deployment settings and private database and relay access before publishing or accepting the hosted release. Current CI verification and hosted acceptance are separate checks.

The browser workspace handles one active or initializing examination per process. A host failure after an assignment is claimed can leave an interrupted run needing staff follow-up. Audited observations indicate review priority. Multiple visible faces are a proxy for multiple people, and the YOLO pipeline reports the phone class. Consented labeled evaluation and cross-network hosted performance remain outstanding.

## Manual acceptance checklist

- [ ] The app owner confirms the public synthetic app points to `cloud/app.py` and verifies the intended sharing settings in a signed-out browser. The institutional app remains restricted with `institution/app.py`.
- [ ] Verify the exact published source revision, Python 3.12 startup, HTTP health and model initialization on the host. Confirm the dependency gate and use the institutional admin health check against verified TLS MySQL.
- [ ] Test a physical camera in a current desktop browser and a second device or network. Confirm consent, permission, an annotated preview from the physical device and a report with measured frames. Include a network that requires TURN.
- [ ] Exercise calibration and a controlled observation. Stop manually and by timeout. Repeat after denying permission, unplugging the device, losing the network and closing the tab. Verify camera shutdown and the ability to start again.
- [ ] In the restricted host, use synthetic institutional accounts to register a candidate, schedule an examination, sign in as the candidate, and verify scoped review and CSV, XLSX, PDF and JSON exports as the assigned examiner. Check another account’s isolation, logout and report persistence after a restart.
- [ ] Apply the institution’s consent, evidence, backup and report retention rules. Keep reports and credentials in approved private storage.
