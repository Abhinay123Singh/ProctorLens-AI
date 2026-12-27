"""Single local OpenCV window. Importing this module never starts a process."""
import json
import os
import subprocess
import sys
from pathlib import Path


def acquire(root):
    """Keep the handle open for the life of the monitoring process."""
    directory = root / ".proctorlens"
    directory.mkdir(exist_ok=True)
    handle = (directory/"camera.lock").open("a+b")
    handle.seek(0)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def busy(root):
    handle = acquire(root)
    if not handle:
        return True
    handle.close()
    return False


def launch(root, token, aid, consent):
    from .portal import prepare
    prepare(root,token,aid)
    if busy(root):
        raise RuntimeError("A monitor is already running.")
    child = subprocess.Popen([sys.executable, str(root/"test_combined_phone.py"), "--workspace"],
                             cwd=root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, shell=False)
    with child.stdin:
        child.stdin.write(json.dumps({"token":token,"aid":aid,"consent":consent}).encode("ascii"))
    return child
