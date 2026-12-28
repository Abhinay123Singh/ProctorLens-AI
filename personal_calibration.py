"""Session-only head and gaze calibration using existing face landmarks."""
from statistics import median


def baseline(values, minimum, maximum):
    center = median(values)
    mad = median(abs(value - center) for value in values)
    # Scale median absolute deviation to estimate typical spread.
    spread = 1.4826 * mad
    return center, min(maximum, minimum + 2 * spread), spread


class PersonalCalibration:
    duration = 10

    def __init__(self, head, gaze, *, control="C"):
        self.head = head
        self.gaze = gaze
        self.started = None
        self.samples = []
        self.control = control
        self.message = "C: calibrate for 10s" if control == "C" else "Select Calibrate for 10s"
        self.success = None

    @property
    def active(self):
        return self.started is not None

    def start(self, now):
        self.success = None
        self.started = now
        self.samples.clear()
        self.head.reset()
        self.gaze.reset()
        self.message = "Look at screen center"

    def interrupt(self):
        self.started = None
        self.samples.clear()
        self.success = False
        self.head.reset()
        self.gaze.reset()
        self.message = "Calibration interrupted while camera frames were unavailable."

    def update(self, faces, now):
        if not self.active:
            return
        elapsed = now - self.started
        if elapsed >= self.duration:
            self.started = None
            self.success = False
            self.message = self._finish()
            self.head.reset()
            self.gaze.reset()
            return

        # Limit collection to 10 Hz regardless of display frame rate.
        if len(faces) == 1 and (not self.samples or elapsed - self.samples[-1][0] >= 0.1):
            marks = faces[0]
            head = self.head.position_ratio(marks)
            if head is not None and not all(0 <= marks[i].y <= 1 for i in (1, 234, 454)):
                head = None
            gaze = self.gaze.reliable_ratio(marks)
            if (head is not None and 0.35 <= head <= 0.65
                    and gaze is not None and 0.32 <= gaze <= 0.68):
                self.samples.append((elapsed, head, gaze))
        self.message = f"Look center: {elapsed:.1f}/10s | {len(self.samples)} valid"

    def _finish(self):
        if len(self.samples) < 20 or len({int(t) for t, _, _ in self.samples}) < 7:
            return f"Failed: too few valid samples. {self.control}: retry"
        _, heads, eyes = zip(*self.samples)
        h, tolerance, h_noise = baseline(heads, 0.10, 0.15)
        g, sensitivity, g_noise = baseline(eyes, 0.05, 0.09)
        if (not 0.40 <= h <= 0.60 or not 0.38 <= g <= 0.62
                or h_noise > 0.05 or g_noise > 0.045):
            return f"Failed: look steadily at center. {self.control}: retry"

        # Commit both detectors together only after all checks pass.
        self.head.left_threshold = h - tolerance
        self.head.right_threshold = h + tolerance
        self.gaze.center_ratio = g
        self.gaze.sensitivity = sensitivity
        self.success = True
        return f"Calibration successful. {self.control}: recalibrate"
