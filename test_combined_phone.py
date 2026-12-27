import sys
import json
from contextlib import ExitStack
from pathlib import Path

workspace_request = None
if __name__ == "__main__":
    from services.monitor import acquire
    camera_lock = acquire(Path(__file__).resolve().parent)
    if not camera_lock:
        raise SystemExit("An examination is already running.")
    if "--workspace" in sys.argv:
        workspace_request = json.load(sys.stdin)
        from services import portal
        root = Path(__file__).resolve().parent
        auth = (root,workspace_request["token"],workspace_request["aid"])
        workspace_request["profile"] = portal.prepare(*auth)

def run_monitor():
    """Initialize hardware only on an explicit monitoring run."""
    with ExitStack() as resources:
        monitor(resources)


def monitor(resources):
    import cv2
    import time
    import csv
    import numpy as np
    import mediapipe as mp

    from datetime import datetime, timezone
    from mediapipe.tasks.python import BaseOptions, vision

    from head_pose import HeadPose
    from gaze_detection import GazeDetector
    from exam_monitor import ExamMonitor
    from personal_calibration import PersonalCalibration
    from session_analytics import SessionAnalytics
    from report_generator import ReportGenerator
    from hand_tracking import HandTracker
    from gesture_analyzer import GestureAnalyzer
    from phone_detection import PhoneDetector
    from event_timeline import EventTimeline
    from evidence_capture import EvidenceCapture
    from database import mirror_once
    from services.data_service import durations
    root = Path(__file__).resolve().parent
    # Load face detection model
    model_path = (
        Path(__file__).parent
        / "models"
        / "face_landmarker.task"
    )

    options = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(
            model_asset_path=str(model_path)
        ),
        running_mode=vision.RunningMode.VIDEO,
        num_faces=2
    )

    detector = vision.FaceLandmarker.create_from_options(
        options
    )
    resources.callback(detector.close)


    # Initialize all modules
    head_pose = HeadPose()
    gaze_detector = GazeDetector()
    exam_monitor = ExamMonitor()
    calibration = PersonalCalibration(head_pose, gaze_detector)
    report_generator = ReportGenerator()

    tracker = HandTracker()
    resources.callback(tracker.close)
    analyzer = GestureAnalyzer()

    phone_detector = PhoneDetector("n", 416, higher=640)
    phone_cleanup = resources.enter_context(ExitStack())
    phone_cleanup.callback(phone_detector.close)
    # Remove any category here to exclude it from automatic capture.
    CAPTURE_TYPES = {"Phone Detected", "Head Deviation", "Gaze Deviation",
                     "Multiple Faces", "No Face"}
    CAPTURE_COOLDOWN = 3
    CAPTURE_LIMIT = 100
    ANNOTATE = False
    candidate_name = (workspace_request["profile"]["candidate"] if workspace_request
                      else input("Enter Candidate Name: ").strip() or "Test Candidate")

    print("Optional local webcam photos for human review: confirmed phone, sustained")
    print("head/gaze deviation, absence or multiple faces. No desktop capture or upload.")
    print("Stored in evidence/ until manually removed. You can continue without photos.")
    try:
        consent = workspace_request["consent"] is True if workspace_request else input("Allow automatic webcam evidence this session? Type YES to opt in: ").strip() == "YES"
    except EOFError:
        consent = False

    # Start camera
    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    camera_cleanup = resources.enter_context(ExitStack())
    camera_cleanup.callback(camera.release)

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    if not camera.isOpened():
        raise RuntimeError("Camera readiness failed")
    if workspace_request:
        ready, frame = camera.read()
        if not ready or frame is None:
            raise RuntimeError("Camera readiness failed")
    start_time = time.monotonic()
    analytics = SessionAnalytics(None, start_time, cooldown=30)
    evidence_capture = EvidenceCapture(analytics.session_id, consent=consent,
                                       phone_min=phone_detector.confirm_threshold,
                                       enabled_types=CAPTURE_TYPES, cooldown=CAPTURE_COOLDOWN,
                                       limit=CAPTURE_LIMIT, annotate=ANNOTATE)
    resources.callback(evidence_capture.close)
    if workspace_request:
        snapshot = portal.prepare(*auth,analytics.session_id,consent)
        confirm_until = last_q = 0
    if evidence_capture.enabled:
        phone_detector.on_confirmation = evidence_capture.phone
    last_timestamp = -1

    window_name = "ProctorLens AI - Examination"

    print("ProctorLens AI Started")
    print("C: Calibrate")
    print("Q: Exit")


    end_reason = "Monitoring error"
    camera_failed_at = None
    try:
        camera_cleanup.callback(cv2.destroyAllWindows)

        cv2.namedWindow(
            window_name,
            cv2.WINDOW_NORMAL
        )

        cv2.resizeWindow(window_name, 1120, 480)

        while True:

            now = time.monotonic()
            if workspace_request and not portal.remaining(
                    start_time + analytics.paused_at(now), snapshot["minutes"], now):
                end_reason = "Time limit reached"
                break
            success, frame = camera.read()

            if not success or frame is None:
                print("Camera frame unavailable")
                end_reason = "Camera frame unavailable"
                camera_failed_at = time.monotonic()
                break

            frame_stamp = time.monotonic()
            captured_at = datetime.now(timezone.utc) if consent else None
            analytics.frame(frame_stamp)
            frame = cv2.flip(frame, 1)
            frame = cv2.resize(frame, (640, 480))

            height, width = frame.shape[:2]

            # Generate timestamp
            timestamp = int(
                (time.monotonic() - start_time) * 1000
            )

            timestamp = max(
                timestamp, last_timestamp + 1
            )

            last_timestamp = timestamp

            # -----------------------------
            # FACE DETECTION
            # -----------------------------

            rgb_frame = cv2.cvtColor(
                frame, cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=rgb_frame
            )

            result = detector.detect_for_video(
                mp_image, timestamp
            )

            faces = result.face_landmarks
            face_count = len(faces)

            gaze = "Gaze Unavailable"
            calibrating = calibration.active
            if calibrating:
                calibration.update(faces, time.monotonic())
                if not calibration.active:
                    outcome = "success" if calibration.success else "failed"
                    analytics.resume(time.monotonic(), outcome, calibration.message)
            if face_count != 1:
                head_pose.reset()

            if calibrating:
                face_status = "Look at center, eyes open" if face_count == 1 else "Need exactly one face"
                gaze = "Sampling" if calibration.active else "Sampling finished"

            elif face_count == 0:

                face_status = "No Face Detected"
                gaze_detector.reset()

            elif face_count > 1:

                face_status = "Multiple Faces Detected"
                gaze_detector.reset()

            else:

                landmarks = faces[0]

                face_status = head_pose.detect_direction(
                    landmarks, smooth=True
                )

                if face_status == "Looking Forward":

                    gaze = gaze_detector.detect_gaze(
                        landmarks, strict=True
                    )

                else:

                    gaze_detector.reset()
                    gaze = "Gaze Uncertain"

            # -----------------------------
            # HAND DETECTION
            # -----------------------------

            # HandTracker draws on its input. Keep a clean view for YOLO.
            display, hands = tracker.detect_hands(frame.copy(), timestamp)
            original = frame
            if not calibrating:
                phone_detector.detect_phone(original, hands, captured_at=captured_at, frame_stamp=frame_stamp)
            frame = display

            total_fingers = sum(
                hand["finger_count"]
                for hand in hands
            )

            # -----------------------------
            # GESTURE ANALYSIS
            # -----------------------------

            if hands and not calibrating:

                gesture_result = analyzer.update(
                    total_fingers
                )

                changes = gesture_result["changes"]
                pattern = gesture_result["pattern"]
                gesture_status = gesture_result["status"]

            else:

                analyzer.reset()

                changes = 0
                pattern = []
                gesture_status = "No Hand Visible"

            # Draw facial landmarks
            for landmarks in faces:

                for landmark in landmarks:

                    if not (0 <= landmark.x <= 1 and 0 <= landmark.y <= 1):
                        continue
                    x = int(landmark.x * width)
                    y = int(landmark.y * height)

                    cv2.circle(
                        frame,
                        (x, y),
                        1,
                        (0, 255, 0),
                        -1
                    )

            # Draw phone bounding boxes
            frame = phone_detector.draw_boxes(frame)

            # -----------------------------
            # EXAM MONITORING
            # -----------------------------

            previous_warnings = len(exam_monitor.events)
            monitor_status, duration = exam_monitor.monitor(
                face_status,
                gaze,
                face_count,
                calibrating=calibrating
            )
            if not calibrating:
                analytics.observe(exam_monitor, duration, gesture_status, time.monotonic())
            if evidence_capture.enabled and len(exam_monitor.events) > previous_warnings:
                evidence_capture.submit(f"exam-{len(exam_monitor.events)}",
                                        exam_monitor.events[-1]["event"], original,
                                        frame_stamp, captured_at)

            now = time.monotonic()
            adjusted_start = start_time + analytics.paused_at(now)
            elapsed = int(now - adjusted_start)

            if workspace_request:
                elapsed = portal.remaining(adjusted_start,snapshot["minutes"],now)
            minutes = elapsed // 60
            seconds = elapsed % 60

            timer = f"{minutes:02d}:{seconds:02d}"

            # -----------------------------
            # INFORMATION PANEL
            # -----------------------------

            panel = np.full(
                (480, 480, 3),
                (30, 30, 30),
                dtype=np.uint8
            )

            green = (0, 255, 0)
            white = (255, 255, 255)
            yellow = (0, 255, 255)
            orange = (0, 165, 255)

            phone_color = (
                green
                if phone_detector.status == "No Phone Detected"
                else orange
            )

            monitor_color = (
                green
                if monitor_status.startswith("Normal")
                else orange
            )

            wait = analytics.next_allowed - time.monotonic()
            calibration_text = calibration.message
            if wait > 0:
                calibration_text = calibration_text.split(".")[0] + f" | C in {wait:.0f}s"
            lines = [
                ("PROCTORLENS AI | Evidence " + ("ON" if evidence_capture.enabled else "OFF"),
                 orange if evidence_capture.enabled else green),
                (("Paused: " if calibration.active else
                  "Remaining: " if workspace_request else "Exam time: ")+timer, white),
                (calibration_text, orange if calibration.message.startswith("Failed") else yellow),
                ("--- FACE ANALYSIS ---", yellow),
                (f"Faces: {face_count}", white),
                (face_status, white),
                (gaze, white),
                ("--- HAND ANALYSIS ---", yellow),
                (f"Hands: {len(hands)}", white),
                (f"Total Fingers: {total_fingers}", white),
                (f"Finger Changes: {changes}", white),
                (f"Pattern: {pattern[-6:]}", white),
                (gesture_status, white),
                ("--- PHONE V4 ---", yellow),
                *((line, phone_color) for line in phone_detector.debug_lines(
                    analytics.frames / max(time.monotonic() - start_time, 0.001))),
                ("--- EXAM MONITOR ---", yellow),
                (monitor_status, monitor_color),
                (
                    f"Warnings: {exam_monitor.warning_count}",
                    orange
                ),
                ("All observations require human review", yellow)
            ]

            for index, (text, color) in enumerate(lines):

                cv2.putText(
                    panel,
                    text,
                    (15, 19 + index * 21),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.52,
                    color,
                    1,
                    cv2.LINE_AA
                )

            combined_frame = np.hstack(
                (frame, panel)
            )

            if workspace_request and time.monotonic()<confirm_until:
                cv2.putText(combined_frame,"Press Q again to end examination",(20,42),
                            cv2.FONT_HERSHEY_SIMPLEX,0.8,(0,200,255),2)
            cv2.imshow(
                window_name,
                combined_frame
            )

            key = cv2.waitKey(1) & 0xFF
            try:
                visible = cv2.getWindowProperty(window_name, cv2.WND_PROP_VISIBLE)
            except cv2.error:
                visible = -1
            if visible < 1:
                end_reason = "Camera window closed"
                break

            if key in (ord("c"), ord("C")):
                requested = time.monotonic()
                if workspace_request and not portal.remaining(
                        start_time + analytics.paused_at(requested),snapshot["minutes"],requested):
                    end_reason = "Time limit reached"
                    break
                if analytics.request(requested):
                    calibration.start(requested)
                    phone_detector.pause_tracking()
                    exam_monitor.reset_pending()

            elif key in (ord("q"),ord("Q")):
                pressed = time.monotonic()
                if not workspace_request or (pressed < confirm_until and pressed - last_q >= 0.75):
                    end_reason = "Ended by user"
                    break
                if pressed >= confirm_until:
                    confirm_until = pressed + 5
                last_q = pressed

    finally:

        session_end = camera_failed_at if camera_failed_at is not None else time.monotonic()
        if camera_failed_at is not None:
            analytics.records.append(dict(event="Camera interruption",
                                          start_s=session_end - start_time, duration=None))
        try:
            camera_cleanup.close()
        except Exception as error:
            print("Camera cleanup failed",type(error).__name__)
        try:
            phone_cleanup.close()
            phone_detector.save_diagnostics(root / "reports")
        except Exception as error:
            print("Final phone inference failed", error)
        try:
            resources.close()
        except Exception as error:
            print("Monitoring resource cleanup failed", error)

        print("Saved evidence:", len(evidence_capture.files), "Skipped/failed:", len(evidence_capture.failures))
        try:
            summary = analytics.finish(session_end, phone_detector, evidence=evidence_capture,
                                       include_first_hit=True)
            summary["automatic_evidence_consent"] = consent
            summary["end_reason"] = end_reason
            if workspace_request:
                summary.update(snapshot)
                summary["reviewer_remarks"] = []
                summary["evidence_references"] = sorted({r for e in summary["timeline"]
                                                         for r in (e.get("evidence") or [])})
            timing = durations(summary)
            summary.update(planned_duration_s=timing["planned_duration_s"], active_duration_s=timing["active_duration_s"])
            # Project the same finalized rows into each legacy exporter.
            exam_rows = [r for r in summary["observations"] if r["event_id"].startswith("exam-")]
            phone_rows = [r for r in summary["observations"] if r["event_id"].startswith("phone-")]
            print("Analytics observations including context:", summary["raw_event_count"])
            summary.update(mirror_once(root,summary,candidate_name,exam_monitor.warning_count,len(phone_rows)))
            print("MySQL:", {"saved": "Mirror committed", "failed": "Mirror could not be confirmed",
                             "local": "Local report mode"}[summary["mysql_status"]])
            try:
                print("Review reports", analytics.write(summary, root / "reports"))
            finally:
                if workspace_request:
                    portal.finish(root,summary)
        except Exception as error:
            raise RuntimeError("Review report finalization failed") from error

        print("\n----- EXAM SUMMARY -----")

        print(
            "Total Warnings:",
            exam_monitor.warning_count
        )

        review_required = bool(exam_monitor.events or phone_detector.events)
        print("Human review required for recorded observations:", review_required)

        print(
            "Phone Observations:",
            len(phone_detector.events)
        )
        if not workspace_request:
            exam_report_path = None
            phone_report_path = None

            # Generate original exam report
            try:

                exam_report_path = report_generator.generate_report(
                    exam_rows
                )

            except Exception as error:

                print("Report generation failed:", error)

            # Generate phone observation report
            try:

                reports_dir = Path(__file__).parent / "reports"

                reports_dir.mkdir(exist_ok=True)

                filename = (
                    "phone_observations_"
                    + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                    + ".csv"
                )

                report_path = reports_dir / filename

                with open(
                    report_path,
                    "w",
                    newline="",
                    encoding="utf-8"
                ) as file:

                    writer = csv.DictWriter(
                        file,
                        fieldnames=[
                            "event",
                            "confidence",
                            "time", "session_id", "event_id", "start_s", "end_s", "duration",
                            "duration_reason", "confirmed_s", "evidence", "priority", "explanation"
                        ], extrasaction="ignore"
                    )

                    writer.writeheader()

                    writer.writerows(
                        phone_rows
                    )

                phone_report_path = report_path

                print("Phone Report:", phone_report_path)

            except Exception as error:

                print("Phone report failed:", error)

            # Generate automatic unified timeline
               # Generate automatic unified timeline
            try:

                if exam_report_path and phone_report_path:

                    timeline = EventTimeline()

                    timeline.load_exam_report(
                        exam_report_path
                    )

                    timeline.load_phone_report(
                        phone_report_path
                    )

                    timeline.display_timeline()

                    unified_report_path = timeline.generate_report()

                    print(
                        "Automatic Timeline:",
                        unified_report_path
                    )

                else:

                    print("Timeline skipped: Report path missing")

            except Exception as error:

                print("Timeline generation failed:", error)


    if workspace_request and camera_failed_at is not None:
        raise RuntimeError("Camera stopped during the examination. The session was finalized.")


if __name__ in ("__main__", "<run_path>"):
    run_monitor()
