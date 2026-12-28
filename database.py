"""Optional MySQL mirror. The local workspace owns application session IDs."""
import os
import json
import logging
import sqlite3
import ssl
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pymysql


logger = logging.getLogger(__name__)
TRANSIENT = {1040, 1205, 1213, 2002, 2003, 2006, 2013, 2055}
MIRROR_DDL = """CREATE TABLE IF NOT EXISTS proctorlens_mirror_sessions(
    session_uuid VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    legacy_session_id BIGINT UNSIGNED UNIQUE, report JSON NOT NULL,
    synced_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB"""


def configured():
    return bool(os.getenv("PL_DB_USER") and os.getenv("PL_DB_PASSWORD"))


def requested():
    return bool(os.getenv("PL_DB_USER") or os.getenv("PL_DB_PASSWORD"))


def target():
    return json.dumps([os.getenv("PL_DB_HOST", "127.0.0.1").casefold(),
                       os.getenv("PL_DB_PORT", "3306"), os.getenv("PL_DB_NAME", "examguard_db")])


class Database:
    def __init__(self):
        host = os.getenv("PL_DB_HOST", "127.0.0.1")
        tls = {}
        if ca_file := os.getenv("PL_DB_SSL_CA"):
            if pymysql.VERSION[:3] < (1, 2, 4):
                raise RuntimeError("Verified MySQL TLS requires PyMySQL 1.2.4 or newer.")
            tls["ssl"] = ssl.create_default_context(cafile=ca_file)
        elif host.casefold() not in ("localhost", "127.0.0.1", "::1"):
            raise RuntimeError("A remote workstation mirror requires verified TLS.")
        self.connection = pymysql.connect(
            host=host,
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

    def has_mirror_table(self):
        self.cursor.execute("""SELECT ENGINE FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s""", ("proctorlens_mirror_sessions",))
        row = self.cursor.fetchone()
        return bool(row and row[0].lower() == "innodb")

    @contextmanager
    def transaction(self, *, commit=True):
        try:
            yield
            if commit:
                self.connection.commit()
            else:
                self.connection.rollback()
        except BaseException:
            try:
                self.connection.rollback()
            except pymysql.MySQLError:
                logger.warning("MySQL rollback unavailable after transaction error")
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
            if self.connection.open:
                self.connection.close()


def utc(value):
    stamp = datetime.fromisoformat(value)
    return stamp.astimezone(timezone.utc).replace(tzinfo=None) if stamp.utcoffset() is not None else stamp


def mirror(summary, candidate, warnings, phone_count):
    """Commit the UUID mapping, legacy projections and full report together."""
    from services.evidence_service import safe_id

    if not configured() or os.getenv("PL_DB_USER", "").casefold() == "root":
        return dict(mysql_status="failed" if requested() else "local")
    status = "failed"
    try:
        session = summary["session_id"]
        if not safe_id(session):
            raise ValueError("Invalid session ID")
        started = utc(summary["started_at"])
        ended = started + timedelta(seconds=summary["session_duration_s"])
        report = {k: v for k, v in summary.items() if not k.startswith("mysql_")}
        payload = json.dumps(report, allow_nan=False)
        with Database() as db:
            db.check_schema()
            if not db.has_mirror_table():
                raise RuntimeError("The mirror schema migration is required.")
            server = db.identity()
            with db.transaction():
                db.cursor.execute("""INSERT INTO proctorlens_mirror_sessions(session_uuid,report)
                    VALUES(%s,%s) ON DUPLICATE KEY UPDATE session_uuid=proctorlens_mirror_sessions.session_uuid""",
                                  (session, payload))
                db.cursor.execute("""SELECT legacy_session_id,report FROM proctorlens_mirror_sessions
                    WHERE session_uuid=%s FOR UPDATE""", (session,))
                sid, stored_report = db.cursor.fetchone()
                if sid is not None and json.loads(stored_report) != json.loads(payload):
                    raise ValueError("Session UUID already belongs to a different report.")
                if sid is None:
                    sid = db.create_session(candidate, started)
                    for event in summary["observations"]:
                        kind = event["event_id"].split("-", 1)[0]
                        category, source = {
                            "exam": ("Face/Gaze", "Exam Monitor"),
                            "phone": ("Object Detection", "YOLO"),
                        }.get(kind, ("Context", "Monitoring"))
                        stamp = event.get("started_at")
                        clock = utc(stamp).strftime("%H:%M:%S") if stamp else event.get("time")
                        confidence = event.get("confidence")
                        db.insert_event(sid, clock, event["event"], category, event["duration"],
                                        confidence * 100 if confidence is not None else None, source)
                    db.finish_session(sid, warnings, phone_count, bool(summary["observations"]), ended)
                    db.cursor.execute("""UPDATE proctorlens_mirror_sessions SET legacy_session_id=%s
                        WHERE session_uuid=%s""", (sid, session))
        return dict(mysql_status="saved", mysql_session_id=sid, mysql_server=server)
    except pymysql.MySQLError as error:
        code = error.args[0] if error.args and isinstance(error.args[0], int) else None
        status = "pending" if code in TRANSIENT else "failed"
        logger.warning("MySQL mirror %s (driver code %s)", status, code)
    except (OSError, TypeError, ValueError, KeyError, OverflowError, RuntimeError) as error:
        logger.warning("MySQL mirror failed (%s)", type(error).__name__)
    return dict(mysql_status=status)


OUTBOX = """CREATE TABLE IF NOT EXISTS mysql_outbox(
    session TEXT PRIMARY KEY, target TEXT NOT NULL, payload TEXT, candidate TEXT NOT NULL,
    warnings INTEGER NOT NULL, phone_count INTEGER NOT NULL, status TEXT NOT NULL,
    remote_id INTEGER, server TEXT)"""


def has_table(local, name):
    return bool(local.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def enqueue(local, summary, candidate, warnings, phone_count):
    if has_table(local, "mysql_attempts") and local.execute(
            "SELECT 1 FROM mysql_attempts WHERE session=?", (summary["session_id"],)).fetchone():
        return  # The old writer may have committed without recording a receipt.
    local.execute(OUTBOX)
    local.execute("""INSERT INTO mysql_outbox(session,target,payload,candidate,warnings,phone_count,status)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(session) DO NOTHING""",
        (summary["session_id"], target(), json.dumps(summary, allow_nan=False), candidate, warnings,
         phone_count, "pending" if configured() else "failed"))


def queued_status(root):
    from services.registry import connection

    with connection(root) as local:
        result = {}
        if has_table(local, "mysql_attempts"):
            for session, receipt in local.execute("SELECT session,result FROM mysql_attempts"):
                try:
                    result[session] = json.loads(receipt) if receipt else {"mysql_status": "failed"}
                except ValueError:
                    result[session] = {"mysql_status": "failed"}
        if has_table(local, "mysql_outbox"):
            for session, status, remote_id, server in local.execute(
                    "SELECT session,status,remote_id,server FROM mysql_outbox"):
                result[session] = dict(mysql_status=status, mysql_session_id=remote_id, mysql_server=server)
        return result


def retry(root, session=None):
    """Resume persisted work for this target, including after an ambiguous commit."""
    from services.registry import connection

    if not configured():
        return {}
    with connection(root) as local:
        if not has_table(local, "mysql_outbox"):
            return {}
        rows = local.execute("""SELECT * FROM mysql_outbox WHERE target=? AND status<>'saved'
            AND (? IS NULL OR session=?) ORDER BY rowid""", (target(), session, session)).fetchall()
    results = {}
    for row in rows:
        sid = row["session"]
        try:
            summary = json.loads(row["payload"])
            if not isinstance(summary, dict) or summary.get("session_id") != sid:
                raise ValueError("Queued report session ID mismatch")
            result = mirror(summary, row["candidate"], row["warnings"], row["phone_count"])
        except (TypeError, ValueError):
            logger.warning("Invalid MySQL outbox payload; synchronization failed")
            result = {"mysql_status": "failed"}
        status = result["mysql_status"]
        if status == "local":
            status = "failed"  # A queued report still requires its original destination.
        with connection(root) as local:
            local.execute("""UPDATE mysql_outbox SET status=?, remote_id=?, server=?,
                payload=CASE WHEN ?='saved' THEN NULL ELSE payload END
                WHERE session=? AND status<>'saved'""",
                (status, result.get("mysql_session_id"), result.get("mysql_server"), status, sid))
            status = local.execute("SELECT status FROM mysql_outbox WHERE session=?", (sid,)).fetchone()[0]
        results[sid] = status
        if status == "pending":
            break
    return results
