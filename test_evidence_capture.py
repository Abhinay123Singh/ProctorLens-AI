if __name__ == "__main__":

    import cv2
    from evidence_capture import EvidenceCapture


    evidence = EvidenceCapture()

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    print("S: Capture Screenshot")
    print("Q: Exit")

    try:

        if not camera.isOpened():
            raise RuntimeError("Camera unavailable")

        while True:

            success, frame = camera.read()

            if not success:
                break

            cv2.imshow("Evidence Capture Test", frame)

            key = cv2.waitKey(1) & 0xFF

            if key == ord("s"):

                evidence.capture(
                    frame,
                    "Test Evidence",
                    0
                )

            elif key == ord("q"):

                break

    finally:

        camera.release()
        cv2.destroyAllWindows()
