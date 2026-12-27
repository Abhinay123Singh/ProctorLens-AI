"""Download pinned models and exercise the cloud pipeline with a generated frame."""
import logging
from pathlib import Path

from cloud_models import configure_runtime


def main():
    configure_runtime()
    logging.basicConfig(level=logging.INFO)

    import av
    import numpy as np
    import torch
    from video_processor import ExamVideoProcessor

    if torch.version.cuda is not None or torch.version.hip is not None:
        raise RuntimeError("Run the smoke test with the pinned CPU-only PyTorch wheel.")
    root = Path(__file__).resolve().parents[1]
    processor = ExamVideoProcessor(root, consent=True, minutes=1, cloud=True)
    try:
        frame = av.VideoFrame.from_ndarray(np.zeros((480, 640, 3), np.uint8), format="bgr24")
        output = processor.recv(frame)
        if processor.status()["error"] or (output.width, output.height) != (1120, 480):
            raise RuntimeError("The cloud monitoring pipeline could not process the generated frame.")
        detector = processor.pipeline.phone_detector
        detector._job.result(timeout=30)
        processor.recv(frame)
        if processor.status()["error"] or detector.completed < 1 or detector.model.device.type != "cpu":
            raise RuntimeError("The cloud monitoring pipeline did not complete YOLO inference on CPU.")
    finally:
        processor.stop()
    status = processor.status()
    summary = status["summary"]
    if (status["error"] or not status["ended"] or summary is None or not summary["synthetic"]
            or not summary["browser_camera_consent"] or summary["automatic_evidence_consent"]):
        raise RuntimeError("The synthetic cloud trial did not finalize as expected.")
    print("Cloud smoke passed: three verified models, CPU frame inference and synthetic trial cleanup.")


if __name__ == "__main__":
    main()
