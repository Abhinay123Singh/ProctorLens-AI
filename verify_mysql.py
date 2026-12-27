"""Check the configured MySQL schema, with an optional rollback-only write check."""
import argparse
from uuid import uuid4

import pymysql

from database import Database, configured


def verify(db, test_schema):
    db.check_schema()
    db.cursor.execute("""SELECT session_id,candidate_name,start_time,end_time,total_warnings,
                         phone_observations,review_required FROM exam_sessions LIMIT 0""")
    db.cursor.execute("""SELECT session_id,event_time,event_name,category,duration,confidence,source
                         FROM exam_events LIMIT 0""")
    print("MySQL connection, required columns, InnoDB engines and session key verified.")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback-check", metavar="SCHEMA_TEST",
                        help="Run synthetic writes in the named pre-provisioned test schema and roll them back.")
    args = parser.parse_args()
    if not configured():
        parser.exit(1, "Set PL_DB_USER and PL_DB_PASSWORD in the process environment.\n")
    try:
        with Database() as db:
            verify(db, args.rollback_check)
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
