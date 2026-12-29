"""Operator-only schema, bootstrap and offline migration commands."""

import argparse
from contextlib import closing
from getpass import getpass
import json
import os
from pathlib import Path
import sqlite3
import sys

from services import institution_db, portal
from services.data_service import hide_evidence, load
from services.institution_trials import MAX_REPORT_BYTES


# Explicit columns keep both dialects stable as the cloud schema evolves.
LEGACY_TABLES = {
    "institution": "id,name",
    "candidates": "id,profile",
    "accounts": "email,digest,role,cid,org,enabled",
    "roster": "cid,owner,archived,org",
    "schedule": "id,exam,subject,day,minutes,examiner,instructions,org",
    "assignments": "id,exam_id,cid",
    "exams": "session,snapshot",
    "runs": "session,assignment,started,completed,seconds,observations,calibration,consent",
}


def import_legacy(store, root):
    """Copy a stopped local workspace into an empty cloud schema in one transaction."""
    sqlite_path = root / ".proctorlens" / "workspace.sqlite3"
    if not sqlite_path.is_file():
        raise ValueError("The selected workspace does not contain an institutional SQLite database.")
    with closing(sqlite3.connect(sqlite_path.as_uri() + "?mode=ro", uri=True)) as source, store.connection() as db:
        source.row_factory = sqlite3.Row
        source.execute("BEGIN")
        if source.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Foreign-key inconsistencies must be resolved on a copy of the local workspace.")
        db.lock()
        if db.execute("SELECT 1 FROM institution").fetchone():
            raise ValueError("Import requires an empty destination. Restore into a separate schema for a retry.")
        if not source.execute("SELECT 1 FROM accounts WHERE role=? AND enabled=1", (portal.ADMIN,)).fetchone():
            raise ValueError("The local workspace must have an active administrator.")
        for table, columns in LEGACY_TABLES.items():
            markers = ",".join("?" for _ in columns.split(","))
            for row in source.execute(f"SELECT {columns} FROM {table}"):
                db.execute(f"INSERT INTO {table}({columns}) VALUES({markers})", tuple(row))
        if source.execute("""SELECT 1 FROM sqlite_master WHERE type='table'
                             AND name='assignment_cancellations'""").fetchone():
            for row in source.execute("SELECT assignment,cancelled_at FROM assignment_cancellations"):
                db.execute("INSERT INTO assignment_cancellations(assignment,cancelled_at) VALUES(?,?)", tuple(row))
        verified = set()
        for row in source.execute("""SELECT r.session,e.snapshot FROM runs r JOIN exams e USING(session)
                                      WHERE r.completed IS NOT NULL"""):
            sid = row["session"]
            files, errors = load(root, sid)
            if errors or sid not in files:
                raise ValueError("A completed local run has a missing or unreadable report. Import rolled back.")
            record = dict(files[sid], **json.loads(row["snapshot"]))
            record.update(session_id=sid, reviewer_remarks=[], mysql_status="institutional", synthetic=False)
            record.pop("mysql_server", None)
            record.pop("mysql_session_id", None)
            hide_evidence(record)
            payload = json.dumps(record, allow_nan=False)
            if len(payload.encode()) > MAX_REPORT_BYTES:
                raise ValueError("A historical report exceeds the supported size. Import rolled back.")
            db.execute("INSERT INTO browser_reports(session,summary) VALUES(?,?)", (sid, payload))
            verified.add(sid)
        for row in source.execute("SELECT session,episode,state,remarks,reviewer,recorded_at FROM reviews ORDER BY id"):
            if row["session"] in verified:
                db.execute("""INSERT INTO reviews(session,episode,state,remarks,reviewer,recorded_at)
                              VALUES(?,?,?,?,?,?)""", tuple(row))
        portal.audit(db, "operator", "legacy_workspace_imported", f"{len(verified)} verified reports")
    return len(verified)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    commands = args.add_subparsers(dest="command", required=True)
    for name in ("migrate", "bootstrap", "health"):
        commands.add_parser(name)
    command = commands.add_parser("import-legacy")
    command.add_argument("workspace", type=Path)
    options = args.parse_args()
    try:
        store = institution_db.InstitutionStore.from_settings(os.getenv)
        if options.command == "migrate":
            institution_db.migrate(store)
            print("Institutional schema is ready.")
        elif options.command == "bootstrap":
            if not sys.stdin.isatty():
                raise ValueError("Bootstrap requires an interactive operator terminal.")
            name = input("Institution name: ")
            email = input("Administrator email: ")
            password = getpass("Administrator password: ")
            if password != getpass("Confirm password: "):
                raise ValueError("Passwords did not match.")
            portal.setup(store, name, email, password)
            print("Administrator created.")
        elif options.command == "import-legacy":
            count = import_legacy(store, options.workspace.resolve())
            print(f"Imported the institutional workspace and {count} verified historical reports.")
        else:
            institution_db.check(store)
            print("Verified TLS and institutional schema are ready.")
    except portal.AlreadyInitialized:
        print("Administrator setup already completed.")
        return 0
    except sqlite3.Error:
        print("Legacy workspace could not be read. Verify the database copy and schema before retrying.", file=sys.stderr)
        return 1
    except (institution_db.StorageUnavailable, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
