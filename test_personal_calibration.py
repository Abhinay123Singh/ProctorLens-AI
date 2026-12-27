import unittest
from types import SimpleNamespace
from unittest.mock import patch

from exam_monitor import ExamMonitor
from gaze_detection import GazeDetector
from head_pose import HeadPose
from personal_calibration import PersonalCalibration, baseline


def face(head=0.54, gaze=0.47):
    marks = [SimpleNamespace(x=0.5, y=0.5) for _ in range(478)]
    marks[234].x, marks[454].x = 0.25, 0.75
    marks[1].x = 0.25 + head * 0.5
    for a, b, iris, lid, x in [(33, 133, 468, 159, 0.35),
                               (362, 263, 473, 386, 0.55)]:
        marks[a].x, marks[b].x = x, x + 0.10
        marks[iris].x = x + gaze * 0.10
        marks[lid].y = 0.47
    return marks


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.head = HeadPose()
        self.gaze = GazeDetector()
        self.cal = PersonalCalibration(self.head, self.gaze)

    def collect(self, start=0, head=0.54, gaze=0.47):
        self.cal.start(start)
        for i in range(40):
            self.cal.update([face(head, gaze)], start + i / 4)
        self.assertTrue(self.cal.active)
        self.cal.update([], start + 10)
        self.assertFalse(self.cal.active)

    def test_personalization_and_freeze(self):
        self.collect()
        self.assertAlmostEqual(self.head.left_threshold, 0.44)
        self.assertAlmostEqual(self.head.right_threshold, 0.64)
        self.assertAlmostEqual(self.gaze.center_ratio, 0.47)
        self.assertEqual(self.head.detect_direction(face(0.62)), "Looking Forward")
        for i in range(50):
            self.cal.update([face(0.61, 0.64)], 12 + i)
            self.gaze.detect_gaze(face(gaze=0.70), strict=True)
        self.assertAlmostEqual(self.gaze.center_ratio, 0.47)
        self.assertAlmostEqual(self.head.right_threshold, 0.64)

    def test_variability_and_bounds(self):
        self.assertEqual(baseline([0.5]*20 + [0.65], 0.10, 0.15), (0.5, 0.10, 0))
        self.assertAlmostEqual(baseline([0.49, 0.51], 0.10, 0.15)[1], 0.129652)
        self.assertEqual(baseline([0.47, 0.53], 0.10, 0.15)[1], 0.15)
        self.assertEqual(baseline([0.47, 0.53], 0.05, 0.09)[1], 0.09)

    def test_invalid_samples(self):
        self.cal.start(0)
        closed, disagree = face(), face()
        closed[159].y = 0.5
        disagree[473].x = 0.63
        invalid = face()
        invalid[1].y = float("nan")
        for i, faces in enumerate([[], [face(), face()], [face()[:460]], [closed],
                                   [disagree], [face(float("nan"))], [face(gaze=0.8)], [invalid]]):
            self.cal.update(faces, i)
        self.assertEqual(self.cal.samples, [])
        self.cal.update([], 10)
        self.assertIn("Failed", self.cal.message)

    def test_recalibration_and_insufficient_coverage(self):
        self.collect()
        self.cal.start(11)
        for i in range(25):
            self.cal.update([face(0.45)], 11 + i / 5)
        self.cal.update([], 21)
        self.assertIn("Failed", self.cal.message)
        self.assertAlmostEqual(self.head.left_threshold, 0.44)
        self.assertAlmostEqual(self.gaze.center_ratio, 0.47)
        self.cal.start(22)
        self.cal.update([face()], 23)
        self.collect(24, 0.46, 0.53)
        self.assertEqual(len(self.cal.samples), 40)
        self.assertAlmostEqual(self.head.left_threshold, 0.36)
        self.assertAlmostEqual(self.gaze.center_ratio, 0.53)

    def test_unsteady(self):
        self.cal.start(0)
        for i in range(40):
            self.cal.update([face(0.43 if i % 2 else 0.57)], i / 4)
        self.cal.update([], 10)
        self.assertIn("Failed", self.cal.message)
        self.assertEqual(self.head.left_threshold, 0.40)

    def test_spike_filter(self):
        for _ in range(7):
            self.head.detect_direction(face(), smooth=True)
            self.gaze.detect_gaze(face(), strict=True)
        self.assertEqual(self.head.detect_direction(face(0.7), smooth=True), "Looking Forward")
        self.assertEqual(self.gaze.detect_gaze(face(gaze=0.7), strict=True), "Gaze Center")

    @patch("exam_monitor.time.monotonic")
    def test_pause_direction_gap_and_duration(self, clock):
        monitor = ExamMonitor()
        for t in range(3):
            clock.return_value = t
            monitor.monitor("Looking Left", "", 1)
        for t in range(3, 13):
            clock.return_value = t
            monitor.monitor("", "", 0, calibrating=True)
        for t in [13, 14, 15, 16, 17, 20, 21, 22]:
            clock.return_value = t
            monitor.monitor("Looking Left" if t < 16 else "Looking Right", "", 1)
        self.assertFalse(monitor.events)
        for t in [23, 24]:
            clock.return_value = t
            monitor.monitor("Looking Right", "", 1)
        self.assertEqual(monitor.warning_count, 1)
        self.assertEqual(monitor.events[0]["duration"], 3)
