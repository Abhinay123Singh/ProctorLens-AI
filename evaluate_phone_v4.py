"""Paired local phone-presence evaluation, no downloads or webcam.

CSV columns: path,label,category,frame
label: 1 phone, 0 absent, blank unknown. Paths relative to the CSV.
frame: optional zero-based video frame. Without it the label must apply to
the entire clip. Use separate rows for changing labels. Category is free text.
Still images and specific frames use a fixed offline fallback sweep. Whole
clips use the normal schedule. Scores measure presence, not localization.
"""
import argparse
import csv
import json
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path

import cv2

from phone_detection import PhoneDetector
from phone_views import SIZES, hand_regions


def metrics(pairs):
    labeled = [(y, p) for y, p in pairs if y is not None]
    if not labeled:
        return None
    tp = sum(y and p for y, p in labeled)
    fp = sum(not y and p for y, p in labeled)
    fn = sum(y and not p for y, p in labeled)
    return dict(labeled=len(labeled), true_positives=tp, false_positives=fp,
                false_negatives=fn, precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None,
                f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None)


def frames(path, index, stride):
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Cannot decode {path}")
        yield image, None
        return
    cap = cv2.VideoCapture(str(path))
    try:
        if index is not None:
            if index < 0 or (index and not cap.set(cv2.CAP_PROP_POS_FRAMES, index)):
                raise ValueError(f"Cannot seek to {index}")
            ok, frame = cap.read()
            if not ok:
                raise ValueError(f"Unavailable frame {index}")
            yield frame, None
            return
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps > 0:
            raise ValueError(f"Missing FPS: {path}")
        i = 0
        step = stride or max(1, round(0.3*fps))
        while cap.grab():
            if i % step == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    raise ValueError(f"Cannot decode {path} frame {i}")
                yield frame, i/fps
            i += 1
        if not i:
            raise ValueError(f"Empty clip: {path}")
    finally:
        cap.release()


def evaluate(args, model, size):
    # The archived detector is only needed for the optional paired evaluation.
    from phone_detection_phase5_backup import PhoneDetector as V3

    # Read the exact same decoded pixels for both versions.
    weights = Path(__file__).with_name(f"yolo11{model}.pt")
    if not weights.is_file():
        raise FileNotFoundError(weights)
    results = defaultdict(list)
    elapsed = defaultdict(list)
    with ExitStack() as stack:
        v4 = PhoneDetector(model, size, confirm=args.confirm, higher=args.higher or None)
        stack.callback(v4.close)
        v3 = V3(model, size)
        stack.callback(v3.close)
        detectors = {"V3": v3, "V4": v4}
        if args.raw:
            v4.enhance_frame = lambda frame: frame
        tracker = None
        if not args.no_hands:
            from hand_tracking import HandTracker
            tracker = HandTracker()
            stack.callback(tracker.close)
        counter = 0
        file = stack.enter_context(args.manifest.open(encoding="utf-8-sig", newline=""))
        for row in csv.DictReader(file):
            label = (row.get("label") or "").strip()
            if label not in ("", "0", "1"):
                raise ValueError("Labels must be 0, 1 or blank")
            truth = label == "1" if label else None
            path = args.manifest.parent / row["path"]
            index = int(row["frame"]) if row.get("frame") else None
            for d in detectors.values():
                d._retry = d._anchor = None
                d.history.clear()
                d.confirmed = False
                d._last_hit = d._last_sample = float("-inf")
                d._stamp = None
                d.misses = 0
            for cycle, (image, stamp) in enumerate(frames(path, index, args.stride), 1):
                counter += 1
                if tracker:
                    _, hands = tracker.detect_hands(image.copy(), counter*300)
                    v4._regions = hand_regions(hands, image.shape[1], image.shape[0])
                for version, d in detectors.items():
                    if counter == 1:
                        d._infer(image, 1, None)  # warm up once
                    best = 0
                    # No synthetic temporal votes on a single photograph.
                    passes = (3, 6, 9, 12, 15, 18) if stamp is None else (cycle,)
                    for n in passes:
                        if stamp is None:
                            d._retry = None
                        else:
                            d._expire(stamp)
                        boxes, ms = d._infer(image, n, d._anchor)
                        elapsed[version].append(ms)
                        if boxes:
                            best = max(best, boxes[0][1])
                        if stamp is not None:
                            d._observe(boxes, stamp, str(stamp))
                    category = row.get("category") or "unspecified"
                    results[(version, category)].append((truth, best))
        if not counter:
            raise ValueError("No inputs")
    for version in detectors:
        times = elapsed[version]
        groups = {key: values for (v, key), values in results.items() if v == version}
        overall = [item for group in groups.values() for item in group]
        for category, data in [("ALL", overall), *groups.items()]:
            print(json.dumps(dict(version=version, model=model, size=size, category=category,
                                  samples=len(data), raw_v4=args.raw, hands_v4=not args.no_hands,
                                  mean_inference_ms=round(sum(times)/len(times), 2)
                                  if category == "ALL" else None,
                                  candidates=metrics([(y, score > 0) for y, score in data]),
                                  threshold=args.confirm,
                                  strong=metrics([(y, score >= args.confirm) for y, score in data]))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--model", nargs="+", choices=("n", "s"), default=["n"])
    parser.add_argument("--size", nargs="+", type=int, choices=SIZES, default=[640])
    parser.add_argument("--higher", type=int, choices=(0, *SIZES), default=768)
    parser.add_argument("--confirm", type=float, default=.35)
    parser.add_argument("--stride", type=int, default=0, help="Video frame step, default about 0.3s")
    parser.add_argument("--no-hands", action="store_true")
    parser.add_argument("--raw", action="store_true", help="Disable V4 enhancement")
    options = parser.parse_args()
    for variant in options.model:
        for resolution in options.size:
            evaluate(options, variant, resolution)

