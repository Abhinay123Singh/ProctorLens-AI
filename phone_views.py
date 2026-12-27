"""Geometry and bounded fallback search for V4. Coordinates use xyxy edges."""
import math
import cv2


SIZES = (416, 640, 768, 960)


def restore(box, width, height, offset=(0, 0), rotated=False):
    x1, y1, x2, y2 = box
    if rotated == "ccw":
        x1, y1, x2, y2 = width - y2, x1, width - y1, x2
    elif rotated:
        x1, y1, x2, y2 = y1, height - x2, y2, height - x1
    dx, dy = offset
    return [max(0, min(limit, round(value + shift)))
            for value, shift, limit in zip((x1, y1, x2, y2), (dx, dy, dx, dy),
                                           (width, height, width, height))]


def hand_regions(hands, width, height):
    """Pad beyond fingers and wrist. Missing landmarks give no search hint."""
    regions = []
    for hand in (hands or [])[:2]:
        points = hand.get("points") if hand else None
        if not points or len(points) < 5:
            continue
        if not all(p and len(p) == 2 and all(math.isfinite(v) for v in p) for p in points):
            continue
        xs, ys = zip(*points)
        span = max(max(xs)-min(xs), max(ys)-min(ys))
        if span < 3:
            continue
        pad = max(min(width, height)*0.14, span*0.85)
        roi = restore((min(xs)-pad, min(ys)-pad, max(xs)+pad, max(ys)+pad),
                      width, height)
        if roi[2]-roi[0] >= 16 and roi[3]-roi[1] >= 16:
            regions.append(roi)
    return regions


def area(box):
    return max(0, box[2]-box[0]) * max(0, box[3]-box[1])


def iou(a, b):
    intersection = area([max(a[0], b[0]), max(a[1], b[1]),
                         min(a[2], b[2]), min(a[3], b[3])])
    return intersection / max(1, area(a) + area(b) - intersection)


def nearby(a, b):
    """Allow moderate translation with similar size when a hand moves."""
    if iou(a, b) >= 0.18:
        return True
    if min(area(a), area(b)) < 0.4 * max(area(a), area(b)):
        return False
    for i in (0, 1):
        span = max(a[i+2]-a[i], b[i+2]-b[i])
        if abs(a[i]+a[i+2]-b[i]-b[i+2]) > 1.6 * span:
            return False
    return True


def crop_box(w, h, tile, anchor=None):
    rw, rh = max(1, w*3//5), max(1, h*3//4)
    if anchor is None:
        x, y = (tile % 2)*(w-rw), (1-(tile%4)//2)*(h-rh)
    else:
        x = min(w-rw, max(0, (anchor[0]+anchor[2]-rw)//2))
        y = min(h-rh, max(0, (anchor[1]+anchor[3]-rh)//2))
    return x, y, x+rw, y+rh


def fallback(frame, original, cycle, anchor, regions, retry, size, higher):
    """Choose ONE extra pass. A successful view can be retried for confirmation."""
    h, w = frame.shape[:2]
    slot = cycle // 3 - 1
    actions = ["cw", "tile", "ccw", "tile", "large", "tile"]
    if regions:
        actions = ["hand", "cw", "hand", "ccw", "tile", "large"]
    if original is not frame and slot // 6 % 2 == 0:
        actions[4 if regions else 5] = "original"
    # Reacquire a moving object while the previous position is still useful.
    # Leave alternate slots available to rotations, hands and larger inputs.
    if anchor is not None and slot % 2 == (0 if regions else 1):
        actions[slot % 6] = "previous"
    action, index = retry or (actions[slot % 6], None)
    offset, rotation = (0, 0), False
    if action in ("cw", "ccw"):
        code = cv2.ROTATE_90_CLOCKWISE if action == "cw" else cv2.ROTATE_90_COUNTERCLOCKWISE
        view, source, rotation = cv2.rotate(frame, code), "Rotation", action
    elif action == "large" and higher and higher > size:
        view, source, size = frame, "Full Frame", higher
    elif action == "original" and original is not frame:
        view, source = original, "Full Frame (raw)"
    else:
        if action == "hand" and regions:
            if index is None:
                index = int(slot % 6 == 2)
            bounds = regions[index % len(regions)]
            source = "Hand ROI"
        elif anchor is not None:
            bounds = crop_box(w, h, 0, anchor)
            source, action = "Previous Location", "previous"
        else:
            if index is None:
                index = (cycle//6 - 1) % 4
                if regions:
                    # In poor lighting every other tile slot tests the raw view.
                    index = (slot // (12 if original is not frame else 6)) % 4
            bounds = crop_box(w, h, index)
            source, action = "Frame ROI", "tile"
        x, y, right, bottom = bounds
        view, offset = frame[y:bottom, x:right], (x, y)
    return view, source, size, offset, rotation, (action, index)

