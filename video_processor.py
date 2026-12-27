import cv2
import av
import time
import mediapipe as mp

from pathlib import Path
from mediapipe.tasks.python import BaseOptions, vision
from streamlit_webrtc import VideoProcessorBase

from head_pose import HeadPose
from gaze_detection import GazeDetector
from exam_monitor import ExamMonitor


class ExamVideoProcessor(VideoProcessorBase):

    def __init__(self):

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

        self.detector = (
            vision.FaceLandmarker.create_from_options(
                options
            )
        )

        self.head_pose = HeadPose()
        self.gaze_detector = GazeDetector()
        self.exam_monitor = ExamMonitor()

        self.face_count = 0
        self.head_status = "Standby"
        self.gaze_status = "Standby"
        self.last_timestamp = -1

    def recv(self, frame):

        image = frame.to_ndarray(format="bgr24")

        rgb_image = cv2.cvtColor(
            image, cv2.COLOR_BGR2RGB
        )

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=rgb_image
        )

        timestamp = max(
            int(time.monotonic() * 1000),
            self.last_timestamp + 1
        )

        self.last_timestamp = timestamp

        result = self.detector.detect_for_video(
            mp_image, timestamp
        )

        faces = result.face_landmarks

        self.face_count = len(faces)

        height, width = image.shape[:2]

        if self.face_count == 1:

            landmarks = faces[0]

            self.head_status = (
                self.head_pose.detect_direction(
                    landmarks
                )
            )

            self.gaze_status = (
                self.gaze_detector.detect_gaze(
                    landmarks
                )
            )

        else:

            self.head_status = "Unavailable"
            self.gaze_status = "Unavailable"
            self.gaze_detector.reset()

        for landmarks in faces:

            for landmark in landmarks:

                x = int(landmark.x * width)
                y = int(landmark.y * height)

                cv2.circle(
                    image,
                    (x, y),
                    1,
                    (0, 255, 0),
                    -1
                )

        activity, duration = self.exam_monitor.monitor(
            self.head_status,
            self.gaze_status,
            self.face_count
        )

        color = (0, 255, 0)

        if activity.startswith("Warning"):
            color = (0, 0, 255)

        messages = [
            f"Faces: {self.face_count}",
            f"Head: {self.head_status}",
            f"Gaze: {self.gaze_status}",
            f"Warnings: {self.exam_monitor.warning_count}",
            f"Status: {activity}"
        ]

        for index, message in enumerate(messages):

            cv2.putText(
                image,
                message,
                (15, 30 + index * 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                color,
                2
            )

        return av.VideoFrame.from_ndarray(
            image,
            format="bgr24"
        )