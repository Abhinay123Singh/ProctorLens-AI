"""Local webcam evidence. Automatic recording requires per-session opt-in."""
import argparse
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

import cv2


TYPES = {"Phone Detected": "phone", "No Face": "face_absence",
         "Multiple Faces": "multiple_faces", "Head Deviation": "head_deviation",
         "Gaze Deviation": "gaze_deviation"}


def safe_id(value):
    if value is None or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(value)):
        raise ValueError("Invalid session identifier")
    return str(value)


def checked(path):
    # Reject redirected evidence roots and session directories, including junctions.
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError("Redirected evidence path")
    return path


class EvidenceCapture:
    def __init__(self, session_id=None, *, consent=False, enabled_types=None,
                 cooldown=3, limit=100, annotate=False, root=None, capacity=3,
                 phone_min=0.35):
        self.evidence_dir = Path(root or Path(__file__).resolve().parent / "evidence").absolute()
        self.session = safe_id(session_id) if session_id is not None else None
        self.enabled = consent is True and self.session is not None
        self.types = set(TYPES if enabled_types is None else enabled_types)
        self.cooldown = cooldown
        self.phone_min = phone_min
        self.limit = limit
        self.annotate = annotate
        self.last = {}
        self.jobs = {}
        self.files = {}
        self.failures = {}
        self.slots = BoundedSemaphore(capacity)
        self.pool = ThreadPoolExecutor(max_workers=1) if self.enabled else None

    def folder(self, session):
        return checked(checked(self.evidence_dir) / ("session_" + safe_id(session)))

    def _write(self, frame, name, session, captured):
        folder = self.folder(session)
        folder.mkdir(parents=True, exist_ok=True)
        checked(folder)
        slug = re.sub(r"[^A-Za-z0-9_-]", "_", name)[:48] or "image"
        path = folder / f"{slug}_{captured:%Y%m%d_%H%M%S_%f}_{uuid4().hex}.jpg"
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok or not encoded.size:
            raise OSError("Image encoding failed")
        # Exclusive creation avoids overwrites and existing file symlinks.
        with path.open("xb") as output:
            if output.write(encoded.tobytes()) != encoded.nbytes:
                raise OSError("Incomplete image")
        if path.stat().st_size != encoded.nbytes:
            raise OSError("Image size mismatch")
        return path

    def capture(self, frame, event_name, session_id):
        """Legacy manual S-key screenshot. Automatic callers must use submit."""
        if frame is None or not frame.size:
            return None
        try:
            return str(self._write(frame, event_name, session_id, datetime.now()))
        except (ValueError, OSError, cv2.error):
            return None

    def _save(self, frame, event, captured, box, score):
        path = self._write(frame, TYPES[event], self.session, captured)
        refs = {"evidence": path.relative_to(self.evidence_dir.parent).as_posix(),
                "captured_at": captured.isoformat()}
        if self.annotate:
            try:
                copy = frame.copy()
                if box is not None:
                    cv2.rectangle(copy, tuple(box[:2]), tuple(box[2:]), (0, 175, 255), 2)
                text = f"{captured:%Y-%m-%d %H:%M:%S} {event}"
                if score is not None:
                    text += f" {score:.2%}"
                cv2.putText(copy, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX,
                            .52, (0, 200, 255), 2)
                other = self._write(copy, TYPES[event]+"_marked", self.session, captured)
                refs["annotated"] = other.relative_to(self.evidence_dir.parent).as_posix()
            except (ValueError, OSError, cv2.error):
                refs["annotation_failed"] = True
        return refs

    def submit(self, event_id, event, frame, stamp, captured, box=None, score=None):
        """Called once on an issued warning or a new confirmed phone episode."""
        if (not self.enabled or event not in TYPES or event not in self.types
                or event_id in self.jobs or event_id in self.failures):
            return False
        if event == "Phone Detected" and (score is None or not self.phone_min <= score <= 1):
            return False
        if frame is None or not frame.size:
            self.failures[event_id] = "Missing frame"
        elif stamp - self.last.get(event, float("-inf")) < self.cooldown:
            self.failures[event_id] = "Cooldown"
        elif len(self.jobs) >= self.limit or not self.slots.acquire(blocking=False):
            self.failures[event_id] = "Storage or queue limit"
        else:
            try:
                future = self.pool.submit(self._save, frame.copy(), event, captured, box, score)
            except Exception:
                self.slots.release()
                self.failures[event_id] = "Could not queue image"
                return False
            future.add_done_callback(lambda _: self.slots.release())
            self.jobs[event_id] = future
            self.last[event] = stamp
            return True
        return False

    def phone(self, index, event, frame, stamp, captured, box):
        self.submit(f"phone-{index}", event["event"], frame, stamp, captured,
                    box, event["confidence"])

    def close(self):
        if self.pool:
            self.enabled = False
            self.pool.shutdown(wait=True)
            for key, job in self.jobs.items():
                try:
                    self.files[key] = job.result()
                except Exception:
                    self.failures[key] = "Image write failed"
            self.pool = None
        return self.files

    def retention(self, session, days, *, delete=False):
        """Explicit, session-scoped cleanup. Only Phase 7 filenames qualify."""
        if not isinstance(days, int) or days < 0:
            raise ValueError("Expected non-negative days")
        cutoff = time.time() - days * 86400
        paths = []
        for path in self.folder(session).glob("*.jpg"):
            if (not path.is_symlink() and path.is_file()
                    and re.fullmatch(r"[a-z_]+_\d{8}_\d{6}_\d{6}_[0-9a-f]{32}\.jpg", path.name)
                    and checked(path).stat().st_mtime <= cutoff):
                paths.append(path)
                if delete:
                    path.unlink()
        return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Preview expired local evidence")
    parser.add_argument("session")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--delete", action="store_true")
    args = parser.parse_args()
    store = EvidenceCapture()
    for item in store.retention(args.session, args.days):
        print(item.name)
    if args.delete and input("Permanently remove matching images? Type DELETE: ") == "DELETE":
        store.retention(args.session, args.days, delete=True)

