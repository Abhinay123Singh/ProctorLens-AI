if __name__ == "__main__":
    import cv2
    from face_detection import FaceDetector

    # Create FaceDetector object
    detector = FaceDetector()

    # Open webcam
    camera = cv2.VideoCapture(0)

    try:
        if not camera.isOpened():
            raise SystemExit("Camera not accessible")
        print("Face Detection Started")
        while True:

            success, frame = camera.read()

            if not success:
                break

            frame = cv2.flip(frame, 1)

            # Detect faces
            faces = detector.detect_faces(frame)

            # Count faces
            face_count = len(faces)

            # Draw bounding boxes
            frame = detector.draw_faces(frame, faces)

            # Check conditions
            if face_count == 0:
                status = "WARNING: No Face Detected"
                color = (0, 0, 255)

            elif face_count > 1:
                status = "WARNING: Multiple Faces"
                color = (0, 0, 255)

            else:
                status = "NORMAL: Single Face Detected"
                color = (0, 255, 0)

            # Display status
            cv2.putText(
                frame, status, (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, color, 2
            )

            # Display face count
            cv2.putText(
                frame, f"Faces: {face_count}", (20, 80),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7, color, 2
            )

            cv2.imshow("AI Exam Guard", frame)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

    finally:
        camera.release()
        cv2.destroyAllWindows()
