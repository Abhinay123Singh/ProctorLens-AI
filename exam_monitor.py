import time


class ExamMonitor:

    def __init__(self):

        self.warning_count = 0
        self.max_warnings = 3

        self.current_event = None
        self.event_start = None
        self.warning_issued = False
        self._direction = None
        self._last_update = None

        self.events = []

        self.thresholds = {
            "Head Deviation": 3,
            "Gaze Deviation": 3,
            "No Face": 5,
            "Multiple Faces": 2
        }

    def reset_pending(self):
        self.current_event = self.event_start = None
        self._direction = self._last_update = None
        self.warning_issued = False

    def monitor(self, status, gaze, face_count, calibrating=False):

        if calibrating:
            self.reset_pending()
            return "Calibration - warnings paused", 0

        current_time = time.monotonic()
        if self._last_update is not None and current_time - self._last_update > 1.0:
            self.reset_pending()
        self._last_update = current_time

        # Identify activity
        if face_count == 0:
            event = "No Face"

        elif face_count > 1:
            event = "Multiple Faces"

        elif status in (
            "Looking Left",
            "Looking Right",
            "Looking Up",
            "Looking Down"
        ):
            event = "Head Deviation"

        elif gaze in ("Gaze Left", "Gaze Right"):
            event = "Gaze Deviation"

        else:
            event = None

        # Reset when activity changes
        direction = status if event == "Head Deviation" else gaze if event == "Gaze Deviation" else None
        if event != self.current_event or direction != self._direction:

            self._direction = direction
            self.current_event = event
            self.event_start = current_time
            self.warning_issued = False

        # Normal activity
        if event is None:
            return "Normal", 0

        duration = current_time - self.event_start

        threshold = self.thresholds[event]

        # Generate warning only once per event
        if duration >= threshold:

            if not self.warning_issued:

                self.warning_count += 1
                self.warning_issued = True

                self.events.append({
                    "event": event,
                    "duration": round(duration, 2),
                    "time": time.strftime("%H:%M:%S")
                })

                print(
                    f"Warning {self.warning_count}: {event}"
                )

            return f"Warning: {event}", duration

        return f"Monitoring: {event}", duration

    def review_required(self):

        return self.warning_count >= self.max_warnings
