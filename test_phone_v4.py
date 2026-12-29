"""Offline V4 regressions. No camera or database."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from evaluate_phone_v4 import metrics
from phone_detection import PhoneDetector
from phone_views import fallback, hand_regions, iou, restore
from session_analytics import SessionAnalytics


def prediction(score=None):
    boxes = [] if score is None else [
        SimpleNamespace(xyxy=np.array([[1, 2, 21, 32]]), conf=[score])]
    return [SimpleNamespace(boxes=boxes)]


class V4Tests(unittest.TestCase):
    def setUp(self):
        with patch("phone_detection.YOLO"):
            self.d = PhoneDetector()
        self.addCleanup(self.d.close)
        self.frame = np.zeros((100, 200, 3), np.uint8)
        self.hands = [{"points": [(x+i, i+2) for i in range(21)]} for x in (0, 179)]

    def test_hand_edges(self):
        left, right = hand_regions(self.hands, 200, 100)
        self.assertEqual(left[0], 0)
        self.assertEqual(right[2], 200)
        self.assertGreater(left[2], 20)
        self.assertLess(right[0], 179)
        self.assertEqual(hand_regions(None, 200, 100), [])
        self.assertEqual(hand_regions([{}, {"points": []}], 200, 100), [])

    def test_two_hand_search(self):
        d = self.d
        d._regions = hand_regions(self.hands, 200, 100)
        d.model.side_effect = [prediction(), prediction(), prediction(), prediction(.72)]
        self.assertFalse(d._infer(self.frame, 3, None)[0])
        boxes, _ = d._infer(self.frame, 9, None)
        self.assertEqual(boxes[0][0], [d._regions[1][0]+1, 2, d._regions[1][0]+21, 32])
        self.assertEqual(d._result[0], "Hand ROI")
        self.assertEqual(d.model.call_count, 4)

    def test_inverse(self):
        self.assertEqual(restore([20, 10, 80, 60], 200, 100, rotated="cw"),
                         [10, 20, 60, 80])
        self.assertEqual(restore([20, 140, 80, 190], 200, 100, rotated="ccw"),
                         [10, 20, 60, 80])
        self.assertEqual(restore([-20, -30, 120, 95], 200, 100, (90, 10)),
                         [70, 0, 200, 100])

    def test_search_schedule(self):
        def view(cycle, anchor=None):
            return fallback(self.frame, self.frame, cycle, anchor, [], None, 640, 768)
        self.assertEqual(view(9)[4], "ccw")
        self.assertEqual(view(6, [180, 80, 200, 100])[1], "Previous Location")
        self.assertEqual(view(15)[2], 768)
        self.d.model.side_effect = [prediction(.76)]
        self.d._infer(self.frame, 15, None)
        self.assertEqual(self.d.model.call_count, 1)
        self.assertFalse(self.frame.any())

    def test_previous_location_in_dark_scene(self):
        regions = hand_regions(self.hands, 200, 100)
        view = fallback(self.frame.copy(), self.frame, 15, [180, 80, 200, 100],
                        regions, None, 416, 640)
        self.assertEqual(view[1], "Previous Location")
        self.assertEqual(view[3], (80, 25))

    def test_raw_comparison_and_large_pass(self):
        d = self.d
        d.model.side_effect = [prediction(.2), prediction(.51), prediction(), prediction()]
        boxes, _ = d._infer(self.frame, 18, None)
        self.assertEqual(boxes[0][1], .51)
        self.assertIs(d.model.call_args.args[0], self.frame)
        self.assertEqual(d._result[0], "Full Frame (raw)")
        d._retry = None
        d._infer(self.frame, 15, None)
        self.assertEqual(d.model.call_args.kwargs["imgsz"], 768)

    def test_weak_candidate_log_and_raw_confidence(self):
        d = self.d
        d.model.return_value = prediction(.23756)
        d.detect_phone(self.frame, self.hands)
        d.close()
        self.assertEqual(d.weak_log[0][-1], .23756)
        self.assertEqual(d.confidence, .23756)
        for i in range(1, 6):
            d._observe([([1, 2, 21, 32], .23756)], d.last_check + i*.3, "now")
        self.assertFalse(d.events)
        self.assertFalse(d.confirmed)

    def test_tracking_expiry_and_duplicates(self):
        d = self.d
        a = [10, 10, 40, 50]
        b = [15, 14, 45, 54]
        self.assertGreater(iou(a, b), .5)
        d._observe([(a, .61)], 1, "first")
        d._observe([(b, .78)], 1, "replay")
        self.assertFalse(d.events)
        d._observe([], 1.3, "missing")
        self.assertEqual(d.tracking, "History only")
        self.assertFalse(d.boxes)
        d._observe([(b, .73456)], 1.6, "new")
        d._observe([(b, .89)], 1.9, "newer")
        self.assertEqual(d.events, [dict(event="Phone Detected", confidence=.73456, time="new")])
        d._expire(3.2)
        self.assertFalse(d.boxes)
        self.assertEqual(d.confidence, 0)
        d._expire(5)
        self.assertFalse(d.confirmed)
        d._observe([(b, .91)], 1.6, "replay")
        self.assertFalse(d.boxes)

    def test_browser_retries_previous_location_after_full_frame_hit(self):
        d = self.d
        d.prompt_retry = True
        d.model.side_effect = [prediction(.76), prediction(), prediction(.73)]
        first, _ = d._infer(self.frame, 1, None)
        assert d._retry_next
        d._observe(first, 1, "first")
        second, _ = d._infer(self.frame, 2, d._anchor)
        assert d._result[0] == "Previous Location"
        assert not d._retry_next
        d._observe(second, 1.3, "second")
        assert d.model.call_count == 3
        assert len(d.events) == 1

    def test_analytics_and_review(self):
        for stamp in (1, 1.3, 1.6):
            self.d._observe([([1, 1, 20, 20], .41378)], stamp, "10:05:01")
        data = SessionAnalytics(7, 0).finish(2, self.d)
        self.assertEqual(data["timeline"][0]["priority"], "verify")
        self.assertEqual(data["timeline"][0]["confidence"], .41378)
        self.assertEqual(data["timeline"][0]["duration"], .3)

    def test_shutdown(self):
        self.d.model.return_value = prediction()
        self.d.detect_phone(self.frame)
        self.d.close()
        self.d.close()
        self.assertIsNone(self.d._job)
        self.assertEqual(self.d.completed, 1)
        with self.assertRaises(RuntimeError):
            self.d.detect_phone(self.frame)

    def test_metrics(self):
        self.assertIsNone(metrics([(None, True)]))
        result = metrics([(True, True), (False, True), (True, False), (None, False)])
        for key in ("precision", "recall", "f1"):
            self.assertEqual(result[key], .5)
        self.assertEqual(result["false_negatives"], 1)
        self.assertEqual(result["false_positives"], 1)

