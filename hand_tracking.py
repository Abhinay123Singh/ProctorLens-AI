
import cv2
import mediapipe as mp
import math
from pathlib import Path

from mediapipe.tasks import python
from mediapipe.tasks.python import vision


class HandTracker:

    def __init__(self, *, model_path=None, delegate=None):

        # Load hand tracking model
        model_path = model_path if model_path is not None else (
            Path(__file__).parent
            / "models"
            / "hand_landmarker.task"
        )

        options = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(
                model_asset_path=str(model_path),
                delegate=delegate,
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5
        )

        self.detector = (
            vision.HandLandmarker.create_from_options(options)
        )

        # Hand landmark connections
        self.connections = [
            (0, 1), (1, 2), (2, 3), (3, 4),
            (0, 5), (5, 6), (6, 7), (7, 8),
            (5, 9), (9, 10), (10, 11), (11, 12),
            (9, 13), (13, 14), (14, 15), (15, 16),
            (13, 17), (17, 18), (18, 19), (19, 20),
            (0, 17)
        ]

    # Calculate distance between two landmarks
    def calculate_distance(self, a, b):

        return math.sqrt(
            (a.x - b.x) ** 2
            + (a.y - b.y) ** 2
            + (a.z - b.z) ** 2
        )

    # Calculate angle between three landmarks
    def calculate_angle(self, a, b, c):

        v1 = (
            a.x - b.x,
            a.y - b.y,
            a.z - b.z
        )

        v2 = (
            c.x - b.x,
            c.y - b.y,
            c.z - b.z
        )

        dot = sum(x * y for x, y in zip(v1, v2))

        mag1 = math.sqrt(sum(x * x for x in v1))
        mag2 = math.sqrt(sum(x * x for x in v2))

        if mag1 == 0 or mag2 == 0:
            return 0

        cosine = dot / (mag1 * mag2)

        cosine = max(-1, min(1, cosine))

        return math.degrees(math.acos(cosine))

    # Improved finger counting
    def count_fingers(self, landmarks):

        if len(landmarks) < 21:
            return [0, 0, 0, 0, 0]

        fingers = []

        # Calculate palm size
        palm_size = self.calculate_distance(
            landmarks[0],
            landmarks[9]
        )

        if palm_size <= 0:
            return [0, 0, 0, 0, 0]

        # -------------------------
        # Thumb detection
        # -------------------------

        thumb_angle = self.calculate_angle(
            landmarks[2],
            landmarks[3],
            landmarks[4]
        )

        thumb_distance = self.calculate_distance(
            landmarks[4],
            landmarks[5]
        )

        # An extended thumb lies on the index-finger side of the palm.
        # This also works when the hand rotates or the image is mirrored.
        thumb_side = sum(
            (getattr(landmarks[4], axis) - getattr(landmarks[5], axis))
            * (getattr(landmarks[5], axis) - getattr(landmarks[17], axis))
            for axis in ("x", "y", "z")
        )

        if (
            thumb_angle > 140
            and thumb_distance > palm_size * 0.45
            and thumb_side > 0
        ):
            fingers.append(1)
        else:
            fingers.append(0)

        # -------------------------
        # Remaining four fingers
        # -------------------------

        finger_joints = [
            (5, 6, 7, 8),       # Index
            (9, 10, 11, 12),    # Middle
            (13, 14, 15, 16),   # Ring
            (17, 18, 19, 20)    # Pinky
        ]

        for mcp, pip, dip, tip in finger_joints:

            pip_angle = self.calculate_angle(
                landmarks[mcp],
                landmarks[pip],
                landmarks[dip]
            )

            dip_angle = self.calculate_angle(
                landmarks[pip],
                landmarks[dip],
                landmarks[tip]
            )

            tip_distance = self.calculate_distance(
                landmarks[tip],
                landmarks[mcp]
            )

            pip_distance = self.calculate_distance(
                landmarks[pip],
                landmarks[mcp]
            )

            if (
                pip_angle > 140
                and dip_angle > 135
                and tip_distance > pip_distance
            ):
                fingers.append(1)
            else:
                fingers.append(0)

        return fingers

    # Detect hands from camera frame
    def detect_hands(self, frame, timestamp_ms, *, mirrored=True):

        rgb_frame = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        mp_image = mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=rgb_frame
        )

        result = self.detector.detect_for_video(
            mp_image,
            timestamp_ms
        )

        height, width = frame.shape[:2]

        hand_data = []

        for index, landmarks in enumerate(
            result.hand_landmarks
        ):

            # Identify left or right hand
            category = result.handedness[index][0] if result.handedness[index] else None
            hand_label = self.hand_label(category, mirrored=mirrored)

            # Use 3D world landmarks
            world_landmarks = (
                result.hand_world_landmarks[index]
            )

            fingers = self.count_fingers(
                world_landmarks
            )

            finger_count = sum(fingers)

            hand_data.append({
                "hand": hand_label,
                "fingers": fingers,
                "finger_count": finger_count
            })

            points = []

            # Convert landmarks into pixel coordinates
            for landmark in landmarks:

                x = int(landmark.x * width)
                y = int(landmark.y * height)

                points.append((x, y))

                cv2.circle(
                    frame,
                    (x, y),
                    4,
                    (0, 255, 0),
                    -1
                )

            # Reuse pixel coordinates for phone crops without another hand model.
            hand_data[-1]["points"] = points

            # Draw hand skeleton
            for start, end in self.connections:

                cv2.line(
                    frame,
                    points[start],
                    points[end],
                    (255, 200, 0),
                    2
                )

            # Highlight open fingertips
            fingertip_ids = [4, 8, 12, 16, 20]

            for i, tip_id in enumerate(fingertip_ids):

                if fingers[i] == 1:
                    color = (0, 255, 0)
                else:
                    color = (0, 0, 255)

                cv2.circle(
                    frame,
                    points[tip_id],
                    7,
                    color,
                    -1
                )

            wrist_x, wrist_y = points[0]

            # Display finger count
            cv2.putText(
                frame,
                f"{hand_label}: {finger_count} fingers",
                (
                    max(0, wrist_x - 60),
                    max(25, wrist_y - 20)
                ),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 255),
                2
            )

        return frame, hand_data

    @staticmethod
    def hand_label(category, *, mirrored=True):
        """MediaPipe assumes selfie images. Avoid an uncertain side label."""
        if category is None or category.score < 0.6:
            return "Unknown"
        label = category.category_name
        if label not in ("Left", "Right"):
            return "Unknown"
        if not mirrored:
            return "Right" if label == "Left" else "Left"
        return label

    # Release model resources
    def close(self):

        self.detector.close()
