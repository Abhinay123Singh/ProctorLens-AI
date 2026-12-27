# Interview preparation guide

## 30-second introduction

I built ProctorLens AI, a local examination monitoring and review system. It uses MediaPipe landmarks and YOLO11 phone detection to record timestamped observations from a workstation webcam. Candidates can decline photos, and examiners review the timeline and save decisions with an audit history. The project combines computer vision, asynchronous inference, a role-scoped SQLite workspace, and a synthetic Streamlit demo.

## Two-minute technical explanation

The browser handles scheduling, access, and review. A candidate selects an eligible assignment, chooses whether to allow photography, and starts a separate OpenCV process. The child checks authorization and camera readiness before reserving a session. OpenCV supplies timed frames. MediaPipe landmarks feed head, gaze, and hand geometry, while YOLO processes sampled frames on a single CPU worker. A short calibration estimates personal head and gaze baselines and pauses the exam clock.

The signals become observations only when the relevant timing or confirmation rules pass. Phone tracking uses both location continuity and recent strong results. Measurements carry monotonic offsets tied to a UTC start time. Review analytics combine related records, preserve measured duration, and order what a human should inspect. The evidence writer stores only eligible, consented frames. SQLite owns the local assignment, consent, and review audit, while raw JSON and CSV preserve the observation data. MySQL is an optional transactional mirror with a separate session key.

The Phase 11 suite passed 82 tests with temporary workspaces and simulated camera and MySQL paths. One actual workstation run averaged 13.96 camera FPS and 99.30 ms phone inference latency. These figures describe throughput on that run. Labeled accuracy evaluation and authenticated live MySQL validation are still open.

## Architecture and module walkthrough

| Module | What to explain |
| --- | --- |
| `dashboard.py`, `dashboard_ui/` | Streamlit entry point, synthetic demo, role-specific pages, and report views |
| `services/access.py`, `services/portal.py`, `services/registry.py` | Local request gate, ticket and role checks, and the SQLite workspace |
| `services/monitor.py`, `test_combined_phone.py` | Camera process ownership, launch payload, capture, timing, and finalization |
| `head_pose.py`, `gaze_detection.py`, `personal_calibration.py` | Landmark geometry, median smoothing, and robust personal baselines |
| `hand_tracking.py`, `gesture_analyzer.py`, `exam_monitor.py` | Finger geometry and motion context, plus sustained face and orientation rules |
| `phone_detection.py`, `phone_views.py` | CPU inference worker, alternate views, coordinate restoration, and tracking |
| `review_engine.py`, `session_analytics.py` | Episodes, interval coverage, review priorities, and raw reports |
| `evidence_capture.py`, `services/evidence_service.py` | Consent, bounded writing, safe references, and dynamic previews |
| `database.py`, `services/data_service.py`, `services/report_service.py` | Transactional mirror, normalized report view, and export formats |

Two good examples of engineering trade-offs are associating an asynchronous phone result with its original input frame and handling a failed MySQL transaction without misrepresenting the local session as remotely saved. [Architecture](architecture.md) · [AI pipeline](ai-pipeline.md) · [Database design](database.md)

## 40 project interview questions and answers

### Architecture and application

1. **What problem does ProctorLens AI solve?** It helps an examiner reconstruct a timed exam from observations, optional evidence, and a decision history when continuous manual monitoring is impractical.
2. **What does the current system deliver?** A Windows host-camera workflow with accounts, assignments, monitoring, review, and exports, plus a synthetic Streamlit dashboard for demonstrations.
3. **What is the main entry point?** Run `dashboard.py` with Streamlit. It invokes `test_combined_phone.py` as the OpenCV monitor subprocess for an eligible candidate run.
4. **Why use a subprocess?** It gives the camera and desktop OpenCV window an independent lifecycle, while browser reruns can continue serving the dashboard.
5. **How does the process get permission to start?** The portal verifies the candidate and assignment. The launcher sends a request to the child over stdin, and the child validates it and checks camera readiness before reserving the run.
6. **How do you prevent simultaneous camera use?** The monitor keeps a host file lock open for the lifetime of the process. It also releases its camera and model resources on shutdown.
7. **What happens when the camera fails mid-run?** Finalization records the interruption, closes resources, and saves the local session when possible. The dashboard surfaces the monitor's error state.
8. **Can a remote user supply their browser webcam?** The active monitor uses DirectShow to open the camera attached to the Windows host. A production browser-camera path would require a separate integration and validation.

### Computer vision and ML

