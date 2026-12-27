"""Check the configured MySQL schema, with an optional rollback-only write check."""
import argparse
from uuid import uuid4

import pymysql

from database import Database, configured


def verify(db, test_schema, audit=False):
    db.check_schema()
    db.cursor.execute("""SELECT session_id,candidate_name,start_time,end_time,total_warnings,
                         phone_observations,review_required FROM exam_sessions LIMIT 0""")
    db.cursor.execute("""SELECT session_id,event_time,event_name,category,duration,confidence,source
                         FROM exam_events LIMIT 0""")
    print("MySQL connection, required columns, InnoDB engines and session key verified.")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback-check", metavar="SCHEMA_TEST",
                        help="Run synthetic writes in the named pre-provisioned test schema and roll them back.")
    parser.add_argument("--audit", action="store_true", help="Read foreign key metadata and aggregate session counts.")
    args = parser.parse_args()
    if not configured():
        parser.exit(1, "Set PL_DB_USER and PL_DB_PASSWORD in the process environment.\n")
    try:
        with Database() as db:
            verify(db, args.rollback_check, args.audit)
    except pymysql.MySQLError as exc:
        code = exc.args[0] if exc.args and isinstance(exc.args[0], int) else "unknown"
        parser.exit(1, f"MySQL check failed (server/driver error {code}).\n")
    except (ValueError, OSError):
        parser.exit(1, "Check the MySQL environment configuration and connection.\n")
    except RuntimeError as exc:
        parser.exit(1, f"{exc}\n")
    print("MySQL connection closed.")


if __name__ == "__main__":
    main()
