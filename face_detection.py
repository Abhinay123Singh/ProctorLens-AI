import cv2
import os


class FaceDetector:

    def __init__(self):

        model_path = os.path.join(
            cv2.data.haarcascades,
            "haarcascade_frontalface_default.xml"
        )

        self.face_cascade = cv2.CascadeClassifier(model_path)

        if self.face_cascade.empty():
            raise RuntimeError("Face detection model not loaded")

    def detect_faces(self, frame):

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(60, 60)
        )

        return faces

    def draw_faces(self, frame, faces):

        color = (0, 255, 0) if len(faces) == 1 else (0, 0, 255)

        for x, y, w, h in faces:

            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                color,
                2
            )

        return frame