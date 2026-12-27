import unittest
from copy import deepcopy

from review_engine import ReviewEngine


class ReviewTests(unittest.TestCase):
    def test_duplicates_and_evidence(self):
        rows = [dict(event="Phone Detected", start_s=t, duration=4,
                     confidence=.8, evidence_path=f"{t}.jpg") for t in (3, 1, 12)]
        original = deepcopy(rows)
        first, second = ReviewEngine().aggregate(rows)
        self.assertEqual(rows, original)
        self.assertEqual(first["frequency"], 2)
        self.assertEqual(first["duration"], 6)
        self.assertEqual(first["evidence"], ["1.jpg", "3.jpg"])
        self.assertEqual(second["start_s"], 12)

    def test_overlap_family(self):
        rows = [dict(event=name, start_s=2, duration=3) for name in
                ("Head Deviation", "Gaze Deviation", "No Face", "Frequent Finger Changes")]
        engine = ReviewEngine()
        head, gaze, face, hand = engine.aggregate(rows)
        self.assertEqual(head["overlaps"], [2, 3, 4])
        self.assertEqual(head["priority"], "standard")
        self.assertEqual(gaze["corroboration"], [])
        self.assertEqual(face["priority"], "quality")
        self.assertEqual(hand["priority"], "context")
        rows.append(dict(event="Phone Detected", start_s=3, confidence=.9))
        result = engine.aggregate(rows)
        self.assertEqual(result[-1]["corroboration"], ["orientation"])
        self.assertEqual(result[0]["priority"], "earlier")

    def test_uncertainty(self):
        for score in (None, .2, 2):
            phone, head, gaze = ReviewEngine().aggregate([
                dict(event="Phone Detected", confidence=score, start_s=0, duration=20),
                dict(event="Head Deviation", start_s=1, duration=3),
                dict(event="Gaze Deviation", uncertain=True, start_s=2, duration=12)])
            self.assertTrue(phone["uncertain"])
            self.assertEqual(phone["priority"], "verify")
            self.assertEqual(head["priority"], "standard")
            self.assertEqual(gaze["priority"], "quality")

    def test_legacy_and_missing(self):
        result = ReviewEngine().aggregate([
            dict(event="Head Deviation", time="00:00:12", duration=3),
            dict(event="Phone Detected", time="00:00:10", confidence=.7),
            dict(event="Phone Detected"), dict(event="Phone Detected")])
        self.assertEqual(len(result), 4)
        self.assertEqual(result[0]["start_s"], 9)
        self.assertEqual(result[1]["overlaps"], [1])
        self.assertIsNone(result[-1]["duration"])
        self.assertIsNone(result[-1]["start_s"])

    def test_gap_is_not_measured(self):
        rows = [dict(event="Head Deviation", start_s=t, duration=2) for t in (0, 3)]
        rows.append(dict(event="Phone Detected", start_s=2.5, confidence=.9))
        head, phone = ReviewEngine(merge_gap=1, long_seconds=4).aggregate(rows)
        self.assertEqual(head["duration"], 4)
        self.assertEqual(head["priority"], "earlier")
        self.assertEqual(phone["overlaps"], [])

