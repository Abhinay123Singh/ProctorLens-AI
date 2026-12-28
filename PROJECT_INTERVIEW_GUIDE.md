# ProctorLens AI interview guide

## 30-second introduction

I built ProctorLens AI to help examiners review long webcam sessions. It combines MediaPipe landmarks and YOLO phone observations with a timestamped timeline. Candidates can calibrate head and gaze estimates and consent to the camera. Examiners review observations and record decisions. I also built role-based scheduling, report exports, and separate synthetic and institutional deployment paths.

## Two-minute explanation

The project started as an OpenCV workstation monitor. It now has three entry points. The workstation dashboard uses local accounts, SQLite and a webcam attached to the computer. The public Streamlit app runs a synthetic browser trial. The institutional app uses browser video with authenticated assignments and verified TLS MySQL.

The browser sends video with WebRTC. PyAV decodes frames, and the shared pipeline estimates face presence, head direction, gaze and hand movement. A background YOLO worker checks for phones on sampled frames. Ten-second personal calibration estimates a session baseline from usable landmarks. The countdown pauses during calibration. Short or uncertain signals are filtered and related observations are grouped into review episodes. A human reviews those episodes and decides what they mean.

I worked on two failure classes. Camera controls now update in a Streamlit fragment, so a countdown or calibration click can leave the WebRTC component mounted. The interface detects frame stalls and a recovered stream continues the same session. On the data side, MySQL stores a stable session UUID and its observations atomically. A retry after a connection breaks can confirm the original write. I test the browser path with generated video and database recovery against temporary TLS schemas. Physical camera and restrictive-network acceptance require their own evidence.

## Code walkthrough

| Path | What to show |
| --- | --- |
| `dashboard.py`, `dashboard_ui/` | Local portal, report and account views, and browser camera controls |
| `cloud/app.py`, `release_source.py` | Synthetic trial and immutable source revision link |
| `institution/app.py`, `institution/admin.py` | Restricted browser workspace and operator setup |
| `test_combined_phone.py`, `services/monitor.py` | The actual Windows camera entry point and subprocess lock |
| `video_processor.py`, `monitoring_pipeline.py` | WebRTC callback, watchdog, and shared frame analysis |
| `personal_calibration.py`, `head_pose.py`, `gaze_detection.py` | Baseline calculations and signal reliability |
| `hand_tracking.py`, `gesture_analyzer.py`, `phone_detection.py` | Hand landmarks, contextual movement, and bounded asynchronous inference |
| `session_analytics.py`, `review_engine.py` | Monotonic timing, raw events, grouped review episodes, and explanations |
| `services/portal.py`, `services/institution_trials.py` | Account roles, exam assignments, session grants and report scopes |
| `database.py`, `services/institution_db.py`, `verify_mysql.py` | Optional workstation mirror, institutional transactions, and isolated verification |
| `services/report_service.py`, `services/evidence_service.py` | Exports, image consent checks, and scoped evidence retrieval |

The [architecture diagrams](docs/architecture.md), [AI pipeline](docs/ai-pipeline.md) and [database schema](docs/database.md) provide a deeper walkthrough.

## Practice questions and answers

