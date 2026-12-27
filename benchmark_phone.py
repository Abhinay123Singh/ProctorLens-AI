"""CPU single-pass comparison. Optional folder must contain phone-free photos."""
import argparse
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from ultralytics import YOLO


def negatives(folder):
    if folder:
        for path in sorted(folder.rglob("*")):
            if path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                frame = cv2.imread(str(path))
                if frame is None:
                    raise ValueError(path)
                yield path.name, frame
        return
    for name, w, h, color in [
        ("wallet", 300, 210, (35, 55, 85)),
        ("notebook", 350, 480, (160, 80, 40)),
        ("remote", 100, 350, (40, 40, 40)),
    ]:
        frame = np.full((720, 1280, 3), 175, np.uint8)
        obj = frame[120:120+h, 420:420+w]
        obj[:] = color
        cv2.rectangle(obj, (8, 8), (w-9, h-9), (130, 130, 130), 2)
        if name == "wallet":
            cv2.line(obj, (18, 0), (18, h), (20, 20, 20), 4)
        elif name == "notebook":
            for y in range(20, h, 20):
                cv2.circle(obj, (14, y), 5, (230, 230, 230), -1)
        else:
            for y in range(50, h-20, 26):
                for x in (25, 50, 75):
                    cv2.circle(obj, (x, y), 7, (180, 180, 180), -1)
        yield "synthetic-" + name, frame


def check_phone_images(paths):
    """Check positive photos with the desktop model, frame size and thresholds."""
    from phone_detection import PhoneDetector

    detector = PhoneDetector("n", 416, higher=640)
    try:
        label = detector.model.names[67]
        if label != "cell phone":
            raise ValueError(f"YOLO11n class 67 is {label!r}, expected 'cell phone'")
        print(f"{detector.model_name} class 67: {label}")
        all_strong = True
        for path in paths:
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError(f"Cannot read phone image: {path}")
            frame = cv2.resize(cv2.flip(image, 1), (640, 480))
            detector._retry = None
            scores = []
            for cycle in (1, 3, 6, 9):
                boxes, _ = detector._infer(frame, cycle, None)
                scores.extend(score for _, score in boxes)
            best = max(scores, default=0.0)
            strong = best >= detector.confirm_threshold
            all_strong = all_strong and strong
            print(f"{path.name}: best class-67 confidence {best:.3f}, "
                  f"strong still-image candidate: {strong}")
        return all_strong
    finally:
        detector.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--negatives", type=Path)
    parser.add_argument("--pipeline", action="store_true",
                        help="Exercise 24 V3 samples per negative image at n/640")
    parser.add_argument("--phone-image", action="append", type=Path, metavar="PATH",
                        help="Check a known positive still photo through the desktop inference path")
    args = parser.parse_args()
    if args.phone_image:
        raise SystemExit(0 if check_phone_images(args.phone_image) else 1)
    images = list(negatives(args.negatives))
    if not images:
        parser.error("No negative images found")
    if args.pipeline:
        from phone_detection import PhoneDetector
        detector = PhoneDetector()
        try:
            for name, frame in images:
                detector._retry = None
                flagged = []
                anchor = None
                for cycle in range(1, 25):
                    boxes, _ = detector._infer(frame, cycle, anchor)
                    if boxes:
                        flagged.append(cycle)
                        anchor = boxes[0][0]
                print(name, "flagged samples", flagged)
        finally:
            detector.close()
        raise SystemExit
    for variant in "ns":
        model = YOLO(str(Path(__file__).with_name(f"yolo11{variant}.pt")))
        for size in (416, 640, 960):
            options = dict(conf=0.15, imgsz=size, classes=[67], device="cpu", verbose=False)
            model(images[0][1], **options)
            flagged = set()
            start = perf_counter()
            for name, frame in images * 3:
                if len(model(frame, **options)[0].boxes):
                    flagged.add(name)
            elapsed = (perf_counter() - start) / (3 * len(images))
            print(variant, size, f"{elapsed*1000:.1f} ms {1/elapsed:.2f} FPS",
                  "flagged", sorted(flagged), flush=True)

