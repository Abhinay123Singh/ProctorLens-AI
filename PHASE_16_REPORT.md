# Phase 16 production stabilization

## Subsequent stabilization verification (2026-12-28)

The staged Phase 16 work was preserved in checkpoint `15222f3` on `feature/fullstack-cloud-deployment`. The following verification is from the subsequent working revision. Earlier measurements and deployment observations remain historical in the remainder of this report.

| Area | Root cause and change |
| --- | --- |
| Workstation calibration and MySQL | The desktop monitor used the name `requested` for a calibration timestamp after importing the database configuration function of the same name. Finishing any calibrated run could raise a `TypeError` before the canonical report, SQLite completion and MySQL outbox were saved. The timestamp has a distinct name, and both the standalone monitor and authenticated assignment path now have calibrated finalization tests. The exact cause of the previously missing December 28 records cannot be established without the original process configuration and logs. |
| Recovery and synchronization | A duplicate UUID could return a successful receipt for a different report. The mirror now compares the existing immutable report before accepting a retry. The dashboard retains the durable receipt state, malformed queued payloads are marked failed while processing continues, and a concurrent retry reads back the recorded status. |
| Local authorization | The OpenCV subprocess now checks its bound candidate account and assignment every two seconds. Logout, account or examiner revocation, or an unavailable authorization check ends the session and attempts normal finalization. |
| Camera relay configuration | A hosted explicit empty or STUN-only ICE list could override configured Cloudflare TURN credentials. This misconfiguration now gives a configuration error before camera initialization. Loopback-only tests can still explicitly request an empty list. |
| Export consistency | CSV previously contained only headers when the timeline was empty. It now includes session metadata and metrics even for zero observations, and includes calibration attempts and full authorized review history. PDF and XLSX include monitoring pause and frame-gap counts. JSON also retains frame-gap duration. |

### Current verification

| Major feature | Status | Evidence |
| --- | --- | --- |
| Regression suite, authentication, role scopes, registration, duplicate scheduling, cancellation, report formats, calibration, timer, evidence consent and synchronization recovery | PASS | `python -B -m pytest -q -p no:cacheprovider --tb=short` completed with 162 passed and 4 subtests passed in 61.54 seconds. The pre-change checkpoint passed 155 tests and 4 subtests. |
| Installed dependency compatibility | PASS | `python -m pip check` reported no broken requirements. |
| Real CPU inference with generated frames | PASS | `python -B -m cloud.smoke` completed both trials. Startup 8.479 s cold and 0.429 s warm. YOLO sample 1034.37 ms cold and 369.15 ms warm. |
| Real MySQL persistence, rollback, retry and session-event consistency | PASS | A new temporary MySQL 8.4.9 server used verified TLS and a least-privilege mirror account. `verify_mysql.py --rollback-check pl_mirror_test`, `--sync-check pl_mirror_test`, and `--audit` confirmed one committed session, two observations, zero orphan events, and a declared foreign key after the connection-loss and concurrent retry scenarios. The first attempts failed during TLS setup because the temporary server certificate lacked required extensions; correcting the certificate resolved the failure without weakening verification. |
| Institutional MySQL and generated-camera integration | PASS | `python -B -m institution.verify`, `node test_browser_lifecycle.cjs`, and `python -B -m institution.verify --browser-result` passed against two independent temporary TLS schemas. Chrome completed the authenticated generated-camera examination and calibration, closed its track and peer, and a separate examiner retrieved one observation at 6.59 processed FPS. The temporary server was shut down after testing. |
| Local Microsoft Edge generated-camera transport | PASS | `PL_BROWSER_TEST_DISCONNECT_ONLY=1` with `node test_browser_lifecycle.cjs` against the published public-branch checkout verified browser-initiated media termination, closure of the camera track and peer, and report availability. The first probe used an alternate port while the public harness was hard-coded to port 8502; rerunning on 8502 passed. |
| Dependency vulnerability audit | FAIL | Strict `pip-audit --strict --no-deps --disable-pip -r installed.txt` found Pillow 13.0.0 CVE-2026-137940 with no fix version. The advisory lists no patched release. The strict gate remains enabled. |
| Source and private artifact checks | PASS | Gitleaks 8.30.1, verified using the release checksum, scanned 23 commits across both reviewed branches with fully redacted output and reported no leaks. The index and tracked-path review found no personal reports, evidence, databases, secrets files or private keys. |
| Public demo branch regression and publication | PASS | The isolated public checkout initially lacked its ignored model files. After `python -B -m cloud_models` downloaded and verified all three pinned models, `python -B -m pytest -q -p no:cacheprovider --tb=short` passed 140 tests and 7 subtests in 93.21 seconds. Both reviewed branches were pushed using normal fast-forward updates. |
| Existing personal MySQL data and migration | BLOCKED | The application credentials were absent from this process environment. The read-only `python -B verify_mysql.py --backfill` preview found one eligible report and 13 unconfirmed or legacy reports. No migration, backfill execution or writes to the personal database were performed in this verification. |
| Live public URL and exact current source revision | BLOCKED | Signed-out HTTPS requests to the landing URL and `/_stcore/health` returned HTTP 303 to Streamlit authentication both before and after publication. The public branch advanced from `51759497eb7a8286e57e8506f2f67132c9bd8508` to `689de2c41d3cdb9a71e8eddfd3dec42c3c4abd66`. The current deployed revision requires an authorized browser. |
| Hosted generated and physical camera, relay allocation, Chrome/Edge/Firefox on external networks | BLOCKED | This verification could not access the signed-in app or a physical camera. The earlier hosted generated-camera trial failed to produce frames. The relay guard is covered by tests but does not establish connectivity. |
| Hosted institutional deployment | BLOCKED | No cloud database or authenticated Streamlit owner settings were available. |

