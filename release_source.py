"""Resolve the immutable source revision offered by the hosted application."""
import os
import re
import subprocess


REPOSITORY = "https://github.com/Abhinay123Singh/ProctorLens-AI"


def source_revision(root, configured=None):
    """Use the actual clean checkout, or an operator-supplied archive revision."""
    if configured is not None and (not isinstance(configured, str)
                                   or not re.fullmatch(r"[0-9a-fA-F]{40}", configured)):
        return None
    if not (root / ".git").exists():
        return configured.lower() if configured else None
    try:
        def git(*arguments):
            return subprocess.run(
                ["git", "--no-optional-locks", "-C", str(root), *arguments],
                capture_output=True, text=True, check=True, timeout=5,
            ).stdout.strip()

        revision = git("rev-parse", "HEAD")
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            return None
        if git("status", "--porcelain", "--untracked-files=normal"):
            return None
        if configured and configured.lower() != revision:
            return None
        return revision
    except (OSError, subprocess.SubprocessError):
        return None


def release_requires_revision(host):
    """Hosted users must be offered the exact source before camera access."""
    if os.getenv("PL_REQUIRE_EXACT_SOURCE") == "1":
        return True
    return bool(host and not re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?",
                                          host.lower()))