9. **How do you identify face visibility?** A MediaPipe face landmarker processes video frames, and the monitor classifies zero faces and multiple faces as monitoring-quality observations after sustained thresholds.
10. **How is head direction estimated?** It measures horizontal nose position relative to cheek landmarks and median-smooths recent ratios. That yields a left, forward, or right classification.
11. **How do you estimate gaze?** Compute an iris-to-eye-corner ratio for each eye, reject unreliable geometry, average the pair, and apply a short median filter before comparing against the baseline.
12. **Why use a personal baseline?** Neutral geometry varies with posture, camera placement and the person. Calibration personalizes the center and tolerance from a brief stable sample.
13. **Why use median and MAD?** They reduce the influence of isolated extreme samples. Sample count, coverage, center, and noise gates still reject poor calibration.
14. **When does calibration update its thresholds?** Only after the ten-second attempt passes its quality checks. Both head and gaze update together.
15. **How do you estimate finger states?** Joint angles and distances approximate raised fingers. Stable changes over the rolling time window are context for review.
16. **Which class does YOLO predict here?** The worker requests COCO class 67 for phones using local YOLO11 weights on the CPU.
17. **Why use multiple views?** Rotation, scale, and small objects can make a single full-frame pass miss candidates. The scheduler adds at most one fallback on an eligible cycle.
18. **How do you recover coordinates from a crop or rotation?** The view helper reverses the transform and offset, then validates the resulting full-frame box.
19. **What is the distinction between candidate and confirmed phone thresholds?** A 0.15 floor returns candidates. A strong result requires 0.35, and a phone event also needs two recent strong votes with spatial continuity.
20. **How does the detector limit false alerts?** It requires temporal agreement and location continuity, drops stale results, and makes low-confidence episodes visible for verification. These mechanisms still require evaluation against labeled data.
21. **What happens when inference is slower than capture?** There is one worker and at most one outstanding job. The display thread continues, and stale results can be discarded.
22. **Why use frame time independently of result time?** Processing completion can lag acquisition. Frame time defines the observed span, while processing and capture timestamps describe different steps.
23. **How do you handle conditions such as glare and poor lighting?** Conditional luminance enhancement and bounded alternate views help search, while camera quality signals and manual review preserve context when the input is unreliable.
24. **How is review priority determined?** It considers observation family, uncertainty, measured duration, and overlap with a distinct family. The displayed explanation helps a reviewer understand the ordering.

### Data, access and privacy

25. **Why use both SQLite and MySQL?** SQLite owns workstation state and access. MySQL optionally mirrors completed sessions and observations for a pre-existing schema.
26. **Which tables link a candidate to a completed run?** `candidates` and `roster` establish the person. `schedule` and `assignments` link the exam. `runs` associates the assignment with the `exams` snapshot and completion metadata.
27. **Why keep raw observations in reports?** They preserve detector measurements and evidence references separately from mutable review decisions. The portal combines them with the audit for the authorized view.
28. **What is stored when someone changes a review decision?** A new SQLite audit row stores the session, episode, state, remarks, signed-in reviewer and UTC timestamp. The newest row supplies the displayed decision.
29. **How are passwords stored?** The portal stores Argon2id hashes. The administrator setup asks for the password interactively without passing it on the command line.
30. **How do login sessions expire?** The application stores a digest of a random token and checks an eight-hour absolute expiry and a 30-minute idle expiry. Logout expires the ticket.
31. **How do you enforce examiner scope?** Service functions validate the ticket and role and use assignment relationships to determine which reports, reviews and evidence references the examiner can access.
32. **How is photo consent applied?** Consent gates automatic image writing, is recorded with the run, and is checked before linked evidence is returned. Observations continue when photos are declined.
33. **How do you handle evidence paths?** Evidence must be a valid relative reference under the same session folder. The resolver validates it before opening or generating a preview.
34. **What happens if the MySQL mirror fails?** The transaction attempts rollback, the connection closes, and the local report records an unconfirmed mirror. Local session identity uses its own UUID.

### Verification, performance and trade-offs

35. **How do you measure FPS and latency?** Camera FPS divides counted frames by elapsed session time. Phone latency averages completed worker jobs, including eligible preprocessing and fallback work.
36. **What did the automated tests verify?** The 82-test selection covers geometry, calibration, temporal logic, reporting, access, consent, and integrations using temporary SQLite and simulated hardware or driver responses.
37. **What did the manual workstation run establish?** It recorded a timed exam with 13.96 average camera FPS and 99.30 ms mean phone inference latency. These are single-run operational measurements.
38. **How would you measure false positives?** Build a private labeled manifest with representative positives and negatives, compare both versions on the same frames, and report results by category, then test confirmation at the episode level.
39. **What is the hardest data consistency issue?** Identity and time cross several boundaries. Monotonic offsets preserve duration, UTC records order known instants, and mirror identity plus separate IDs prevents accidental joins when local and MySQL numeric keys coincide.
40. **What would you prioritize next?** Validate live MySQL on a dedicated schema, collect a consented evaluation set, define evidence retention, and assess a browser-camera design separately from the existing host-camera workflow.
