# Phase 16 production stabilization

## Final verification record

The workstation investigation found six completed SQLite runs. The existing canonical reports included two saved MySQL receipts, one local-only report, and eleven reports without a sync state. The backfill preview found one eligible report and skipped thirteen. The workstation’s historical MySQL data was left untouched. The exact configuration of the process that produced the December 28 reports is unavailable.

### Root causes and changes

| Area | Finding and correction |
| --- | --- |
| Workstation persistence | Successful schema verification proved access to the old tables. SQLite and files complete the workstation workflow independently of MySQL, and a failed or interrupted legacy mirror claim prevented resubmission. The monitor now saves the local report first, queues the mirror payload durably, and records the confirmed receipt separately. One MySQL transaction claims the session UUID, links the numeric legacy row and writes its observations. A lost receipt is safe to retry. |
| Duplicate assignments | The existing unique key prevented assigning a candidate twice within one schedule. Submitting the same exam in a new schedule bypassed it. A transaction now checks candidate, title, subject, day and duration, requires confirmation for an intentional retake, and returns the original schedule for a repeated submission. Cancellation and rescheduling affect one unstarted assignment. |
| Dashboard and reports | Empty flash values could render as success. Flash messages now require nonempty text. Legacy metadata is labeled when no linked record provides it. Institutional page-scoped charts are labeled. The report view exposes workstation sync status, and JSON exports carry the application UUID while the internal numeric mapping stays private. UTC timestamps are retained and aware display timestamps use the configured report timezone. |
| Browser transport | The pushed public branch validates temporary TURN credentials, prefers TLS on port 443 for aiortc and supports retry after permission failure. The institutional branch carries the same recovery and requests fresh three-hour credentials for trials longer than 45 minutes. Assignment admission waits for the first decoded frame. |
| Evidence | Finger movements are context observations and do not trigger photo capture. The consented workstation still captures eligible phone, sustained orientation, absence and multiple-face observations. Public and institutional browser monitoring stores no photos. |
| Dependency advisory | Pillow 13.0.0 is the latest available on PyPI at verification. The upstream fix is marked for 13.1.0, whose PyPI version endpoint returned 404. The dependency gate still reports CVE-2026-137940. [Advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) |

### Acceptance checklist

| Check | Status | Evidence |
| --- | --- | --- |
| Workstation MySQL transaction, reconnect and deduplication | PASS | Disposable MySQL 8.4.9 over verified TLS and a dedicated application identity. One UUID, one committed session, two observations, zero orphans after a simulated lost commit receipt and concurrent retries. Rollback-only check left zero synthetic rows. |
| Existing workstation database upgrade and historical synchronization | BLOCKED | Operator migration and explicit backfill approval are pending. The read-only preview made no changes. |
| Assignment states, duplicate protection and scoped cancellation | PASS | Automated SQLite tests and synthetic MySQL institutional checks. |
| Admin, examiner and candidate authorization and persistence | PASS | Automated role, cross-institution, candidate, review, storage interruption and read-only import checks. |
| Report formats, evidence scope and timestamp conversion | PASS | Automated PDF, XLSX, CSV and JSON generation, review audit, permission and time zone regressions. |
| CPU inference and camera lifecycle | PASS | Generated frames on the Windows workstation. Reported startup was 7.537 s cold and 0.598 s warm. The first YOLO sample took 1593.74 ms cold and 615.01 ms warm. Local institutional Chrome persisted a report with two observations and 4.38 processed FPS, which a separate examiner session retrieved from MySQL. |
| Public branch synthetic session and published code | PASS | `feature/cloud-webcam` contains public fixes at `51759497eb7a8286e57e8506f2f67132c9bd8508`. The prior public run passed Linux regressions, Docker and the secret scan. |
| Updated public Streamlit revision | PASS | A fresh signed-out browser read `51759497eb7a8286e57e8506f2f67132c9bd8508` on the live app. |
| Hosted generated-camera connection | FAIL | Chrome mounted the camera control but the trial produced no annotated frames or completed report during the probe. The browser probe observed no configured TURN relay. Authenticated allocation remains unverified. |
| Hosted physical webcam | BLOCKED | Physical-camera acceptance requires an authorized device and a second network. |
| Dependency vulnerability gate | FAIL | Pillow CVE-2026-137940 remains open. |
| Restricted institutional hosted deployment | BLOCKED | A persistent private TLS MySQL destination, restricted Streamlit workspace and authorized operator settings are required. Version 1 to version 2 migration and repeat execution preserved the fixture data in a separate disposable MySQL schema. |

Verification commands included `python -B -m pytest -q -p no:cacheprovider --tb=short`, `python -B -m pip check`, `python -B -m cloud.smoke`, `python verify_mysql.py --rollback-check phase16_mirror_test`, `python verify_mysql.py --sync-check phase16_mirror_test`, and `python verify_mysql.py --audit` against the disposable schema. The institutional workflow ran `python -B -m institution.verify`, `node test_browser_lifecycle.cjs`, and `python -B -m institution.verify --browser-result` with disposable TLS schemas and generated input. The workstation suite passed 153 tests and 4 subtests. Pytest follows the repository’s exclusions for interactive camera scripts and legacy files.

### Release and recovery

- [Workstation migration, retry, backfill and SQL verification](docs/database.md#install-and-recover) documents the additive UUID table and least-privilege grants. If rolling back, keep backups and leave the older mirror writer disabled until queued UUIDs have been reconciled.
- [Institutional schema migration and rollback](docs/database-operations.md) documents the version 2 migration. Take an encrypted backup before migration. Restore the prior schema into a separate restricted destination before rolling back an institutional application and database together.
- [Streamlit deployment and physical acceptance](docs/deployment.md) preserves [the public URL](https://proctorlens-ai.streamlit.app/) and lists owner-only actions. Save the Cloudflare TURN key pair in Streamlit, remove the explicit ICE override, reboot, and compare the full source SHA. Run a physical webcam trial on Chrome, Edge, a signed-out or private window, and a second network. On a restrictive network inspect the selected ICE candidate types and verify that preview frames arrive. Keep the institutional app restricted.
- Code changes cover the workstation mirror and verifier, shared portal and report UI, browser transport, institutional schema and verifier, test suites, CI fixtures and deployment documentation. Private reports, MySQL data files, evidence and credentials remain outside Git.

## Earlier Phase 16 verification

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
