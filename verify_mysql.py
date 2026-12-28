"""Check the configured MySQL schema, with an optional rollback-only write check."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import pymysql

from database import Database, MIRROR_DDL, configured, enqueue, has_table, queued_status, retry, target
from services.registry import connection


def verify(db, test_schema, audit=False):
    db.check_schema()
    db.cursor.execute("""SELECT session_id,candidate_name,start_time,end_time,total_warnings,
                         phone_observations,review_required FROM exam_sessions LIMIT 0""")
    db.cursor.execute("""SELECT session_id,event_time,event_name,category,duration,confidence,source
                         FROM exam_events LIMIT 0""")
    print("MySQL connection, required columns, InnoDB engines and session key verified.")
    print("Durable UUID mirror:", "ready" if db.has_mirror_table() else "migration required")
    if audit:
        audit_relationships(db)
    if test_schema is None:
        return
    db.cursor.execute("SELECT DATABASE()")
    if db.cursor.fetchone()[0] != test_schema or not test_schema.endswith("_test"):
        raise RuntimeError("Write check requires the configured schema to end in _test.")
    marker = f"Phase11-{uuid4().hex[:12]}"
    with db.transaction(commit=False):
        sid = db.create_session(marker)
        db.insert_event(sid, "12:34:56", "Phone Detected", "Object Detection", 2.5, 75, "YOLO")
        db.finish_session(sid, 0, 1, True)
        db.cursor.execute(
            """SELECT s.candidate_name,s.end_time,s.phone_observations,s.review_required,
                      e.event_name,e.duration,e.confidence
               FROM exam_sessions s JOIN exam_events e USING (session_id) WHERE s.session_id=%s""",
            (sid,),
        )
        row = db.cursor.fetchone()
        if (not row or row[0] != marker or row[1] is None or row[2:5] != (1, 1, "Phone Detected")
                or float(row[5]) != 2.5 or float(row[6]) != 75):
            raise RuntimeError("The retrieved synthetic session or observation differed from the write.")
    db.cursor.execute(
        """SELECT EXISTS(SELECT 1 FROM exam_sessions WHERE session_id=%s),
                  EXISTS(SELECT 1 FROM exam_events WHERE session_id=%s)""", (sid, sid)
    )
    if db.cursor.fetchone() != (0, 0):
        raise RuntimeError("Synthetic rows remained visible after rollback.")
    print("Synthetic session, observation, completion, retrieval and rollback verified.")


def audit_relationships(db):
    db.cursor.execute(
        """SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE
           WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s AND COLUMN_NAME=%s
             AND REFERENCED_TABLE_SCHEMA=DATABASE() AND REFERENCED_TABLE_NAME=%s
             AND REFERENCED_COLUMN_NAME=%s""",
        ("exam_events", "session_id", "exam_sessions", "session_id"),
    )
    print("Declared session foreign key:", "present" if db.cursor.fetchone()[0] else "absent")
    db.cursor.execute(
        """SELECT (SELECT COUNT(*) FROM exam_sessions), COUNT(*),
                  COUNT(*)-COUNT(s.session_id)
           FROM exam_events e LEFT JOIN exam_sessions s ON s.session_id=e.session_id"""
    )
    sessions, events, orphans = db.cursor.fetchone()
    print(f"Sessions {sessions}, events {events}, orphan events {orphans}.")
    db.cursor.execute("SELECT MAX(session_id) FROM exam_sessions")
    latest = db.cursor.fetchone()[0]
    if latest is not None:
        db.cursor.execute(
            "SELECT event_name,COUNT(*) FROM exam_events WHERE session_id=%s GROUP BY event_name ORDER BY event_name",
            (latest,),
        )
        breakdown = db.cursor.fetchall()
        print(f"Latest MySQL session ID {latest}, mapped events {sum(count for _,count in breakdown)}.")
        for event, count in breakdown:
            print(f"{event}: {count}")


def backfill(root, apply=False):
    """Queue proven local-only canonical reports. Ambiguous old writes require reconciliation."""
    known = set()
    workspace = root / ".proctorlens" / "workspace.sqlite3"
    if workspace.is_file():
        from contextlib import closing
        with closing(sqlite3.connect(workspace.as_uri() + "?mode=ro", uri=True)) as local:
            for table in ("mysql_attempts", "mysql_outbox"):
                if has_table(local, table):
                    known.update(row[0] for row in local.execute(f"SELECT session FROM {table}"))
    reports = root / "reports"
    if reports.resolve() != reports:
        raise ValueError("A redirected reports directory cannot be used for backfill.")
    counts = Counter()
    for file in sorted(reports.glob("review_summary_*.json")):
        session = file.stem.removeprefix("review_summary_")
        if session in known:
            counts["tracked"] += 1
            continue
        try:
            if file.is_symlink() or file.stat().st_size > 25_000_000:
                raise ValueError
            report = json.loads(file.read_text(encoding="utf-8-sig"))
            if not isinstance(report, dict) or report.get("session_id") != session:
                raise ValueError
            recoverable = report.get("mysql_status") in {"pending", "failed"} and report.get("mysql_target") == target()
            if (report.get("mysql_status") != "local" and not recoverable
                    or not re.fullmatch(r"[a-f0-9]{32}", session)):
                counts["unconfirmed_or_legacy"] += 1
                continue
            observations = report["observations"]
            if (not isinstance(observations, list) or not isinstance(report.get("started_at"), str)
                    or not isinstance(report.get("candidate"), str) or not report["candidate"].strip()):
                raise ValueError
            warnings = sum(row["event_id"].startswith("exam-") for row in observations)
            phone_count = sum(row["event_id"].startswith("phone-") for row in observations)
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            counts["unreadable_or_incomplete"] += 1
            continue
        if apply:
            with connection(root) as local:
                local.execute("BEGIN IMMEDIATE")
                enqueue(local, report, report["candidate"], warnings, phone_count)
        counts["eligible"] += 1
    return counts


def sync_check(schema):
    """Check committed synthetic rows and recovery in an explicitly named test schema."""
    if not schema.endswith("_test"):
        raise RuntimeError("Synchronization check requires a dedicated schema ending in _test.")
    with Database() as db:
        db.cursor.execute("SELECT DATABASE()")
        if db.cursor.fetchone()[0] != schema or not db.has_mirror_table():
            raise RuntimeError("The configured test schema must match and have the mirror table.")
    session = uuid4().hex
    start = datetime.now(timezone.utc).isoformat()
    summary = dict(session_id=session, candidate="Synthetic mirror check", exam="Integration test",
                   started_at=start, session_duration_s=4, calibration_status="success", observations=[
                       dict(event_id="phone-1", event="Phone Detected", started_at=start, duration=2, confidence=.75),
                       dict(event_id="context-1", event="Finger movement", started_at=start, duration=1, confidence=None),
                   ])

    class LostReceipt(Database):
        @contextmanager
        def transaction(self, *, commit=True):
            with super().transaction(commit=commit):
                yield
            raise pymysql.OperationalError(2013, "Synthetic disconnect following commit")

    with TemporaryDirectory() as folder:
        root = Path(folder)
        with connection(root) as local:
            enqueue(local, summary, summary["candidate"], 0, 1)
        with patch("pymysql.connect", side_effect=pymysql.OperationalError(2003, "Synthetic unavailable")):
            if retry(root) != {session: "pending"}:
                raise RuntimeError("Unavailable MySQL did not leave the report pending.")
        with patch("database.Database", LostReceipt):
            if retry(root) != {session: "pending"}:
                raise RuntimeError("The ambiguous commit did not leave the report pending.")
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: retry(root), range(2)))
        receipt = queued_status(root)[session]
        if receipt["mysql_status"] != "saved":
            raise RuntimeError("The persisted queue did not recover the original receipt.")
        with Database() as db:
            db.cursor.execute("""SELECT m.legacy_session_id, m.report,
                (SELECT COUNT(*) FROM exam_events e WHERE e.session_id=s.session_id)
                FROM proctorlens_mirror_sessions m JOIN exam_sessions s ON s.session_id=m.legacy_session_id
                WHERE m.session_uuid=%s""", (session,))
            rows = db.cursor.fetchall()
            if (len(rows) != 1 or rows[0][0] != receipt["mysql_session_id"] or rows[0][2] != 2
                    or json.loads(rows[0][1]) != summary):
                raise RuntimeError("Read-back did not match the synthetic session and its two observations.")
    print("Verified one committed UUID mapping, one session and two observations after a lost receipt and concurrent retries.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback-check", metavar="SCHEMA_TEST",
                        help="Run synthetic writes in the named pre-provisioned test schema and roll them back.")
    parser.add_argument("--audit", action="store_true", help="Read foreign key metadata and aggregate session counts.")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install-mirror-schema", action="store_true", help="Install the additive UUID mapping table.")
    action.add_argument("--retry-pending", action="store_true", help="Retry the durable workstation mirror queue.")
    action.add_argument("--backfill", action="store_true", help="Preview canonical local-only reports eligible for mirroring.")
    action.add_argument("--sync-check", metavar="SCHEMA_TEST", help="Verify synthetic committed writes in a disposable test schema.")
    parser.add_argument("--apply", action="store_true", help="Explicitly queue and synchronize eligible backfill reports.")
    parser.add_argument("--confirm-schema", help="Configured schema name required for an explicit schema change or backfill.")
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    root = args.workspace.resolve()
    if args.apply and not args.backfill:
        parser.error("--apply requires --backfill.")
    if args.backfill and not args.apply:
        print("Dry run. No records were written.", dict(backfill(root)))
        return
    if not configured():
        parser.exit(1, "Set PL_DB_USER and PL_DB_PASSWORD in the process environment.\n")
    try:
        if args.sync_check:
            sync_check(args.sync_check)
            return
        with Database() as db:
            if args.install_mirror_schema or args.apply:
                db.cursor.execute("SELECT DATABASE()")
                if not args.confirm_schema or db.cursor.fetchone()[0] != args.confirm_schema:
                    raise RuntimeError("Use --confirm-schema with the exact configured workstation mirror schema.")
                db.check_schema()
            if args.install_mirror_schema:
                db.cursor.execute(MIRROR_DDL)
                print("Additive workstation mirror table ready.")
                return
            if args.apply or args.retry_pending:
                if not db.has_mirror_table():
                    raise RuntimeError("Install the workstation mirror table before synchronizing.")
            else:
                verify(db, args.rollback_check, args.audit)
        if args.apply:
            print("Backfill queue:", dict(backfill(root, apply=True)))
        if args.apply or args.retry_pending:
            results = Counter(retry(root).values())
            print("Synchronization attempts:", dict(results))
            if results["failed"] or results["pending"]:
                return 1
    except pymysql.MySQLError as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "unknown"
        parser.exit(1, f"MySQL check failed (server/driver error {code}).\n")
    except (ValueError, OSError, sqlite3.Error):
        parser.exit(1, "Check the MySQL environment configuration and connection.\n")
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    print("MySQL connection closed.")


if __name__ == "__main__":
    raise SystemExit(main())