The existing [dependency advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) remains unresolved. The installed and published Pillow release is 13.0.0. Deployments must retain the audit gate and repeat verification when a compatible fix ships.

The subsequent targeted `python -B -m pytest -q -p no:cacheprovider --tb=short test_phase9.py` run passed 20 tests, including the administrator's disabled-mirror empty state. The test runner excludes the interactive camera scripts and legacy snapshots defined in `pytest.ini`. The actual workplace and hosted physical-camera paths were not exercised in this verification.

### Published code revisions

- Development stabilization commit `5a211a9068cf39e7c4efba2b40a5ba4ab5765cf1` on `feature/fullstack-cloud-deployment`.
- Public camera configuration commit `689de2c41d3cdb9a71e8eddfd3dec42c3c4abd66` on `feature/cloud-webcam`.
- The public URL remains [proctorlens-ai.streamlit.app](https://proctorlens-ai.streamlit.app/). The running deployment's commit cannot be verified from the signed-out HTTP response. The published SHA and the deployed SHA require independent verification.
- [Development CI run 52249001804](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52249001804) passed institutional integration, Docker and secret scanning. [Public CI run 52249001950](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52249001950) passed Docker and secret scanning. Both Linux jobs completed regressions and CPU inference and failed at the strict dependency audit step. Neither workflow is green overall.

### Operator actions pending

1. On the workstation, stop active examinations, back up the SQLite workspace, local reports, evidence and MySQL schema, and follow the [additive migration and least-privilege setup](docs/database.md#install-and-recover). Run `verify_mysql.py --rollback-check examguard_test` and `--sync-check examguard_test` with an isolated configured test schema. Launch the dashboard in PowerShell with `$env:PL_LOCAL='1'` and the five `PL_DB_*` settings loaded into the same process environment. Use a private credential prompt for the password. Run a new consented synthetic examination with calibration and query the UUID mapping, session and events. Review `--backfill` output before explicitly approving historical synchronization.
2. Sign in to the repository and Streamlit owner account. Verify the public demo uses `feature/cloud-webcam` and `cloud/app.py`, with public sharing intended for synthetic inputs. Enter both short-lived TURN provider settings through private secrets, remove the explicit ICE override, reboot, and compare the source SHA with the reviewed remote commit. Test generated media and then a consenting physical camera on Chrome, Edge and a second network. Firefox acceptance remains optional. Check the health endpoint, annotated preview, timer, calibration, final report and camera release.
3. Use the [restricted institutional deployment runbook](docs/deployment.md#restricted-institutional-deployment) to configure a persistent reachable TLS MySQL schema, private hosting and console administrator bootstrap. Verify access controls, report persistence and the physical camera before onboarding candidates.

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
