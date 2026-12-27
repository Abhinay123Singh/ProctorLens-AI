# Development history

The available Git history is a single release commit. The reconstruction below uses current modules, surviving local snapshots, named tests, and phase notes. **Reconstructed** means the artifacts suggest a sequence but cannot establish the full phase assignment. A current test establishes its observed coverage. It does not establish when the test was first run.

## Phase 1 — Camera and face count

**Reconstructed.**

- **Objective and problem.** Open a local webcam and distinguish one face, no face, and multiple faces.
- **Implementation, tools, and modules.** [`main.py`](../main.py) drives OpenCV capture and overlays status. [`face_detection.py`](../face_detection.py) applies a frontal-face Haar cascade to grayscale input.
- **Input, output, and challenge.** Webcam frames produce face boxes and counts. The prototype handles camera-open failure and releases the device when it exits.
- **Testing, outcome, and handoff.** The webcam and face prototypes are available for manual inspection. A phase-specific execution record is unavailable. Face visibility and framing led naturally to landmark-based measurements.

## Phase 2 — Facial landmark measurements

**Reconstructed. The exact boundary between Phases 2 and 3 is unverified.**

- **Objective and problem.** Add geometric signals beyond a face rectangle.
- **Implementation, tools, and modules.** [`facial_landmarks.py`](../facial_landmarks.py) wraps the MediaPipe Tasks face landmarker in video mode. [`test_landmarks.py`](../test_landmarks.py) shows a standalone landmarker camera experiment. The time at which the current Tasks implementation replaced any earlier code is unverified.
- **Input, output, and challenge.** RGB frames produce normalized landmark coordinates for visual inspection. Eye and face geometry depend on landmark availability and visibility.
- **Testing, outcome, and handoff.** The landmark scripts provide manual checks. Archived phase results are unavailable. Landmark ratios are the inputs for the later orientation and gaze modules.

## Phase 3 — Integrated orientation and sustained events

**Partially reconstructed from Phase 3-named snapshots.**

- **Objective and problem.** Turn continuous face, head, and eye signals into a small set of examination observations.
- **Implementation, tools, and modules.** The local Phase 3 snapshots of head pose, gaze, exam monitor, and the combined runner are consistent with the current separation in [`head_pose.py`](../head_pose.py), [`gaze_detection.py`](../gaze_detection.py), and [`exam_monitor.py`](../exam_monitor.py). OpenCV and MediaPipe supply the frames and points. Ratios and sustain timers form events.
- **Input, output, and challenge.** Landmark estimates and elapsed time produce status overlays and observations. Sustained thresholds and one record per event reduce repeated alerts from consecutive frames.
- **Testing, outcome, and handoff.** Combined and monitor scripts survive as manual tests. Original phase results are unavailable. The combined loop became the integration point for hand and object signals.

## Phase 4 — Hand context and session reporting

**Reconstructed. Exact scope and ordering are unverified.**

- **Objective and problem.** Add context for hand movement and make observation logs inspectable after a run.
- **Implementation, tools, and modules.** Local pre-gesture and database-era snapshots support this portion of the sequence. [`hand_tracking.py`](../hand_tracking.py) uses MediaPipe hand landmarks. [`gesture_analyzer.py`](../gesture_analyzer.py) debounces finger counts. [`report_generator.py`](../report_generator.py) and [`event_timeline.py`](../event_timeline.py) show legacy CSV and timeline output. An early adapter appears in local snapshots. Its first integration phase is unverified.
- **Input, output, and challenge.** Hand landmarks produce finger state and time-window context. Logged observations produce reports. Stabilizing finger counts addresses transient landmark jitter.
- **Testing, outcome, and handoff.** The hand, report, and timeline scripts remain as manual experiments. No Phase 4 result is verified. Hand regions later provide a bounded search region for phone inference.

## Phase 5 — Phone detection and tracking

**Partially reconstructed from the local Phase 5 detector and combined-runner snapshots.**

- **Objective and problem.** Detect phones with a bounded compute budget and limit isolated detections.
- **Implementation, tools, and modules.** The preserved Phase 5 detector is used as the V3 baseline by [`evaluate_phone_v4.py`](../evaluate_phone_v4.py). It sits in the lineage of the current OpenCV and Ultralytics pipeline in [`phone_detection.py`](../phone_detection.py).
- **Input, output, and challenge.** Webcam frames yield boxes, model scores, and confirmed phone observations. Alternate views address orientation and scale, and temporal association limits isolated alerts.
- **Testing, outcome, and handoff.** [`test_phone_v3.py`](../test_phone_v3.py) exercises geometry and temporal behavior in the current suite. No historical benchmark is verified. The V3 baseline enables a later paired V4 comparison.

## Phase 6 — Adaptive monitoring and evaluation

**Reconstructed from the Phase 6 snapshot and the adaptive, V3, and V4 modules. Exact release boundaries are unverified.**

