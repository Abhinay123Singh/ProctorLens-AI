from collections import deque
from statistics import median


class HeadPose:

    def __init__(self):
        self.left_threshold = 0.40
        self.right_threshold = 0.60
        self.history = deque(maxlen=5)

    def reset(self):
        self.history.clear()

    def position_ratio(self, landmarks):
        if not landmarks or len(landmarks) <= 454:
            return None

        nose = landmarks[1]
        cheek1 = landmarks[234]
        cheek2 = landmarks[454]

        if not all(0 <= point.x <= 1 for point in (nose, cheek1, cheek2)):
            return None
        left_x = min(cheek1.x, cheek2.x)
        right_x = max(cheek1.x, cheek2.x)

        face_width = right_x - left_x

        if face_width < 0.06 or not left_x <= nose.x <= right_x:
            return None
        return (nose.x - left_x) / face_width

    def detect_direction(self, landmarks, smooth=False):
        ratio = self.position_ratio(landmarks)
        if ratio is None:
            self.reset()
            return "No Face" if not landmarks else "Unknown"
        if smooth:
            self.history.append(ratio)
            ratio = median(self.history)

        if ratio < self.left_threshold:
            return "Looking Left"

        elif ratio > self.right_threshold:
            return "Looking Right"

        else:
            return "Looking Forward"
