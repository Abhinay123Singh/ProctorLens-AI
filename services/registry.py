"""Private SQLite sidecar. Reviews append to an independent audit log."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import re
import sqlite3
from threading import RLock

FIELDS = ("candidate_id", "candidate", "email", "institution", "exam", "subject", "minutes")
STATES = ("Pending review", "Reviewed", "Dismissed observation", "Needs clarification", "Technical issue")


class DemoWorkspace:
    """One browser session's fictional SQLite database, with no filesystem path."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.lock = RLock()
        self.db.execute("CREATE TABLE demo_reports(session TEXT PRIMARY KEY, summary TEXT NOT NULL)")


def validate(row):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", row["candidate_id"]):
        raise ValueError("Use letters, digits, hyphens or underscores for the ID.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", row["email"]):
        raise ValueError("Enter a valid email address.")
    for key in FIELDS[:-1]:
        value = row[key]
        if not value.strip() or len(value)>160 or not value.isprintable():
            raise ValueError("Complete all fields with printable text up to 160 characters.")
    if not isinstance(row["minutes"], int) or not 1 <= row["minutes"] <= 720:
        raise ValueError("Choose a duration from 1 to 720 minutes.")


@contextmanager
def connection(root):
    if isinstance(root, DemoWorkspace):
        with root.lock, initialized(root.db) as db:
            yield db
        return
    folder = root / ".proctorlens"
    folder.mkdir(exist_ok=True)
    with closing(sqlite3.connect(folder/"workspace.sqlite3", timeout=5)) as db, initialized(db):
        yield db


@contextmanager
def initialized(db):
    with db:
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE IF NOT EXISTS candidates (id TEXT PRIMARY KEY, profile TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS exams (session TEXT PRIMARY KEY, snapshot TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reviews (id INTEGER PRIMARY KEY, session TEXT,
              episode TEXT, state TEXT, remarks TEXT, reviewer TEXT, recorded_at TEXT);
        """)
        yield db


def save(root, row, update=False):
    validate(row)
    with connection(root) as db:
        if update:
            db.execute("UPDATE candidates SET profile=? WHERE id=?", (json.dumps(row), row["candidate_id"]))
        else:
            db.execute("INSERT INTO candidates VALUES (?,?)", (row["candidate_id"], json.dumps(row)))


def link(root, session, profile):
    with connection(root) as db:
        db.execute("INSERT INTO exams VALUES (?,?)", (str(session), json.dumps(profile)))


def record(root, session, episode, state, remarks, reviewer):
    if state not in STATES or not reviewer.strip() or not remarks.strip() or len(remarks)>2000:
        raise ValueError("Supply the reviewer and a remark of up to 2,000 characters.")
    with connection(root) as db:
        db.execute("INSERT INTO reviews(session,episode,state,remarks,reviewer,recorded_at) VALUES (?,?,?,?,?,?)",
                   (session, str(episode), state, remarks.strip(), reviewer.strip(),
                    datetime.now(timezone.utc).isoformat(timespec="seconds")))


def read(root):
    with connection(root) as db:
        profiles = [json.loads(row[0]) for row in db.execute("SELECT profile FROM candidates ORDER BY id")]
        exams = {row[0]:json.loads(row[1]) for row in db.execute("SELECT * FROM exams")}
        audit = [dict(row) for row in db.execute("SELECT * FROM reviews ORDER BY id")]
    return profiles, exams, audit
