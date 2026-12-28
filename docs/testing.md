# Testing and performance

## Automated suites

Run from the repository root with the full Python dependencies installed. Place `yolo11n.pt` in the project root. Some tests patch model loading but the detector still checks for the weight file before constructing the model.

```bash
python -m pip install pytest==9.2.0
python -m pytest -q
python -m pip check
```

Pytest excludes the listed manual scripts and legacy backup copies. Real OpenCV capture, GUI calls and MySQL connections fail fast unless the test supplies a mock.

## Institutional cloud verification

For workstation mirror integration, point `PL_DB_*` to a disposable MySQL schema ending in `_test`. Install the additive UUID table and run `python verify_mysql.py --rollback-check examguard_test` and `python verify_mysql.py --sync-check examguard_test`. The second command commits synthetic data and verifies retry after outage, a lost commit receipt, and concurrent synchronization. [Workstation database setup](database.md#install-and-recover)

The default suite covers the disabled entry point, TLS enforcement, safe errors, database rollback, invitation-only account creation, and camera negotiation. The CI institutional job starts a disposable MySQL 8.4 instance with a short-lived CA, two independently scoped schemas and synthetic accounts. It runs `python -m institution.verify`, starts the institutional app, runs `node test_browser_lifecycle.cjs` with `PL_TEST_BROWSER_FIXTURE`, and reopens the saved report with `python -m institution.verify --browser-result`. The browser uses generated camera input.

Run this integration only against disposable schemas. The shell entry point `.github/scripts/verify-institution.sh` requires Docker, OpenSSL, Chrome, Node 22 or newer, the pinned Python dependencies, and `RUNNER_TEMP` pointing to private temporary storage. It verifies credentials, roles, examiner scope, candidate isolation, conflicting starts, storage interruption, idempotent finalization, review persistence, cancellation and offline import. Real-device calibration, camera permission and hosted network performance still require an authorized acceptance trial.

The table below describes the earlier Phase 12 subset.

| Suite | Tests | Coverage |
| --- | ---: | --- |
| [Phase 12](../test_phase12.py) | 7 | Nested interval coverage, interrupted calibration, mirror deduplication, review persistence, export privacy and pagination, window cleanup, rerun navigation |
| [Phase 11](../test_phase11.py) | 7 | Simulated MySQL commit, rollback, fallback and collisions, duration, timestamp semantics, phone expiry timing |
| [Phase 10](../test_phase10.py) | 3 | Calibration pause and repetition, legacy time values, report structure, preview and consent |
| [Phase 9](../test_phase9.py) | 13 | Authentication, access boundaries, assignments, candidate email transactions, Excel, simulated candidate runs with and without photos |
| [Dashboard](../test_dashboard.py) | 12 | Streamlit AppTest navigation and roles, report loading, evidence paths, audit, monitor lock, fallback |
| [Personal calibration](../test_personal_calibration.py) | 7 | Sample validation, robustness and repeat attempts, direction and pause behavior |
| [Phase 7](../test_phase7.py) | 13 | Evidence capture and retention preview, worker association, camera simulation, legacy reports |
| [Phone V3](../test_phone_v3.py) and [V4](../test_phone_v4.py) | 16 | Bounding geometry, search scheduling, temporal behavior, asynchronous inference, lighting and metric logic |
| [Review engine](../test_review_engine.py) | 5 | Episode merging, overlap, uncertainty, missing data and interval coverage |
| [Session analytics](../test_session_analytics.py) | 6 | Metrics, pause accounting, durations, raw reports and legacy events |

Phase 11 and the documentation validation rerun both recorded **82 passed, zero failed, zero skipped**, and `pip check` found no broken requirements. Unit tests exercise deterministic logic. Integration-style tests use temporary SQLite workspaces, simulated cameras and MySQL driver mocks. The separate Phase 11 browser smoke check exercised appearance and the synthetic dashboard. The selected test command avoids interactive project scripts that may open the webcam, write artifacts or need private local fixtures.

## Workstation smoke test

Hardware trials are opt-in. Start a normal desktop assignment through `dashboard.py`, or run `python test_combined_phone.py` for a standalone trial. Press Q once in a standalone trial. In a scheduled trial, release Q, wait at least 0.75 seconds and press Q again within five seconds. The older `test_combined.py` and `main.py` diagnostics do not run YOLO.

1. Start the Windows workstation as described in the [README](../README.md#setup-and-run). Use an isolated local workspace and synthetic accounts or a consented test session.
2. Schedule an exam for today, close other camera programs, and start the assignment from the candidate account using **No photos**.
3. Confirm the webcam window opens and press **C**. Check that the active countdown pauses and resumes. Let the exam end automatically or test the documented two-step **Q** sequence.
4. Open the session as its assigned examiner. Check its planned, active, calibration, and elapsed durations. Verify any observation appears on the timeline and the evidence list is empty for a no-photo run.
5. Record a synthetic decision, verify that it persists after refresh, and inspect an export. Test the consented branch only with approved input.

### Historical manual measurements

One previously recorded five-minute Windows workstation session provided these measurements. The [Phase 11 record](phase11.md) documents the read-only duration verification.

| Measurement | Observed result |
| --- | ---: |
| Planned exam duration | 300.00 s |
| Active exam duration | 300.05 s |
| Calibration pause | 10.02 s |
| Total elapsed duration | 310.07 s |
| Average webcam FPS | 13.96 |
| Mean phone inference latency | 99.30 ms |
| Recorded frame interruptions | 0 |

Camera FPS measures the main frame loop. Phone latency measures the work done in a completed inference job. The metrics have different denominators because phone inference samples frames separately. No representative hardware comparison, precision, recall, or false-positive rate was established by this run.

## Phone benchmark and false-positive evaluation

```bash
python benchmark_phone.py
python benchmark_phone.py --negatives path/to/approved-phone-free-images
python benchmark_phone.py --pipeline --negatives path/to/approved-phone-free-images
```

To exercise the desktop YOLO11n model on a known positive still image:

```bash
python benchmark_phone.py --phone-image /path/to/known-phone.jpg
```

A first fixture is the [CC0 iPhone 4 front photo by K2025](https://commons.wikimedia.org/wiki/File:IPhone_4_-_front.jpg). Add approved photos of a hand-held or angled phone for more representative coverage. The benchmark checks class 67 and reports confidence through the desktop resize, enhancement, and fallback path. It does not turn a still image into a timeline observation. Live confirmation needs two spatially consistent strong samples. Keep the phone visibly in frame after calibration. Occlusion, small apparent size, edge-on orientation, glare, blur and poor lighting can all cause misses.

The default benchmark warms each YOLO11n and YOLO11s configuration at 416, 640 and 960 input sizes, then times repeated CPU predictions. It flags images where the phone class appears at the candidate threshold. Without supplied images it uses three synthetic negative scenes. The `--pipeline` option exercises alternate-view inference over 24 cycles per image and reports flagged samples. Although its help mentions V3, the implementation imports the current detector. The per-pass flag is separate from a confirmed live episode.

The paired [V3/V4 evaluation script](../evaluate_phone_v4.py) requires the archived `phone_detection_phase5_backup.py` baseline. That file is present in some local workspaces and is absent from a clean tracked checkout. Restore the authorized baseline module before running the paired command.

```bash
python evaluate_phone_v4.py path/to/manifest.csv --model n --size 416 --higher 640 --confirm 0.35
```

Use the manifest headers `path,label,category,frame`. Paths are relative to the manifest. Label phone presence as `1`, absence as `0`, and ambiguity with a blank value. A frame index selects a specific video frame. A whole-clip label must apply across the clip. Include approved negative examples such as wallets, remotes, notebooks, glare, and empty hands. Add positive cases varying object size, position, orientation, and lighting.

The script decodes matching inputs, warms each detector, and reports mean inference latency and presence precision, recall, and F1 for candidates and score-threshold matches. Still images use a fixed offline set of passes. Whole clips use sampled frames. Interpret the output as frame-level presence data, not a localization metric or a live episode false-positive rate. Record dataset composition, hardware, model weights, software versions, thresholds, and sample counts alongside results. Keep test media private.
