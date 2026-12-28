# Computer vision pipeline

The shared implementation is [`monitoring_pipeline.py`](../monitoring_pipeline.py), used by the local [`test_combined_phone.py`](../test_combined_phone.py) entry point and the synthetic [`video_processor.py`](../video_processor.py) WebRTC adapter. It uses pretrained face, hand, and phone models with application-level heuristics. It performs no model training or biometric identity matching.

```mermaid
flowchart LR
    Cam["DirectShow camera on host"] --> Frame["Mirror, resize, and timestamp frame"]
    RTC["Browser WebRTC BGR frames"] --> Frame
    Frame --> Face["MediaPipe face landmarks"]
    Frame --> Hands["MediaPipe hand landmarks"]
    Frame --> Phone["Single CPU YOLO worker"]
    Face --> Cal["Ten-second personal calibration"]
    Cal -. "Centers and tolerances" .-> Geom["Head and gaze ratios with smoothing"]
    Face --> Geom
    Geom --> Rule["Sustained event rules"]
    Face --> Rule
    Hands --> Context["Stable finger-count context"]
    Hands -. "Candidate regions" .-> Phone
    Phone --> Confirm["Spatial and temporal phone confirmation"]
    Rule --> Analytics["Session analytics and review grouping"]
    Context --> Analytics
    Confirm --> Analytics
    Confirm -. "Original associated frame when consented" .-> Evidence["Optional evidence"]
    Rule -. "Eligible consented observation" .-> Evidence
    Analytics --> Review["Human reviewer"]
```

## Capture and landmarks

Frequent finger changes are context observations. The detector does not use that signal to trigger a photo. Consented workstation capture is reserved for eligible phone, sustained head or gaze, absence, and multiple-face observations. The public and hosted institutional browser workspaces keep no webcam stills.

The local entry point requests camera index 0 through DirectShow at 640×480. The browser requests video at up to 640×480 and 15 FPS, decodes BGR frames with PyAV, and discards older queued frames. Both paths mirror and resize frames to 640×480. MediaPipe runs its face landmarker in video mode with up to two faces, and receives increasing millisecond timestamps. The hand landmarker processes video frames and returns landmarks plus hand bounds used by gesture analysis and the phone search. The display overlay is separate from the frame passed to phone inference.

| Signal | Implementation |
| --- | --- |
| Horizontal head direction | [`HeadPose`](../head_pose.py) measures the nose position between the two cheeks. It rejects out-of-frame points and a normalized face width below 0.06. The monitor path uses median smoothing over up to five values. Default left and right cutoffs are 0.40 and 0.60. It estimates horizontal direction through 2D geometry. |
| Horizontal gaze | [`GazeDetector`](../gaze_detection.py) averages each iris's horizontal position relative to the eye corners. Its strict path checks eye width, openness, valid coordinates, and agreement between eyes, with median smoothing over up to seven values. The default center is 0.50 with tolerance 0.05. Missing or unreliable eye geometry can produce unavailable gaze. |
| Face and orientation events | [`ExamMonitor`](../exam_monitor.py) prioritizes face count over head, then gaze. Default sustained thresholds are 5 s for no face, 2 s for multiple faces, and 3 s each for head and gaze deviation. A direction change or a frame gap over 1 s resets the pending interval. Each qualifying interval logs once. |
| Hand and finger context | [`HandTracker`](../hand_tracking.py) estimates raised fingers from joint angles and relative distances. [`GestureAnalyzer`](../gesture_analyzer.py) debounces counts for 0.3 s and tracks stable changes over 10 s. Five or more changes produce frequent movement context. The monitor uses this as context rather than inferring intent from hand movement. |

## Adaptive calibration

Press **C** in the local monitor or select **Calibrate** in the browser, then look steadily at screen center for ten seconds. [`PersonalCalibration`](../personal_calibration.py) samples a single face up to 10 Hz. It requires at least 20 valid samples spanning seven distinct one-second buckets. The median estimates the center. A scaled median absolute deviation estimates spread, which determines tolerance subject to limits. Center and noise gates reject unreliable attempts. Head and gaze update together on success. Failed attempts preserve the prior thresholds.

Session analytics accounts for paused time and records outcomes. The monitor resets pending orientation events, clears phone tracking at the calibration boundary, and pauses the exam countdown. Repeated requests can be blocked for an active attempt or a 30 s cooldown.

## Phone detection

[`phone_detection.py`](../phone_detection.py) runs local YOLO11 weights for COCO class 67 on the CPU. The workstation calls `PhoneDetector("n", 416, higher=640)`. The feature extraction path starts with a full frame and may apply contrast-limited adaptive histogram equalization and gamma correction based on brightness and contrast. When the full frame has no strong match, every third inference cycle can add one fallback pass. [`phone_views.py`](../phone_views.py) selects a hand crop, rotation, tile, previous location, original frame, or higher-resolution full frame and maps the resulting box back to the display coordinates.

- The model candidate floor is **0.15** and the strong-match threshold is **0.35**. The single worker admits one job at a time, with a minimum scheduling interval of about **0.3 s** and a freshness ceiling of **1.2 s**.
- Phase 14B browser trials use the processed-frame acquisition clock for scheduling. If a regular fallback pass produces a strong match, the next independent sample gets one immediate retry of that successful view, when the full-frame pass still lacks a strong match. Each sample retains a maximum of one extra pass. Workstation scheduling is unchanged.
- To confirm a phone, the detector needs two strong votes in its recent four-result history with spatial continuity. The location heuristic uses overlap or a bounded size and translation comparison. A sufficiently long gap from the last strong hit, over **2.5 s**, clears the track.
- The raw model score is retained. The review engine flags phone episodes below **0.50**, missing relevant scores, or flagged uncertain for verification. This review rule is separate from the detector's confirmation gate.
- When possible, the reported span starts at the first strong frame that contributes to confirmation and ends at the last strong matching frame. The confirming frame, processing time, and evidence capture time are recorded independently when present.

Tiny objects, occlusion, reflections, and phone-like objects can still produce missed or incorrect detections. The confidence score is a model output and has no demonstrated calibration to a probability in this workspace.

## Episode aggregation and reviewer priority

[`ReviewEngine`](../review_engine.py) groups compatible same-type records whose spans overlap or have a gap of up to 0.5 s. Its duration is measured interval coverage, excluding gaps. Orientation groups head and gaze as one family. When a confident phone episode overlaps a separate orientation signal, the engine can prioritize it earlier for review. A measured span of at least 8 s can also move an eligible episode earlier. Quality, context, and uncertain phone episodes keep their own label. The priority labels explain where to look first, and the reviewer records the decision.

[`SessionAnalytics`](../session_analytics.py) anchors monotonic offsets to a UTC session start. Average webcam FPS divides processed frames by elapsed session duration. Mean phone latency averages worker processing time across completed inference jobs and can include enhancement and fallback work. The monitor tracks frame intervals over one second and explicit camera interruptions. [Testing and performance methodology](testing.md)
