"""Offline hand label and finger geometry regressions."""
from types import SimpleNamespace

from hand_tracking import HandTracker


def point(x, y, z=0):
    return SimpleNamespace(x=x, y=y, z=z)


def open_hand():
    landmarks = [point(0, 0)]
    landmarks.extend([point(-0.3, 0.3), point(-0.7, 0.5),
                      point(-1.0, 0.7), point(-1.3, 0.9)])
    for x in (-0.5, -0.1, 0.3, 0.7):
        landmarks.extend([point(x, y) for y in (1, 1.4, 1.7, 2)])
    return landmarks


def test_hand_label_respects_mirroring_and_confidence():
    left = SimpleNamespace(category_name="Left", score=0.95)
    assert HandTracker.hand_label(left) == "Left"
    assert HandTracker.hand_label(left, mirrored=False) == "Right"
    left.score = 0.55
    assert HandTracker.hand_label(left) == "Unknown"
    assert HandTracker.hand_label(None) == "Unknown"


def test_finger_count_with_mirrored_and_folded_thumb():
    tracker = HandTracker.__new__(HandTracker)
    hand = open_hand()
    assert tracker.count_fingers(hand) == [1, 1, 1, 1, 1]
    mirrored = [point(-p.x, p.y, p.z) for p in hand]
    assert tracker.count_fingers(mirrored) == [1, 1, 1, 1, 1]
    hand[2:5] = [point(-0.2, 0.5), point(0.2, 0.5), point(0.6, 0.5)]
    assert tracker.count_fingers(hand) == [0, 1, 1, 1, 1]
    hand[7:9] = [point(-0.5, 1.4, 0.3), point(-0.5, 1, 0.3)]
    assert tracker.count_fingers(hand) == [0, 0, 1, 1, 1]
