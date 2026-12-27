"""Optional MySQL mirror. The local workspace owns application session IDs."""
import os
import json
import sqlite3
import ssl
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pymysql


def configured():
    return bool(os.getenv("PL_DB_USER") and os.getenv("PL_DB_PASSWORD"))


class Database:
    def __init__(self):
        tls = {}
        if ca_file := os.getenv("PL_DB_SSL_CA"):
            if pymysql.VERSION[:3] < (1, 2, 4):
                raise RuntimeError("Verified MySQL TLS requires PyMySQL 1.2.4 or newer.")
            tls["ssl"] = ssl.create_default_context(cafile=ca_file)
        self.connection = pymysql.connect(
            host=os.getenv("PL_DB_HOST", "127.0.0.1"),
            user=os.environ["PL_DB_USER"],
            password=os.environ["PL_DB_PASSWORD"],
            port=int(os.getenv("PL_DB_PORT", "3306")),
            database=os.getenv("PL_DB_NAME", "examguard_db"),
            connect_timeout=4, read_timeout=8, write_timeout=8,
            autocommit=False, init_command="SET time_zone = '+00:00'", **tls,
        )
        try:
            self.cursor = self.connection.cursor()
        except Exception:
            self.connection.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def identity(self):
        self.cursor.execute("SELECT @@server_uuid, DATABASE()")
        server, schema = self.cursor.fetchone()
        return f"{server}/{schema}"

    def check_schema(self):
        self.cursor.execute(
            """SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (%s, %s)""",
            ("exam_sessions", "exam_events"),
        )
        engines = dict(self.cursor.fetchall())
        if any((engines.get(name) or "").lower() != "innodb"
               for name in ("exam_sessions", "exam_events")):
            raise RuntimeError("MySQL requires InnoDB exam_sessions and exam_events tables.")
        self.cursor.execute(
            """SELECT COLUMN_KEY, EXTRA FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s""",
            ("exam_sessions", "session_id"),
        )
        column = self.cursor.fetchone()
        if not column or column[0] != "PRI" or "auto_increment" not in column[1]:
            raise RuntimeError("MySQL exam_sessions.session_id must be an auto-increment primary key.")

    @contextmanager
    def transaction(self, *, commit=True):
        try:
            yield
            if commit:
                self.connection.commit()
            else:
                self.connection.rollback()
        except BaseException:
            self.connection.rollback()
            raise

    def create_session(self, candidate_name, started=None):
        self.cursor.execute(
            """INSERT INTO exam_sessions (candidate_name, start_time)
               VALUES (%s, COALESCE(%s, UTC_TIMESTAMP()))""",
            (candidate_name, started),
        )
        return self.cursor.lastrowid

    def insert_event(self, session_id, event_time, event_name, category, duration, confidence, source):
        self.cursor.execute(
            """INSERT INTO exam_events
               (session_id, event_time, event_name, category, duration, confidence, source)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (session_id, event_time, event_name, category, duration, confidence, source),
        )

    def finish_session(self, session_id, total_warnings, phone_observations, review_required, ended=None):
        changed = self.cursor.execute(
            """UPDATE exam_sessions
               SET end_time = COALESCE(%s, UTC_TIMESTAMP()), total_warnings = %s,
                   phone_observations = %s, review_required = %s WHERE session_id = %s""",
            (ended, total_warnings, phone_observations, review_required, session_id),
        )
        if changed != 1:
            raise RuntimeError("MySQL session completion did not update one row.")

    def close(self):
        try:
            self.cursor.close()
        finally:
            self.connection.close()


def mirror(summary, candidate, warnings, phone_count):
    if not configured():
        return dict(mysql_status="local")
    try:
        with Database() as db:
            db.check_schema()
            server = db.identity()
            started = datetime.fromisoformat(summary["started_at"])
            if started.utcoffset() is not None:
                started = started.astimezone(timezone.utc).replace(tzinfo=None)
            ended = started + timedelta(seconds=summary["session_duration_s"])
            with db.transaction():
                sid = db.create_session(candidate, started)
                for event in summary["observations"]:
                    kind = event["event_id"].split("-", 1)[0]
                    category, source = {
                        "exam": ("Face/Gaze", "Exam Monitor"),
                        "phone": ("Object Detection", "YOLO"),
                    }.get(kind, ("Context", "Monitoring"))
                    stamp = event.get("started_at")
                    clock = datetime.fromisoformat(stamp).strftime("%H:%M:%S") if stamp else event.get("time")
                    confidence = event.get("confidence")
                    db.insert_event(sid, clock, event["event"], category, event["duration"],
                                    confidence * 100 if confidence is not None else None, source)
                db.finish_session(sid, warnings, phone_count, bool(summary["observations"]), ended)
        return dict(mysql_status="saved", mysql_session_id=sid, mysql_server=server)
    except (pymysql.MySQLError, OSError, ValueError, RuntimeError):
        return dict(mysql_status="failed")


def mirror_once(root, summary, candidate, warnings, phone_count):
    """Persist a claim before sending a session to MySQL, including across restarts."""
    from services.registry import connection

    if not configured():
        return dict(mysql_status="local")
    sid = summary["session_id"]
    try:
        with connection(root) as local:
            local.execute("""CREATE TABLE IF NOT EXISTS mysql_attempts (
                             session TEXT PRIMARY KEY, result TEXT)""")
            claim = local.execute(
                "INSERT INTO mysql_attempts(session) VALUES(?) ON CONFLICT(session) DO NOTHING", (sid,)
            )
            if claim.rowcount == 0:
                receipt = local.execute("SELECT result FROM mysql_attempts WHERE session=?", (sid,)).fetchone()
                return json.loads(receipt["result"]) if receipt["result"] else dict(mysql_status="failed")
    except (sqlite3.Error, OSError, ValueError):
        return dict(mysql_status="failed")

    # An interrupted or ambiguous attempt keeps its claim. Never retry it automatically.
    result = mirror(summary,candidate,warnings,phone_count)
    try:
        with connection(root) as local:
            local.execute("UPDATE mysql_attempts SET result=? WHERE session=?", (json.dumps(result),sid))
    except (sqlite3.Error, OSError):
        pass
    return result
