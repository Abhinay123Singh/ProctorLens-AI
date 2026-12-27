if __name__ == "__main__":

    import cv2
    import time
    import numpy as np
    import mediapipe as mp

    from pathlib import Path
    from mediapipe.tasks.python import BaseOptions, vision

    from head_pose import HeadPose
    from gaze_detection import GazeDetector
    from exam_monitor import ExamMonitor
    from report_generator import ReportGenerator
    from hand_tracking import HandTracker
    from gesture_analyzer import GestureAnalyzer


    # ==============================
    # 1. LOAD FACE MODEL
    # ==============================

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


    # ==============================
    # 2. CREATE OBJECTS
    # ==============================

    head_pose = HeadPose()
    gaze_detector = GazeDetector()
    exam_monitor = ExamMonitor()
    report_generator = ReportGenerator()

    tracker = HandTracker()
    analyzer = GestureAnalyzer()


    # ==============================
    # 3. START CAMERA
    # ==============================

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    start_time = time.monotonic()
    last_timestamp = -1

    window_name = "ExamGuard AI - Combined System"

    GREEN = (0, 255, 0)
    RED = (0, 0, 255)
    YELLOW = (0, 255, 255)
    WHITE = (255, 255, 255)
    ORANGE = (0, 165, 255)

    print("ExamGuard AI Combined System Started")
    print("Press C to calibrate")
    print("Press Q to exit")

    try:

        if not camera.isOpened():
            raise RuntimeError("Unable to open camera")

        cv2.namedWindow(
            window_name,
            cv2.WINDOW_NORMAL
        )

        cv2.resizeWindow(window_name, 896, 384)

        while True:

            success, frame = camera.read()

            if not success:
                print("Camera frame unavailable")
                break

            frame = cv2.flip(frame, 1)
            frame = cv2.resize(frame, (640, 480))

            # Clean frame for hand detection
            hand_frame = frame.copy()

            height, width = frame.shape[:2]

            # Common timestamp
            timestamp = int(
                (time.monotonic() - start_time) * 1000
            )

            timestamp = max(
                timestamp,
                last_timestamp + 1
            )

            last_timestamp = timestamp


            # ==============================
            # 4. FACE DETECTION
            # ==============================

            rgb_frame = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=rgb_frame
            )

            result = detector.detect_for_video(
                mp_image,
                timestamp
            )

            faces = result.face_landmarks
            face_count = len(faces)

            gaze = "Gaze Unavailable"

            if face_count == 0:

                face_status = "No Face Detected"
                face_color = RED

                gaze_detector.reset()

            elif face_count > 1:

                face_status = "Multiple Faces Detected"
                face_color = ORANGE

                gaze_detector.reset()

            else:

                landmarks = faces[0]

                face_status = head_pose.detect_direction(
                    landmarks
                )

                if face_status == "Looking Forward":

                    gaze = gaze_detector.detect_gaze(
                        landmarks
                    )

                    face_color = GREEN

                else:

                    gaze_detector.reset()
                    gaze = "Gaze Uncertain"
                    face_color = ORANGE


            # ==============================
            # 5. HAND DETECTION
            # ==============================

            frame, hands = tracker.detect_hands(
                hand_frame,
                timestamp
            )

            total_fingers = sum(
                hand["finger_count"]
                for hand in hands
            )

            # Draw face landmarks after hand processing
            for face_landmarks in faces:

                for landmark in face_landmarks:

                    x = int(landmark.x * width)
                    y = int(landmark.y * height)

                    cv2.circle(
                        frame,
                        (x, y),
                        1,
                        GREEN,
                        -1
                    )


            # ==============================
            # 6. GESTURE ANALYSIS
            # ==============================

            if hands:

                gesture_result = analyzer.update(
                    total_fingers
                )

                changes = gesture_result["changes"]
                pattern = gesture_result["pattern"]

                gesture_status = gesture_result["status"]

            else:

                analyzer = GestureAnalyzer()

                changes = 0
                pattern = []
                gesture_status = "No Hand Visible"

            if gesture_status == "Normal Observation":

                gesture_color = GREEN

            elif gesture_status == "No Hand Visible":

                gesture_color = WHITE

            else:

                gesture_color = YELLOW


            # ==============================
            # 7. EXAM MONITORING
            # ==============================

            monitor_status, duration = exam_monitor.monitor(
                face_status,
                gaze,
                face_count
            )

            if monitor_status.startswith("Warning"):

                monitor_color = ORANGE

            elif monitor_status.startswith("Monitoring"):

                monitor_color = YELLOW

            else:

                monitor_color = GREEN


            # ==============================
            # 8. EXAM TIMER
            # ==============================

            elapsed = int(
                time.monotonic() - start_time
            )

            minutes = elapsed // 60
            seconds = elapsed % 60

            timer = f"{minutes:02d}:{seconds:02d}"


            # ==============================
            # 9. INFORMATION PANEL
            # ==============================

            panel = np.full(
                (480, 480, 3),
                (30, 30, 30),
                dtype=np.uint8
            )

            lines = [

                ("EXAMGUARD AI", WHITE),

                ("--- FACE ANALYSIS ---", YELLOW),

                (f"Faces: {face_count}", WHITE),

                (face_status, face_color),

                (gaze, WHITE),

                ("--- HAND ANALYSIS ---", YELLOW),

                (f"Hands Detected: {len(hands)}", GREEN),

                (f"Total Fingers: {total_fingers}", GREEN),

                (f"Finger Changes: {changes}", WHITE),

                (f"Pattern: {pattern[-6:]}", WHITE),

                (gesture_status, gesture_color),

                ("--- SESSION MONITOR ---", YELLOW),

                (monitor_status, monitor_color),

                (f"Duration: {duration:.1f} sec", WHITE),

                (
                    f"Warnings: {exam_monitor.warning_count}",
                    ORANGE
                ),

                (f"Exam Time: {timer}", WHITE),

                (
                    "Review: Required"
                    if exam_monitor.review_required()
                    else "Review: Not Required",
                    ORANGE
                    if exam_monitor.review_required()
                    else GREEN
                ),

                ("Hand Mode: Observation Only", WHITE),

                ("C: Calibrate | Q: Exit", WHITE)
            ]

            for index, (text, color) in enumerate(lines):

                cv2.putText(
                    panel,
                    text,
                    (15, 24 + index * 24),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.52,
                    color,
                    1,
                    cv2.LINE_AA
                )


            # ==============================
            # 10. COMBINE CAMERA AND PANEL
            # ==============================

            combined_frame = np.hstack(
                (frame, panel)
            )

            cv2.imshow(
                window_name,
                combined_frame
            )

            key = cv2.waitKey(1) & 0xFF


            # ==============================
            # 11. GAZE CALIBRATION
            # ==============================

            if key == ord("c"):

                if (
                    face_count == 1
                    and face_status == "Looking Forward"
                ):

                    gaze_detector.calibrate()

                    print("Calibration requested")

                else:

                    print("Look forward before calibration")


            elif key == ord("q"):

                break


    # ==============================
    # 12. CLEANUP AND REPORT
    # ==============================

    finally:

        camera.release()
        detector.close()
        tracker.close()

        cv2.destroyAllWindows()

        print("\n----- EXAM SUMMARY -----")

        print(
            "Total Warnings:",
            exam_monitor.warning_count
        )

        print(
            "Review Required:",
            exam_monitor.review_required()
        )

        print("Recorded Events:")

        for event in exam_monitor.events:

            print(event)

        try:

            report_path = report_generator.generate_report(
                exam_monitor.events
            )

            print("Report generated successfully")
            print("Report saved at:", report_path)

        except Exception as error:

            print("Report generation failed:", error)

        print("ExamGuard AI Combined System Stopped")
