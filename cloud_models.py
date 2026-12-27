"""Provision only the pinned upstream model artifacts for the synthetic cloud app."""
import hashlib
import logging
import os
from functools import cache
from pathlib import Path
import tempfile
import time
from urllib.request import Request, urlopen


# SHA-256 values and sizes match the existing workstation artifacts.
MODELS = {
    "models/face_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        3758596, "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    ),
    "models/hand_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
        7819105, "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    ),
    "yolo11n.pt": (
        "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt",
        5613764, "0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1",
    ),
}
MIRRORS = {
    "yolo11n.pt": (
        "https://huggingface.co/Ultralytics/YOLO11/resolve/"
        "8b8ac7d1fae7468f85dbf89670dd66f41f485aab/yolo11n.pt",
    ),
}
logger = logging.getLogger(__name__)


def configure_runtime():
    """Cap native threads and disable Ultralytics network checks before imports."""
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "2"
    os.environ["YOLO_AUTOINSTALL"] = "False"
    os.environ["YOLO_OFFLINE"] = "True"


class ModelUnavailable(RuntimeError):
    """A safe, retryable model provisioning error."""


@cache
def model_cache():
    """Keep a private writable cache for the lifetime of the cloud process."""
    return tempfile.TemporaryDirectory(prefix="proctorlens-models-")


def _download(path, url, size, checksum):
    digest = hashlib.sha256()
    received = 0
    deadline = time.monotonic() + 60
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as output:
        temporary = Path(output.name)
    try:
        request = Request(url, headers={"User-Agent": "ProctorLens-model-provisioning"})
        with urlopen(request, timeout=15) as response, temporary.open("wb") as output:
            while chunk := response.read(65536):
                received += len(chunk)
                if received > size or time.monotonic() > deadline:
                    raise ModelUnavailable("Model download exceeded its size or time limit")
                digest.update(chunk)
                output.write(chunk)
        if received != size or digest.hexdigest() != checksum:
            raise ModelUnavailable("Downloaded model failed integrity verification")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def ensure_models(root):
    """Validate cached files, download missing ones atomically, and fail closed."""
    for relative, (url, size, checksum) in MODELS.items():
        path = Path(root) / relative
        try:
            if path.exists():
                with path.open("rb") as existing:
                    valid = path.stat().st_size == size and hashlib.file_digest(
                        existing, "sha256").hexdigest() == checksum
                if not valid:
                    logger.error("Cloud model %s failed cache integrity verification", relative)
                    raise ModelUnavailable(f"Model integrity check failed for {relative}. "
                                           "Restore the pinned model before retrying.")
                logger.info("Cloud model %s verified from cache", relative)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            sources = (url, *MIRRORS.get(relative, ()))
            for index, source in enumerate(sources, start=1):
                try:
                    _download(path, source, size, checksum)
                except (OSError, ValueError, ModelUnavailable) as error:
                    logger.warning("Cloud model %s source %d failed (%s, HTTP status %s)",
                                   relative, index, type(error).__name__, getattr(error, "code", None))
                    if index == len(sources):
                        raise ModelUnavailable(f"Model {relative} is unavailable. Retry model preparation.") from error
                else:
                    logger.info("Cloud model %s downloaded and verified from source %d", relative, index)
                    break
        except ModelUnavailable:
            raise
        except (OSError, ValueError) as error:
            raise ModelUnavailable(f"Model {relative} is unavailable. Check network and storage, then retry.") from error


if __name__ == "__main__":
    ensure_models(Path(__file__).resolve().parent)
    print("All three pinned models verified.")
