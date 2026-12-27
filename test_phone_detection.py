import argparse
import time

import cv2

from phone_detection import PhoneDetector


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("n", "s"), default="n")
    parser.add_argument("--size", type=int, choices=(416, 640, 768, 960), default=416)
    parser.add_argument("--higher", type=int, choices=(0, 416, 640, 768, 960), default=640)
    parser.add_argument("--minimum", type=float, default=0.15)
    parser.add_argument("--confirm", type=float, default=0.35)
    parser.add_argument("--no-hands", action="store_true")
    args = parser.parse_args()
    detector = PhoneDetector(args.model, args.size, minimum=args.minimum,
                             confirm=args.confirm, higher=args.higher or None)
    tracker = None
    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    title = "ExamGuard AI - Phone Detection V4"
    try:
        if not args.no_hands:
            from hand_tracking import HandTracker
            tracker = HandTracker()
        if not camera.isOpened():
            raise RuntimeError("Unable to open camera")
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cv2.namedWindow(title, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(title, 960, 540)
        print("Press Q to exit. Observations require human review.")
        start = time.perf_counter()
        count = 0
        while True:
            ok, frame = camera.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            hands = []
            if tracker:
                stamp = int((time.perf_counter() - start) * 1000)
                _, hands = tracker.detect_hands(frame.copy(), stamp)
            detector.detect_phone(frame, hands)
            detector.draw_boxes(frame)
            count += 1
            fps = count / max(time.perf_counter() - start, 1e-6)
            lines = detector.debug_lines(fps) + ["Human review required"]
            for i, line in enumerate(lines):
                for color, thickness in [((0, 0, 0), 4), ((0, 220, 255), 2)]:
                    cv2.putText(frame, line, (15, 30 + i*30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, thickness)
            cv2.imshow(title, frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()
        if tracker:
            tracker.close()
        detector.close()
        detector.save_diagnostics()
        print("Observations requiring review:", len(detector.events))


if __name__ == "__main__":
    main()
