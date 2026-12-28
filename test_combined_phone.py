import sys
import json
from contextlib import ExitStack
from pathlib import Path

def run_monitor(workspace_request=None):
    """Run one examination and hold the workstation lock through cleanup."""
    from services.monitor import acquire

    root = Path(__file__).resolve().parent
    with ExitStack() as resources:
        camera_lock = acquire(root)
        if not camera_lock:
            raise SystemExit("An examination is already running.")
        resources.enter_context(camera_lock)
        monitor(resources, root, workspace_request)


def monitor(resources, root, workspace_request):
    import cv2
    import time
    import csv
    import sqlite3
    from datetime import datetime
    from report_generator import ReportGenerator
    from event_timeline import EventTimeline
    from database import configured, enqueue, requested, retry, target
    from services.registry import connection
    from monitoring_pipeline import MonitoringPipeline

    if workspace_request is not None:
        from services import portal

        auth = (root, workspace_request["token"], workspace_request["aid"])
        profile = portal.prepare(*auth)
    pipeline = MonitoringPipeline(root)
    resources.callback(pipeline.close)
    report_generator = ReportGenerator()
    candidate_name = (profile["candidate"] if workspace_request is not None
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
    pipeline.start(consent, prepare=(lambda sid, choice: portal.prepare(*auth, sid, choice))
                   if workspace_request else None)
    analytics = pipeline.analytics
    exam_monitor, phone_detector = pipeline.exam_monitor, pipeline.phone_detector
    if workspace_request:
        confirm_until = last_q = 0

    window_name = "ProctorLens AI - Examination"

    print("ProctorLens AI Started")
    print("C: Calibrate")
    print("Q: Exit")


    end_reason = "Monitoring error"
    camera_failed_at = None
    authorization_ended = False
    next_auth_check = time.monotonic() + 2
    try:
        camera_cleanup.callback(cv2.destroyAllWindows)

        cv2.namedWindow(
            window_name,
            cv2.WINDOW_NORMAL
        )

        cv2.resizeWindow(window_name, 1120, 480)

        while True:

            now = time.monotonic()
            if workspace_request and now >= next_auth_check:
                try:
                    portal.check_local_run(root, workspace_request["token"], analytics.session_id)
                except (PermissionError, sqlite3.Error, OSError):
                    authorization_ended = True
                    end_reason = "Examination authorization ended or could not be verified"
                    break
                next_auth_check = now + 2
            if pipeline.remaining(now) == 0:
                end_reason = "Time limit reached"
                break
            success, frame = camera.read()

            if not success or frame is None:
                print("Camera frame unavailable")
                end_reason = "Camera frame unavailable"
                camera_failed_at = time.monotonic()
                break

            combined_frame = pipeline.process(frame)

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
                calibration_requested_at = time.monotonic()
                if pipeline.remaining(calibration_requested_at) == 0:
                    end_reason = "Time limit reached"
                    break
                pipeline.request_calibration(calibration_requested_at)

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
        try:
            camera_cleanup.close()
        except Exception as error:
            print("Camera cleanup failed",type(error).__name__)
        try:
            summary = pipeline.finish(end_reason, now=session_end,
                                      interrupted=camera_failed_at is not None or authorization_ended, diagnostics=True)
            print("Saved evidence:", len(pipeline.evidence_capture.files),
                  "Skipped/failed:", len(pipeline.evidence_capture.failures))
            # Project the same finalized rows into each legacy exporter.
            exam_rows = [r for r in summary["observations"] if r["event_id"].startswith("exam-")]
            phone_rows = [r for r in summary["observations"] if r["event_id"].startswith("phone-")]
            print("Analytics observations including context:", summary["raw_event_count"])
            mirror = (candidate_name, exam_monitor.warning_count, len(phone_rows)) if requested() else None
            summary.setdefault("candidate", candidate_name)
            summary["mysql_status"] = "pending" if configured() else "failed" if mirror else "local"
            if mirror:
                summary["mysql_target"] = target()
            print("Review reports", analytics.write(summary, root / "reports"))
            if workspace_request:
                portal.finish(root, summary, mirror=mirror)
            elif mirror:
                with connection(root) as local:
                    enqueue(local, summary, *mirror)
        except Exception as error:
            raise RuntimeError("Review report finalization failed") from error

        if mirror:
            try:
                outcome = retry(root, summary["session_id"]).get(summary["session_id"], summary["mysql_status"])
            except (sqlite3.Error, OSError):
                outcome = "pending"
            print("MySQL:", {"saved": "Mirror committed", "pending": "Synchronization pending",
                             "failed": "Synchronization failed; local report saved"}[outcome])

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
    if authorization_ended:
        raise RuntimeError("Examination authorization ended. The session was finalized.")


if __name__ == "__main__":
    run_monitor(json.load(sys.stdin) if "--workspace" in sys.argv else None)
