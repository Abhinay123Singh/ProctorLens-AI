# ProctorLens AI Phase 17 acceptance report

## Release status

The workstation and browser workflows passed the local checks below. The public host still requires a sign-in during independent signed-out checks. Production acceptance remains open for the hosted webcam, restricted institutional hosting, and the Pillow advisory. Neither a production tag nor a release candidate tag is supported by the current evidence.

## Starting state and findings

- Development started from `1d650ae4c7e69b4f48d69ac3b52c834151bdccfd`, and the public branch started from `689de2c41d3cdb9a71e8eddfd3dec42c3c4abd66`. Remote heads matched. `backup/phase17-start` preserves the clean development checkpoint locally.
- `dashboard.py` is the workstation portal with the Windows OpenCV subprocess. `cloud/app.py` is a synthetic WebRTC trial with an in-memory report. `institution/app.py` serves authenticated assignments and stores reports and reviews in MySQL over verified TLS.
- The Phase 16 baseline passed 162 tests and 4 subtests. The read-only SQLite check reported `ok` and zero foreign key violations. The backfill preview found one eligible report and thirteen unconfirmed or legacy reports. Configuration for personal MySQL was unavailable in the process environment.
- The UI previously treated any started run as healthy until its terminal timeout. The institutional watchdog also held the frame-processing lock while it waited on database I/O. Neither fact establishes the cause of the earlier reported hosted preview loss.

## Changes

| Area | Finding and change | Files |
| --- | --- | --- |
| Browser lifecycle | After two seconds without processed frames, the controls display a stall. Calibration interrupts if the same stream recovers after a gap. The same processor, UUID and exam timer survive that recovery. A ten-second frame stall ends the run. Periodic institutional authorization runs outside the frame-processing lock. | `video_processor.py`, `monitoring_pipeline.py`, `personal_calibration.py`, `dashboard_ui/browser_monitor.py` |
| TURN | The repo previously supported an explicit ICE list and Cloudflare issuance. Added server-side lookup for an existing scoped Metered credential, covered rejection and conflict cases, and kept the provider's endpoint order. The explicit override preserves configured Metered transport. Automatic cross-provider fallback was left out because the operator must control billing and confirm interoperability. | `dashboard_ui/browser_monitor.py`, `.env.example`, `docs/deployment.md` |
| Institutional storage | Admission could commit while the connection failed before returning its receipt. The browser run can now recover the matching UUID and assignment using the authorized candidate and server-only grant. The existing transactional report and mirror retry contracts remain in use. | `services/institution_trials.py`, `institution/verify.py`, `docs/database.md` |
| Exports | New reports carry a UTC completion timestamp derived from the monotonic run duration. Exports include completion time and applicable frame-gap metrics. Legacy reports retain unavailable fields when they lack source data. | `session_analytics.py`, `services/report_service.py`, `test_phase11.py` |
| Tests and CI | Added real browser assertions for annotated frame movement through calibration, media cleanup, and same-peer gap recovery. Added public generated-camera CI before the strict audit. Added an opt-in processor capacity sweep. | `test_browser_lifecycle.cjs`, `test_browser_webcam.py`, `test_phase14b.py`, `test_phase7.py`, `cloud/smoke.py`, `.github/workflows/phase15.yml` |
| Documentation | Added the examination lifecycle diagram, no-card hosting evaluation, backup commands, operator acceptance steps and 34 project-specific interview questions. | `README.md`, `docs/deployment.md`, `docs/database.md`, `PROJECT_INTERVIEW_GUIDE.md`, this report |

## Acceptance checklist

