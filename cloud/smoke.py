"""Download pinned models and exercise the cloud pipeline with a generated frame."""
import json
import logging
from pathlib import Path
import sys
from time import perf_counter, sleep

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


def capacity_trial(root, clients):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    import av
    import numpy as np
    import psutil
    from video_processor import ExamVideoProcessor, TrialBusyError

    process = psutil.Process()
    attempts = Barrier(clients)
    resolved = Barrier(clients)

    def client():
        attempts.wait(timeout=10)
        issued_at = perf_counter()
        try:
            processor = ExamVideoProcessor(root, consent=True, minutes=1, cloud=True)
        except TrialBusyError:
            resolved.wait(timeout=60)
            return None
        try:
            startup_s = perf_counter() - issued_at
            resolved.wait(timeout=60)
            max_rss = process.memory_info().rss
            process.cpu_percent()
            stamp = perf_counter()
            deadline = stamp + 4
            while perf_counter() < deadline:
                frame = av.VideoFrame.from_ndarray(np.zeros((480, 640, 3), np.uint8), format="bgr24")
                output = processor.recv(frame)
                if output.width != 1120 or processor.status()["error"]:
                    raise RuntimeError("Generated-frame monitoring failed.")
                max_rss = max(max_rss, process.memory_info().rss)
                stamp += 1 / 12
                sleep(max(0, stamp - perf_counter()))
            cpu_percent = process.cpu_percent()
        finally:
            processor.stop()
        summary = processor.status()["summary"]
        if not summary or not summary["synthetic"] or processor.status()["error"]:
            raise RuntimeError("Generated trial failed to finalize.")
        return {"startup_s": round(startup_s, 3), "cpu_percent_of_one_core": round(cpu_percent, 1),
                "rss_mib": round(max_rss / 1024**2, 1), "fps": round(summary["average_webcam_fps"], 2),
                "frame_gaps": summary["frame_gaps"], "session_id": summary["session_id"]}

    with ThreadPoolExecutor(max_workers=clients) as pool:
        admitted = [item for item in pool.map(lambda _: client(), range(clients)) if item is not None]
    if len(admitted) != 1:
        raise RuntimeError("Browser admission exceeded its configured capacity.")
    return dict(contenders=clients, admitted=1, busy=clients - 1, **admitted[0])


def main():
    configure_runtime()
    logging.basicConfig(level=logging.INFO)

    import torch

    if torch.version.cuda is not None or torch.version.hip is not None:
        raise RuntimeError("Run the smoke test with the pinned CPU-only PyTorch wheel.")
    root = Path(__file__).resolve().parents[1]
    if sys.argv[1:] == ["--capacity"]:
        results = [capacity_trial(root, clients) for clients in (1, 2, 3, 5)]
        sessions = {item.pop("session_id") for item in results}
        if len(sessions) != len(results):
            raise RuntimeError("Generated trials reused a report session ID.")
        print(json.dumps(results, sort_keys=True))
        return
    metrics = {label: trial(root) for label in ("cold", "warm")}
    if sys.platform == "linux":
        import resource

        metrics["peak_process_rss_mib"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    print(json.dumps(metrics, sort_keys=True))
    print("Cloud smoke passed: cold and warm startup, CPU frame inference and synthetic trial cleanup.")


if __name__ == "__main__":
    main()
