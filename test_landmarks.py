if __name__ == "__main__":
    import cv2
    import time
    import mediapipe as mp

    from pathlib import Path
    from mediapipe.tasks.python import BaseOptions, vision

    from head_pose import HeadPose
    from gaze_detection import GazeDetector
    from exam_monitor import ExamMonitor
    from report_generator import ReportGenerator

    # Load MediaPipe AI model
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


    # Create objects
    # Create objects
    head_pose = HeadPose()
    gaze_detector = GazeDetector()
    exam_monitor = ExamMonitor()
    report_generator = ReportGenerator()

    # Open webcam
    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    start_time = time.monotonic()
    last_timestamp = -1

    print("AI Exam Guard Started")
    print("Press C to calibrate")
    print("Press Q to exit")


    try:

        if not camera.isOpened():
            raise RuntimeError("Unable to open camera")

        while True:

            success, frame = camera.read()

            if not success:
                print("Unable to capture video")
                break

            frame = cv2.flip(frame, 1)

            height, width = frame.shape[:2]

            # Convert image to RGB
            rgb_frame = cv2.cvtColor(
                frame, cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=rgb_frame
            )

            # Calculate timestamp
            timestamp = int(
                (time.monotonic() - start_time) * 1000
            )

            timestamp = max(
                timestamp, last_timestamp + 1
            )

            last_timestamp = timestamp

            # Detect faces and landmarks
            result = detector.detect_for_video(
                mp_image, timestamp
            )

            faces = result.face_landmarks
            face_count = len(faces)

            gaze = "Gaze Unavailable"

            # CASE 1: No face
            if face_count == 0:

                status = "No Face Detected"
                color = (0, 0, 255)

                gaze_detector.reset()

            # CASE 2: Multiple faces
            elif face_count > 1:

                status = "Multiple Faces Detected"
                color = (0, 0, 255)

                gaze_detector.reset()

            # CASE 3: Single face
            else:

                landmarks = faces[0]

                status = head_pose.detect_direction(
                    landmarks
                )

                if status == "Looking Forward":

                    gaze = gaze_detector.detect_gaze(
                        landmarks
                    )

                    color = (0, 255, 0)

                else:

                    gaze_detector.reset()

                    gaze = "Gaze Uncertain"
                    color = (0, 0, 255)

                # Draw facial landmarks
                for landmark in landmarks:

                    x = int(landmark.x * width)
                    y = int(landmark.y * height)

                    cv2.circle(
                        frame,
                        (x, y),
                        1,
                        (0, 255, 0),
                        -1
                    )

            # Real-time exam monitoring
            monitor_status, duration = exam_monitor.monitor(
                status,
                gaze,
                face_count
            )

            # Exam timer
            elapsed = int(
                time.monotonic() - start_time
            )

            minutes = elapsed // 60
            seconds = elapsed % 60

            timer = f"{minutes:02d}:{seconds:02d}"

            # Monitoring color
            if monitor_status.startswith("Warning"):

                monitor_color = (0, 0, 255)

            elif monitor_status.startswith("Monitoring"):

                monitor_color = (0, 165, 255)

            else:

                monitor_color = (0, 255, 0)

            # Gaze color
            if gaze == "Gaze Center":

                gaze_color = (0, 255, 0)

            elif gaze in ("Gaze Left", "Gaze Right"):

                gaze_color = (0, 0, 255)

            else:

                gaze_color = (0, 165, 255)

            # Display head direction
            cv2.putText(
                frame, status, (20, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, color, 2
            )

            # Display number of faces
            cv2.putText(
                frame, f"Faces: {face_count}", (20, 60),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, color, 2
            )

            # Display gaze direction
            cv2.putText(
                frame, gaze, (20, 90),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, gaze_color, 2
            )

            # Display monitoring status
            cv2.putText(
                frame, monitor_status, (20, 120),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65, monitor_color, 2
            )

            # Display activity duration
            cv2.putText(
                frame,
                f"Duration: {duration:.1f} sec",
                (20, 150),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6, monitor_color, 2
            )

            # Display warning counter
            cv2.putText(
                frame,
                f"Warnings: {exam_monitor.warning_count}/3",
                (20, 180),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, (0, 165, 255), 2
            )

            # Display exam timer
            cv2.putText(
                frame,
                f"Exam Time: {timer}",
                (20, 210),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, (255, 255, 255), 2
            )

            # Examiner review flag
            if exam_monitor.review_required():

                cv2.putText(
                    frame,
                    "EXAMINER REVIEW REQUIRED",
                    (20, 240),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65, (0, 0, 255), 2
                )

            # Instructions
            cv2.putText(
                frame,
                "C: Calibrate | Q: Exit",
                (20, height - 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5, (255, 255, 255), 1
            )

            cv2.imshow("AI Exam Guard", frame)

            key = cv2.waitKey(1) & 0xFF

            # Gaze calibration
            if key == ord("c"):

                if (
                    face_count == 1
                    and status == "Looking Forward"
                ):

                    gaze_detector.calibrate()

                else:

                    print("Look forward before calibration")

            # Exit
            elif key == ord("q"):

                break
    finally:

        camera.release()
        detector.close()
        cv2.destroyAllWindows()

        print("\n----- EXAM SUMMARY -----")

        print("Total Warnings:", exam_monitor.warning_count)

        print("Review Required:", exam_monitor.review_required())

        print("Recorded Events:")

        for event in exam_monitor.events:
            print(event)

        # Generate CSV report
        try:
            report_path = report_generator.generate_report(
                exam_monitor.events
            )

            print("\nReport generated successfully")
            print("Report saved at:", report_path)

        except Exception as error:
            print("Report generation failed:", error)

        print("AI Exam Guard Stopped")