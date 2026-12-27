"""Download pinned models and exercise the cloud pipeline with a generated frame."""
import json
import logging
from pathlib import Path
import sys
from time import perf_counter

from cloud_models import configure_runtime


def trial(root):
    import av
    import numpy as np
    from video_processor import ExamVideoProcessor

    started = perf_counter()
    processor = ExamVideoProcessor(root, consent=True, minutes=1, cloud=True)
    startup_s = perf_counter() - started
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
        latency_ms = detector.latency_ms
    finally:
        processor.stop()
    status = processor.status()
    summary = status["summary"]
    if (status["error"] or not status["ended"] or summary is None or not summary["synthetic"]
            or not summary["browser_camera_consent"] or summary["automatic_evidence_consent"]):
        raise RuntimeError("The synthetic cloud trial did not finalize as expected.")
    return {"startup_s": round(startup_s, 3), "generated_frame_yolo_ms": round(latency_ms, 2)}


def main():
    configure_runtime()
    logging.basicConfig(level=logging.INFO)

    import torch

    if torch.version.cuda is not None or torch.version.hip is not None:
        raise RuntimeError("Run the smoke test with the pinned CPU-only PyTorch wheel.")
    root = Path(__file__).resolve().parents[1]
    metrics = {label: trial(root) for label in ("cold", "warm")}
    if sys.platform == "linux":
        import resource

        metrics["peak_process_rss_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    print(json.dumps(metrics, sort_keys=True))
    print("Cloud smoke passed: cold and warm startup, CPU frame inference and synthetic trial cleanup.")


if __name__ == "__main__":
    main()
