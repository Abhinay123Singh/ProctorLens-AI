from collections import deque
from statistics import median


class GazeDetector:

    def __init__(self):

        self.history = deque(maxlen=7)

        self.center_ratio = 0.50
        self.sensitivity = 0.05

        self.current_ratio = None

    def eye_ratio(self, landmarks, iris, corner1, corner2):

        iris_x = landmarks[iris].x

        left_x = min(
            landmarks[corner1].x,
            landmarks[corner2].x
        )

        right_x = max(
            landmarks[corner1].x,
            landmarks[corner2].x
        )

        eye_width = right_x - left_x

        if eye_width <= 0:
            return None

        return (iris_x - left_x) / eye_width

    def reliable_ratio(self, landmarks):
        """Raw paired measurement for the 640x480 combined camera view."""
        if not landmarks or len(landmarks) < 478:
            return None
        ratios = []
        for iris, a, b, top, bottom in ((468, 33, 133, 159, 145),
                                        (473, 362, 263, 386, 374)):
            points = [landmarks[i] for i in (iris, a, b, top, bottom)]
            if not all(0 <= p.x <= 1 and 0 <= p.y <= 1 for p in points):
                return None
            width = abs(landmarks[a].x - landmarks[b].x)
            opening = landmarks[bottom].y - landmarks[top].y
            if width < 0.018 or opening < 0.12 * width:
                return None
            ratio = self.eye_ratio(landmarks, iris, a, b)
            if not 0.1 <= ratio <= 0.9:
                return None
            ratios.append(ratio)
        if abs(ratios[0] - ratios[1]) > 0.16:
            return None
        return sum(ratios) / 2

    def reset(self):

        self.history.clear()
        self.current_ratio = None

    def calibrate(self):

        if self.current_ratio is not None:
            self.center_ratio = self.current_ratio
            print("Gaze calibrated:", self.center_ratio)

    def detect_gaze(self, landmarks, strict=False):

        if strict:
            ratio = self.reliable_ratio(landmarks)
            if ratio is None:
                self.reset()
                return "Gaze Unavailable"
            self.history.append(ratio)
            return self._direction(median(self.history))

        if not landmarks or len(landmarks) < 478:
            self.reset()
            return "Gaze Unavailable"

        eye1 = self.eye_ratio(
            landmarks, 468, 33, 133
        )

        eye2 = self.eye_ratio(
            landmarks, 473, 362, 263
        )

        if eye1 is None or eye2 is None:
            self.reset()
            return "Gaze Unavailable"

        average = (eye1 + eye2) / 2

        self.history.append(average)

        smooth_ratio = sum(self.history) / len(self.history)

        return self._direction(smooth_ratio)

    def _direction(self, smooth_ratio):
        self.current_ratio = smooth_ratio

        difference = smooth_ratio - self.center_ratio

        if difference < -self.sensitivity:
            return "Gaze Left"

        elif difference > self.sensitivity:
            return "Gaze Right"

        else:
            return "Gaze Center"