- **Objective and problem.** Adapt to individual viewing geometry and improve robustness under poor lighting or difficult phone positions.
- **Implementation, tools, and modules.** [`personal_calibration.py`](../personal_calibration.py) uses median and MAD for session-specific head and gaze thresholds. [`phone_views.py`](../phone_views.py) and the detector support conditional enhancement and alternate views. [`evaluate_phone_v4.py`](../evaluate_phone_v4.py) compares both implementations on the same decoded input.
- **Input, output, and challenge.** Neutral calibration samples produce bounded thresholds. Frame sequences produce model scores and time spans. Noise gates protect calibration and a single worker bounds inference work.
- **Testing, outcome, and handoff.** [Calibration tests](../test_personal_calibration.py) and [V4 tests](../test_phone_v4.py) cover the surviving behavior. No labeled improvement figure is verified. Stable event timing feeds later evidence association and review analytics.

## Phase 7 — Evidence, analytics, and review episodes

**Supported by the Phase 7 snapshot and named regression suite.**

- **Objective and problem.** Preserve review context while limiting optional image capture and redundant records.
- **Implementation, tools, and modules.** [`evidence_capture.py`](../evidence_capture.py) uses an opt-in bounded JPEG writer. [`session_analytics.py`](../session_analytics.py) holds timed measurements and [`review_engine.py`](../review_engine.py) groups observations into episodes.
- **Input, output, and challenge.** Timed observations and consented frames produce JSON, a review timeline CSV, and optional JPEG references. The worker association, cooldown, and safe paths limit incorrect or excessive evidence writes.
- **Testing, outcome, and handoff.** [`test_phase7.py`](../test_phase7.py) checks consent, worker association, cooldown, missing evidence, and legacy exports. These separate artifacts enable dashboard ingestion.

## Phase 8 — Dashboard and synthetic demo

**Supported by the Phase 8 notes and tracked screenshots.**

- **Objective and problem.** Make sessions, evidence, and reviews easier to inspect outside the camera window.
- **Implementation, tools, and modules.** Streamlit, pandas, and Plotly present synthetic and local session views through [`dashboard.py`](../dashboard.py), the [dashboard UI](../dashboard_ui/), and the [services](../services/).
- **Input, output, and challenge.** Local reports or synthetic fixtures feed overview cards, session and evidence views, and review exports. Mode separation keeps the demo free of local records.
- **Testing, outcome, and handoff.** [`test_dashboard.py`](../test_dashboard.py) covers viewer behavior and access boundaries. The [archive gallery](phase8/README.md) shows desktop and mobile views. Phase 9 adds authenticated roles and scoped review.

## Phase 9 — Accounts and assigned examinations

**Supported by the Phase 9 tests and surviving pre-edit backups.**

- **Objective and problem.** Replace a workstation-only review workflow with authenticated administrator, examiner, and candidate actions.
- **Implementation, tools, and modules.** [`portal.py`](../services/portal.py), [`accounts.py`](../dashboard_ui/accounts.py), and [`setup_admin.py`](../setup_admin.py) add Argon2id, expiring tickets, role scope, and SQLite-backed schedules. The phase evidence also covers Excel exports.
- **Input, output, and challenge.** Credentials and schedules produce role-scoped sessions and dated assignments. Existing candidate, assignment, and review references must stay linked through account updates.
- **Testing, outcome, and handoff.** [`test_phase9.py`](../test_phase9.py) covers hashing, access, assignments, email synchronization, rollback, and workbook output. Phase 10 refines timing, calibration, and review presentation.

## Phase 10 — Calibration timing and reporting clarity

**Supported by the Phase 10 tests and Phase 11 baseline notes.**

- **Objective and problem.** Separate calibration from active exam time and make event timing and evidence clearer to reviewers.
- **Implementation, tools, and modules.** [`session_analytics.py`](../session_analytics.py), [`sessions.py`](../dashboard_ui/sessions.py), and [`report_service.py`](../services/report_service.py) carry calibration attempts, timestamp fields, evidence previews, and report rendering. Review controls support pending and reviewed items.
- **Input, output, and challenge.** Monotonic offsets and a wall-clock anchor produce session-relative timings and aware timestamps. Preserving naive legacy clock values avoids inventing timezone data.
- **Testing, outcome, and handoff.** [`test_phase10.py`](../test_phase10.py) covers timer pauses, repeat calibration, time conversion, and consent previews. Phase 11 hardens finalization and fixes export ambiguities.

## Phase 11 — Stabilization and verification

**Supported by the [verification record](phase11.md) and Phase 11 regression suite.**

- **Objective and problem.** Stabilize camera cleanup, mirror handling, evidence consent, reporting, and synthetic deployment.
- **Implementation, tools, and modules.** The monitor and [`database.py`](../database.py) use independent UUID and MySQL IDs and transactional mirror writes. [`data_service.py`](../services/data_service.py) and the dashboard expose separate durations and preserve review history. Streamlit's native appearance selector controls the documented themes.
- **Input, output, and challenge.** A finalized session creates local artifacts and optionally a mirror transaction. Reused numeric IDs, unsuccessful writes, and conflicting consent flags are handled explicitly.
- **Testing, outcome, and handoff.** [`test_phase11.py`](../test_phase11.py) and related suites contributed to 82 passing tests. Headless Chrome exercised the synthetic dashboard. Live MySQL authentication and remote browser monitoring remain unverified or unsupported. The portfolio documentation consolidates these results and their limits.