| Requirement | Status | Evidence |
| --- | --- | --- |
| Development regressions | PASS | `python -B -m pytest -q -p no:cacheprovider --tb=short` returned 166 passed and 4 subtests passed. An earlier iteration exposed two test failures involving the calibration state property and an outdated mocked settings lookup. Both were corrected. |
| Public-branch regressions | PASS | In an isolated checkout, `python -B -m cloud_models` verified all three pinned artifacts. The full public suite returned 142 passed and 7 subtests passed. The first public port of the test landed inside another method and failed. It passed after moving the test to its own method. |
| Chrome generated media | PASS | The loopback harness observed annotated frames during and after calibration with the same track and peer. Manual stop, report availability, a second trial, and automatic timeout passed. The STUN-configured public checkout selected direct host-to-host UDP on loopback and recovered after temporarily suspending frame delivery on the existing peer. |
| Edge generated media | PASS | The loopback harness verified permission denial, missing device, retry, browser-initiated media termination, track closure and peer closure. |
| Mobile-sized browser and tab departure | PASS | A Chrome DevTools probe ran the actual published public checkout on loopback at an emulated 390-pixel mobile viewport. The annotated preview fit the iframe and viewport. Navigating away from an active trial released capacity, and the returning browser could start a new trial and confirm shutdown. |
| Local model and reporting checks | PASS | `python -B -m cloud.smoke` used real CPU models with generated input. Regressions cover face and gaze signals, gestures, phone detection, calibration, episode grouping, evidence consent and the four export formats, including zero observations. These checks measure behavior on controlled inputs. |
| Admin, examiner and candidate workflows | PASS | `python -B -m institution.verify` passed on two isolated MySQL TLS schemas, including authorization, scheduling, cancellation, concurrent starts, ambiguous claim recovery, report review, reconnect and read-only legacy import. |
| Mirror transactions and recovery | PASS | The disposable MySQL 8.4.9 server ran `verify_mysql.py --rollback-check pl17_mirror_test`, `--sync-check pl17_mirror_test`, and `--audit` over verified TLS. Verified one committed UUID/session with two observations and zero orphan events after a lost receipt and concurrent retries. |
| Workstation personal database migration | BLOCKED | `python -B verify_mysql.py --backfill` was a dry run. Historical imports require approval. Personal MySQL credentials and a verified pre-migration backup were unavailable in this run. The disposable tests and SQLite read-only checks were independent of the personal MySQL server. |
| Concurrent admissions | PASS | `python -B -m cloud.smoke --capacity` accepted one processor for each group of 1, 2, 3 and 5 requests, returned busy for the remainder, and finalized four distinct report UUIDs. Multiple active streams are outside the current one-per-process capacity. |
| Dependency compatibility | PASS | `python -m pip check` reported no broken requirements. |
| Redacted secret scanning and release checks | PASS | Local Gitleaks 8.30.1 scanned 26 commits across both branches and found no leaks. GitHub secret and Docker jobs passed on both builds. The development institutional job and both generated-camera CI steps passed. The strict audit step failed on both workflows. [Development CI](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52258980176) · [Public CI](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52258980066) |
| Strict dependency audit | FAIL | `pip-audit --strict --no-deps --disable-pip -r installed.txt` found one advisory for Pillow 13.0.0. The upstream advisory lists no patched version. The application has no `ImageMath` path, and evidence loading restricts Pillow to JPEG with size checks. A regression rejects TIFF contents named `.jpg`. The strict gate remains enabled. [Advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) |
| TURN validation code | PASS | Mock provider tests cover invalid credentials, missing TURN entries, override conflicts, and preserving the UDP port 80 choice in aiortc. Cloudflare TLS ordering remains covered. |
| Live relay allocation and hosted camera | BLOCKED | No provider access or verified hosted peer was available during acceptance. Metered UDP port 80 previously worked according to the owner. The current selected transport, restricted-network fallback and credential expiry are unverified on the host. |
| Public HTTPS signed-out access and exact runtime SHA | BLOCKED | The public URL and `/_stcore/health` returned HTTP 303 to Streamlit sign-in during independent tests. The GitHub commit is verifiable separately from the hosted revision. [Public demo](https://proctorlens-ai.streamlit.app/) |
| Physical devices, Firefox and labeled accuracy | NOT TESTED | The browser checks used generated media with Windows Chrome and Edge. A physical webcam, an actual mobile device, Firefox, external networks and labeled accuracy require separate acceptance. |
| Restricted institutional cloud deployment | BLOCKED | The project requires private sharing, a reachable durable database and verified TLS. No compatible no-card environment met all conditions during this run. [Deployment options](docs/deployment.md#zero-cost-institutional-options) |

## Performance and capacity

Windows smoke before the changes measured **7.539 s cold / 0.283 s warm** for startup and **879.56 / 317.05 ms** for the first YOLO sample. The subsequent smoke measured **24.634 s cold / 0.288 s warm** and **1074.51 / 506.84 ms**. Cold timing includes model downloads, and the commands ran with different background load. These samples establish functional CPU inference and illustrate variability. They do not establish a performance gain or isolate regression causes.

| Simulated contenders | Admitted | Busy | Startup (s) | Process CPU (% of one core) | Sampled RSS (MiB) | Processed FPS | Frame gaps |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 0 | 20.856 | 412.8 | 485.3 | 12.06 | 0 |
| 2 | 1 | 1 | 0.327 | 315.3 | 502.6 | 11.87 | 0 |
| 3 | 1 | 2 | 0.358 | 434.3 | 501.9 | 12.00 | 0 |
| 5 | 1 | 4 | 0.265 | 471.4 | 522.9 | 12.00 | 0 |

The sweep sent generated frames at up to 12 FPS for four seconds after initialization. RSS is sampled within each run. CPU above 100% indicates use across cores. It measures the processor on the Windows workstation, without remote transport or browser encoding costs. Operate with one active or initializing browser exam per process. Free-tier throughput and remote startup latency still require verification.

## Git and deployment

- Development implementation `3d8eb1aa71693d0c21622a0e1cb9a7fce3a7468d` contains the institutional code and the initial acceptance record. [Development branch](https://github.com/Abhinay123Singh/ProctorLens-AI/tree/feature/fullstack-cloud-deployment)
- Public build `0be59c2522b9b10c7ec895a98c3f47669796fd77` contains the synthetic `cloud/app.py` entry point. Compare this SHA with the app's **Corresponding source revision** before accepting a live trial. [Public branch](https://github.com/Abhinay123Singh/ProctorLens-AI/tree/feature/cloud-webcam)
- The institutional Docker entry point is `Dockerfile.institution`. The public and institutional deployments use separate configuration, accounts and persistence. [Deployment runbook](docs/deployment.md)

## Owner actions and rollback

1. Open [Streamlit Community Cloud](https://share.streamlit.io/) → **My apps** → **ProctorLens AI** → **⋮** → **Settings** → **Sharing** and set the synthetic demo to **This app is public and searchable**. Confirm the GitHub repository, `feature/cloud-webcam`, `cloud/app.py` and the supported Python runtime. Preserve the working Metered secrets and endpoint order. Use **⋮ → Reboot** if the running source is stale.
2. Open the URL in a signed-out window. Compare **Corresponding source revision** to the published public SHA and check `/_stcore/health`. Run a physical-camera trial in Chrome and Edge on two networks, including a restrictive network if available. Confirm moving annotated video before, during and after calibration, a correct timer, JSON report, camera release, and a second trial. For connection diagnostics, open `chrome://webrtc-internals` or `edge://webrtc-internals` before the trial. Select the active peer and inspect its selected ICE pair. Record only candidate types, transport and whether annotated video moved. Keep diagnostic dumps, addresses and credentials private.
3. For existing workstation data, verify private backup and restore first, set the `PL_DB_*` values in the same terminal as the app, and confirm the additive UUID schema. Validate a new consented synthetic calibrated exam using the SQL receipt checks. Obtain separate approval before importing historical records. [Workstation migration and verification](docs/database.md#install-and-recover)
4. For institutional hosting, prepare a restricted host and compatible durable database with verified TLS and no charges. Use the console operator commands to provision the schema and bootstrap the administrator, then verify all three roles and report retrieval after restart. [Institutional operations](docs/database-operations.md)

For rollback, pause admission and let active reports finish. Use a normal Git revert of the affected application commits and verify the new deployed source SHA. The prior public and development revisions are listed in the starting state. Preserve the MySQL mirror table and report backups. If a schema rollback is required, test a restore in a separate restricted destination and reconcile newer records before any cutover.
