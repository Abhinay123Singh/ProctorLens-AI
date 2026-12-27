if __name__ == "__main__":

    import cv2
    import time

    from hand_tracking import HandTracker
    from gesture_analyzer import GestureAnalyzer


    # Create objects
    tracker = HandTracker()
    analyzer = GestureAnalyzer()

    # Start camera
    cap = cv2.VideoCapture(0)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    start_time = time.monotonic()
    last_timestamp = -1

    window_name = "ExamGuard AI - Gesture Analysis"

    print("Hand and Gesture Tracking Started")
    print("Press Q to exit")

    try:

        if not cap.isOpened():
            raise RuntimeError("Camera could not be opened")

        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, 640, 480)

        while True:

            success, frame = cap.read()

            if not success:
                print("Camera frame unavailable")
                break

            frame = cv2.flip(frame, 1)

            timestamp_ms = int(
                (time.monotonic() - start_time) * 1000
            )

            timestamp_ms = max(
                timestamp_ms, last_timestamp + 1
            )

            last_timestamp = timestamp_ms

            # Detect hands
            frame, hands = tracker.detect_hands(
                frame, timestamp_ms
            )

            # Count fingers
            total_fingers = sum(
                hand["finger_count"] for hand in hands
            )

            # Analyze finger movement
            if hands:

                gesture_result = analyzer.update(
                    total_fingers
                )

                changes = gesture_result["changes"]
                pattern = gesture_result["pattern"]
                status = gesture_result["status"]

            else:

                # Reset observation when hands disappear
                analyzer = GestureAnalyzer()

                changes = 0
                pattern = []
                status = "No Hand Visible"

            # Select status color
            if status == "Normal Observation":
                color = (0, 255, 0)

            elif status == "No Hand Visible":
                color = (200, 200, 200)

            else:
                color = (0, 255, 255)

            # Information displayed on camera
            lines = [
                f"Hands Detected: {len(hands)}",
                f"Total Fingers: {total_fingers}",
                f"Finger Changes: {changes}",
                f"Pattern: {pattern[-6:]}",
                f"Status: {status}",
                "Mode: Observation Only"
            ]

            for index, text in enumerate(lines):

                cv2.putText(
                    frame,
                    text,
                    (15, 25 + index * 27),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color if index == 4 else (0, 255, 0),
                    2
                )

            cv2.imshow(window_name, frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:

        cap.release()
        tracker.close()
        cv2.destroyAllWindows()

        print("Hand and Gesture Tracking Stopped")