1. **What problem does the project solve?** A long session is hard to review from memory. The application gives an examiner timed observations, calibration context and a place to record an independent decision.
2. **What is a frame in OpenCV?** It is an image represented by a NumPy array. The monitoring pipeline mirrors and resizes the frame, converts colour order when required, and draws the annotated preview.
3. **Why convert BGR to RGB?** OpenCV commonly uses BGR. MediaPipe receives an sRGB image so the channels must be ordered correctly.
4. **What is a landmark?** It is a model-estimated point on a face or hand. The code uses landmark geometry for orientation and gestures.
5. **How do you detect more than one person?** The camera observations use the number of visible faces. A face count provides limited information about people outside the camera view or occluded faces.
6. **How do you estimate gaze?** The pipeline uses iris and eye geometry when the face and eyes provide reliable measurements. Looking away and uncertain gaze are handled separately.
7. **Why calibrate?** A person's centered head and gaze ratios can differ because of anatomy and camera placement. Calibration learns that session's baseline and adjusts the thresholds.
8. **How does calibration reject bad data?** It checks for one visible face, valid landmark geometry and enough samples across different seconds. It checks variability before updating both head and gaze settings.
9. **What happens to the countdown during calibration?** Session analytics tracks the pause from a monotonic clock and subtracts it from active examination time.
10. **What happens when frames stop in calibration?** The interface shows a stall. If the same peer resumes, the calibration is marked interrupted and the exam continues with its existing UUID and timing.
11. **Why use YOLO alongside MediaPipe?** The models provide different outputs. MediaPipe estimates landmarks, and YOLO returns bounding boxes and confidence scores for object detections such as phones.
12. **Does YOLO process every frame?** The phone detector samples frames and runs one inference job at a time. The main pipeline can keep processing landmarks while it waits for that result.
13. **How do you reduce false positives?** The code uses timing thresholds, temporal confirmation, a reliable-gaze path and personal baselines. I report controlled test outcomes rather than an unsupported accuracy rate.
14. **What does a finger movement mean?** It adds context to a timeline. The observation itself has no disciplinary outcome and triggers no automatic evidence capture.
15. **What is an observation episode?** It groups related raw observations while retaining their identifiers, times, and the explanation for their review priority.
16. **What does review priority mean?** It helps an examiner choose what to inspect first. The reviewer records a decision and remarks in the application.
17. **How does the browser send video?** Browser permission creates a media track. `streamlit-webrtc` negotiates a peer connection with aiortc, and PyAV converts incoming video into frames the shared pipeline can use.
18. **What is STUN?** It helps a peer discover a network address that can be reached through NAT. ICE may still find that neither peer has a usable direct path.
19. **When is TURN useful?** It relays traffic when a direct path fails. A selected relay pair and moving annotated video provide different pieces of acceptance evidence.
20. **Where do TURN provider secrets live?** Server-side configuration holds provider API tokens. The browser receives ICE endpoints and the scoped TURN credentials needed to connect.
21. **Why use Streamlit fragments?** Streamlit normally reruns application code after interactions. The controls fragment refreshes the timer and calibration status without remounting the camera on each tick.
22. **How are browser trials isolated?** Each processor owns its timers, calibration state and report UUID. A process accepts one live or initializing examination and returns a busy message to additional attempts.
23. **Why keep capacity at one?** Models, video decoding and encoding share the same CPU and memory. The report shows admission tests for up to five simultaneous attempts with one active processor.
24. **What happens when a candidate closes the tab?** Track-end callbacks and a frame watchdog drive shutdown. The watchdog also ends connections that stop providing frames beyond the allowed gap.
25. **Why keep both SQLite and MySQL?** SQLite supports the local portal and durable retry queue. MySQL holds the optional workstation mirror and, in a separate schema, the hosted institutional workspace.
26. **How do you prevent duplicate database writes?** The workstation mirror uses the stable UUID as a unique key. A transaction claims it, links the legacy numeric session, and inserts observations. A retry confirms the stored snapshot before returning success.
27. **What if a database commit succeeds but the response is lost?** A retry can recover the mirror receipt by UUID. Institutional admission can recover the same claim when the candidate, assignment, UUID and internal grant match.
28. **What went wrong with workstation calibration in Phase 16?** A timestamp variable shadowed the MySQL configuration function. It broke finalization after pressing Calibrate. Renaming the timestamp and testing the calibrated finish path fixed it.
29. **What did Phase 17 find about the video disappearing?** The UI could still show active monitoring with stale frames, and a database access check could block frame callbacks. I added stall detection, moved the check outside the frame lock, and verified video continuity locally. The precise cause of the earlier hosted symptom still needs a live reproduction.
30. **How are accounts protected?** Passwords use Argon2id, login attempts are rate limited, and expiring session tickets are stored as digests. Services check roles and report scope when accessing data.
31. **Can an examiner download any report by guessing its UUID?** Institutional queries apply the examiner's assignment scope and authorization before loading a report. The ID alone does not grant access.
32. **How are evidence and reports handled?** Local photographs require consent and authorized session access. Browser trials retain report data without saved photographs or video. The institutional dashboard exports JSON, CSV, XLSX and PDF.
33. **How do you test without a physical webcam?** Browser tests generate tracks, inspect decoded annotated frames and verify peer cleanup. Synthetic landmark fixtures exercise calibration and observation logic separately.
34. **What remains before a production release?** Verify the exact hosted revision and real camera use across networks, resolve the dependency advisory, and validate any institutional hosting and persistence under restricted access. [Final acceptance report](PHASE_17_FINAL_REPORT.md)
