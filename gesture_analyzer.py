
import time
from collections import deque


class GestureAnalyzer:

    def __init__(self, window_seconds=10):

        self.window_seconds = window_seconds
        self.history = deque()

        self.last_count = None
        self.pending_count = None
        self.pending_since = 0

        self.stability_seconds = 0.3

    def update(self, finger_count):

        current_time = time.monotonic()

        # Reset when no hand is visible
        if finger_count is None:

            self.history.clear()
            self.last_count = None
            self.pending_count = None

            return {
                "changes": 0,
                "pattern": [],
                "status": "No Hand Visible"
            }

        # Check whether finger count is stable
        if finger_count != self.pending_count:

            self.pending_count = finger_count
            self.pending_since = current_time

        # Ignore temporary detection errors
        if current_time - self.pending_since >= self.stability_seconds:

            if finger_count != self.last_count:

                self.history.append(
                    (current_time, finger_count)
                )

                self.last_count = finger_count

        # Remove old observations
        while self.history:

            if current_time - self.history[0][0] > self.window_seconds:

                self.history.popleft()

            else:
                break

        return self.analyze()

    def analyze(self):

        pattern = [
            count for timestamp, count in self.history
        ]

        changes = max(0, len(pattern) - 1)

        if changes >= 5:

            status = "Frequent Finger Changes"

        elif changes >= 2:

            status = "Finger Movement Observed"

        else:

            status = "Normal Observation"

        return {
            "changes": changes,
            "pattern": pattern,
            "status": status
        }

    def reset(self):

        self.history.clear()
        self.last_count = None
        self.pending_count = None
        self.pending_since = 0
