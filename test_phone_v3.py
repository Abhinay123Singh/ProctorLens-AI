import unittest
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from phone_detection import PhoneDetector, restore


def result(*coords):
    boxes = []
    if coords:
        boxes.append(SimpleNamespace(xyxy=np.array([coords]), conf=[0.81]))
    return [SimpleNamespace(boxes=boxes)]


class PhoneTests(unittest.TestCase):
    def setUp(self):
        with patch("phone_detection.YOLO"):
            self.d = PhoneDetector()
        self.addCleanup(self.d.close)
        self.frame = np.zeros((100, 200, 3), np.uint8)
        self.frame[:, 100:] = 240

    def test_geometry_and_budget(self):
        d = self.d
        d.model.side_effect = [result(), result(10, 20, 40, 120)]
        boxes, _ = d._infer(self.frame, 3, None)
        self.assertEqual(boxes[0][0], [20, 60, 120, 90])
        self.assertEqual(d.model.call_args.args[0].shape[:2], (200, 100))
        d.model.side_effect = [result(1, 2, 3, 4)]
        d._infer(self.frame, 6, None)
        d.model.side_effect = [result(), result(0, 0, 50, 70)]
        boxes, _ = d._infer(self.frame, 12, None)
        self.assertEqual(boxes[0][0], [80, 25, 130, 95])
        self.assertEqual(restore([-1, -2, 250, 110], 200, 100), [0, 0, 200, 100])

    def test_rotation_only_episode(self):
        d = self.d
        d.model.side_effect = [result(), result(), result(), result(10, 20, 40, 120)] * 3
        for i in range(1, 10):
            boxes, _ = d._infer(self.frame, i, d._anchor)
            d._observe(boxes, i*0.3, "12:34:56")
        self.assertEqual(d.model.call_count, 12)
        self.assertEqual(d.events, [dict(event="Phone Detected", confidence=0.81, time="12:34:56")])

    def test_tracking(self):
        d = self.d
        a = [([1, 1, 10, 20], 0.7)]
        b = [([80, 1, 90, 20], 0.8)]
        for i, boxes in enumerate([a, b, [], b, [], [], [], b, b]):
            d._expire(i*0.3)
            d._observe(boxes, i*0.3, "now")
            if i == 1:
                self.assertFalse(d.events)
            if not boxes:
                self.assertEqual((d.boxes, d.confidence), ([], 0))
        self.assertEqual(len(d.events), 1)
        d._expire(4)
        self.assertFalse(d.boxes)
        d._expire(6)
        for t in (6, 6.3):
            d._observe(b, t, "later")
        self.assertEqual(len(d.events), 2)

    def test_worker(self):
        d = self.d
        gate = Event()
        def slow(frame, cycle, anchor):
            gate.wait(3)
            self.assertEqual(frame[0, 0, 0], 0)
            return [([1, 2, 3, 4], 0.6)], 10
        d._infer = slow
        self.addCleanup(gate.set)
        d.detect_phone(self.frame)
        job = d._job
        self.frame[:] = 255
        d.detect_phone(self.frame)
        self.assertIs(job, d._job)
        self.assertFalse(job.done())
        gate.set()
        job.result(timeout=2)
        d.last_check -= 2
        d.close()
        self.assertFalse(d.boxes)
        self.assertFalse(d.events)

    def test_light(self):
        self.assertIsNot(self.d.enhance_frame(self.frame), self.frame)
        self.frame[:, :100] = 65
        self.frame[:, 100:] = 190
        self.assertIs(self.d.enhance_frame(self.frame), self.frame)
        self.frame[:] = 40
        self.assertGreater(self.d.enhance_frame(self.frame).mean(), 40)

