# Testing and performance

## Automated suites

Run from the repository root with the full Python dependencies installed. Place `yolo11n.pt` in the project root. Some tests patch model loading but the detector still checks for the weight file before constructing the model.

```bash
python -B -m unittest -v test_phase12 test_phase11 test_phase10 test_phase9 test_dashboard test_personal_calibration test_phase7 test_phone_v3 test_phone_v4 test_review_engine test_session_analytics
python -m pip check
```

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

The default benchmark warms each YOLO11n and YOLO11s configuration at 416, 640 and 960 input sizes, then times repeated CPU predictions. It flags images where the phone class appears at the candidate threshold. Without supplied images it uses three synthetic negative scenes. The `--pipeline` option exercises alternate-view inference over 24 cycles per image and reports flagged samples. Although its help mentions V3, the implementation imports the current detector. The per-pass flag is separate from a confirmed live episode.

The paired [V3/V4 evaluation script](../evaluate_phone_v4.py) requires the archived `phone_detection_phase5_backup.py` baseline. That file is present in some local workspaces and is absent from a clean tracked checkout. Restore the authorized baseline module before running the paired command.

```bash
python evaluate_phone_v4.py path/to/manifest.csv --model n --size 416 --higher 640 --confirm 0.35
```

Use the manifest headers `path,label,category,frame`. Paths are relative to the manifest. Label phone presence as `1`, absence as `0`, and ambiguity with a blank value. A frame index selects a specific video frame. A whole-clip label must apply across the clip. Include approved negative examples such as wallets, remotes, notebooks, glare, and empty hands. Add positive cases varying object size, position, orientation, and lighting.

The script decodes matching inputs, warms each detector, and reports mean inference latency and presence precision, recall, and F1 for candidates and score-threshold matches. Still images use a fixed offline set of passes. Whole clips use sampled frames. Interpret the output as frame-level presence data, not a localization metric or a live episode false-positive rate. Record dataset composition, hardware, model weights, software versions, thresholds, and sample counts alongside results. Keep test media private.
