"""Allow only referenced local JPEGs inside their own session directory."""
from io import BytesIO
import os
from pathlib import Path
import re
import time
from PIL import Image, ImageOps


def safe_id(value):
    return bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", str(value))) and value is not None


def valid_reference(session_id, reference):
    if not safe_id(session_id) or not isinstance(reference, str):
        return False
    prefix = f"evidence/session_{session_id}/"
    return reference.startswith(prefix) and bool(re.fullmatch(
        r"[a-zA-Z0-9_-]{1,180}\.jpe?g", reference[len(prefix):], re.I))


def resolve(root, session_id, reference):
    if not valid_reference(session_id, reference):
        return None
    path = Path(root).resolve() / reference
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            return None
        info = path.stat()
        retention = os.getenv("PL_EVIDENCE_RETENTION_DAYS")
        if retention is not None:
            days = int(retention)
            if days <= 0 or (time.time() - info.st_mtime) / 86400 >= days:
                return None
        if info.st_nlink == 1 and 0 < info.st_size <= 12_000_000:
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def image(root, session, reference, thumbnail=False):
    if session.get("synthetic") or session.get("automatic_evidence_consent") is False or not any(reference in e.get("evidence", [])
                                           for e in session.get("timeline", [])):
        return None
    path = resolve(root, session["session_id"], reference)
    if not path:
        return None
    try:
        raw = path.read_bytes()
        with Image.open(BytesIO(raw), formats=["JPEG"]) as im:
            if im.width * im.height > 16_000_000:
                return None
            im.load()
            if thumbnail:
                im.thumbnail((560, 340))
                return ImageOps.autocontrast(im.convert("RGB"), cutoff=1, preserve_tone=True)
            return raw
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
