import cv2
import mediapipe as mp

from pathlib import Path
from mediapipe.tasks.python import BaseOptions, vision


class FacialLandmarks:

    def __init__(self):

        model_path = Path(__file__).parent / "models" / "face_landmarker.task"

        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(
                model_asset_path=str(model_path)
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=2,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5
        )

        self.model = vision.FaceLandmarker.create_from_options(
            options
        )

    def detect_landmarks(self, frame, timestamp):

        rgb_frame = cv2.cvtColor(
            frame, cv2.COLOR_BGR2RGB
        )

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=rgb_frame
        )

        result = self.model.detect_for_video(
            mp_image, timestamp
        )

        return result.face_landmarks

    def draw_landmarks(self, frame, faces):

        height, width = frame.shape[:2]

        for face in faces:

            for landmark in face:

                x = int(landmark.x * width)
                y = int(landmark.y * height)

                cv2.circle(
                    frame,
                    (x, y),
                    1,
                    (0, 255, 0),
                    -1
                )

        return frame

    def close(self):
        self.model.close()