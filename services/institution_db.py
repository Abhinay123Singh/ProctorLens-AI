"""Transactional MySQL storage for a single institution in a dedicated schema."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import logging
import ssl

import pymysql
from pymysql.cursors import DictCursor

logger = logging.getLogger(__name__)


class StorageUnavailable(RuntimeError):
    """A database failure with a safe message for both logs and browsers."""

    def __init__(self, message, *, transient=False):
        super().__init__(message)
        self.transient = transient


def read_with_retry(operation, *args):
    """Retry one idempotent lookup after a transient connection or lock failure."""
    try:
        return operation(*args)
    except StorageUnavailable as error:
        if not error.transient:
            raise
    return operation(*args)


@dataclass(frozen=True)
class InstitutionStore:
    host: str
    name: str
    user: str = field(repr=False)
    password: str = field(repr=False)
    port: int = 3306
    ca_pem: str | None = field(default=None, repr=False)
    ca_file: str | None = field(default=None, repr=False)

    @classmethod
    def from_settings(cls, setting):
        prefix = "PL_INSTITUTION_DB_"
        host, name, user, password = (setting(prefix + item) for item in ("HOST", "NAME", "USER", "PASSWORD"))
        if not all(isinstance(value, str) and value.strip() for value in (host, name, user, password)):
            raise ValueError("Institutional database host, schema, username and password are required.")
        port = int(setting(prefix + "PORT") or 3306)
        if not 1 <= port <= 65535:
            raise ValueError("Institutional database port is invalid.")
        return cls(host, name, user, password, port, setting(prefix + "CA_PEM"), setting(prefix + "CA_FILE"))

    @contextmanager
    def connection(self):
        connection = None
        if pymysql.VERSION[:3] < (1, 2, 4):
            raise StorageUnavailable("Institutional storage requires PyMySQL 1.2.4 or later.")
        try:
            tls = ssl.create_default_context(cafile=self.ca_file or None, cadata=self.ca_pem or None)
        except (OSError, ValueError):
            raise StorageUnavailable("Institutional database trust settings are invalid.") from None
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        stage = "connecting"
        try:
            connection = pymysql.connect(host=self.host, port=self.port, database=self.name,
                                         user=self.user, password=self.password, ssl=tls,
                                         charset="utf8mb4", cursorclass=DictCursor, autocommit=False,
                                         connect_timeout=4, read_timeout=10, write_timeout=8,
                                         init_command="SET time_zone = '+00:00', innodb_lock_wait_timeout = 4")
            with connection.cursor() as cursor:
                cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
                if not cursor.fetchone()["Value"]:
                    raise StorageUnavailable("Institutional storage requires a verified TLS connection.")
            stage = "performing a transaction"
            yield Transaction(connection)
            connection.commit()
        except pymysql.MySQLError as error:
            if connection is not None:
                _rollback(connection)
            code = error.args[0] if error.args and isinstance(error.args[0], int) else "unavailable"
            logger.warning("Institutional database error while %s (%s)", stage, code)
            raise StorageUnavailable("Institutional storage is unavailable. Please retry or contact your administrator.",
                                     transient=code in (1205, 1213, 2003, 2006, 2013)) from None
        except BaseException:
            if connection is not None:
                _rollback(connection)
            raise
        finally:
            if connection is not None:
                connection.close()


def _rollback(connection):
    try:
        connection.rollback()
    except pymysql.MySQLError:
        pass  # A dropped connection already rolls back any uncommitted changes.


class Transaction:
    """Expose the small query API shared with the existing SQLite portal."""

    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, parameters=()):
        cursor = self.connection.cursor()
        cursor.execute(statement.replace("?", "%s"), parameters)
        return cursor

    def lock(self):
        # Match the single-writer transaction used by the SQLite role workflows.
        row = self.execute("SELECT version FROM pl_schema WHERE id=1 FOR UPDATE").fetchone()
        if row is None or row["version"] != SCHEMA_VERSION:
            raise StorageUnavailable("Institutional storage requires a schema migration.")


SCHEMA_VERSION = 3
RUN_CONTROL_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS run_end_requests (
        session VARCHAR(64) COLLATE utf8mb4_bin PRIMARY KEY,
        FOREIGN KEY (session) REFERENCES runs(session)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
)
ASSIGNMENT_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS assignment_cancellations (
        assignment BIGINT PRIMARY KEY, cancelled_at VARCHAR(40) NOT NULL,
        FOREIGN KEY (assignment) REFERENCES assignments(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS schedule_requests (
        request_id CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
        signature CHAR(64) NOT NULL, exam_id BIGINT NOT NULL,
        FOREIGN KEY (exam_id) REFERENCES schedule(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
)
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS pl_schema (
        id TINYINT PRIMARY KEY CHECK (id=1), version INT NOT NULL
    ) ENGINE=InnoDB""",
    """CREATE TABLE IF NOT EXISTS institution (
        id TINYINT PRIMARY KEY CHECK (id=1), name VARCHAR(160) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS candidates (
        id VARCHAR(48) COLLATE utf8mb4_unicode_ci PRIMARY KEY, profile JSON NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS accounts (
        email VARCHAR(160) COLLATE utf8mb4_bin PRIMARY KEY, digest VARCHAR(255) NOT NULL,
        role VARCHAR(32) NOT NULL CHECK (role IN ('Administrator','Examiner','Candidate')),
        cid VARCHAR(48) COLLATE utf8mb4_unicode_ci UNIQUE,
        org TINYINT NOT NULL DEFAULT 1, enabled TINYINT NOT NULL DEFAULT 1,
        FOREIGN KEY (cid) REFERENCES candidates(id), FOREIGN KEY (org) REFERENCES institution(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS tickets (
        digest CHAR(64) PRIMARY KEY, email VARCHAR(160) COLLATE utf8mb4_bin NOT NULL,
        expires DOUBLE NOT NULL, idle DOUBLE NOT NULL, INDEX (expires), INDEX (idle),
        FOREIGN KEY (email) REFERENCES accounts(email) ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS attempts (
        email VARCHAR(160) COLLATE utf8mb4_bin PRIMARY KEY, since DOUBLE NOT NULL, failures INT NOT NULL,
        INDEX (since)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS roster (
        cid VARCHAR(48) COLLATE utf8mb4_unicode_ci PRIMARY KEY,
        owner VARCHAR(160) COLLATE utf8mb4_bin, archived TINYINT NOT NULL DEFAULT 0,
        org TINYINT NOT NULL DEFAULT 1, FOREIGN KEY (cid) REFERENCES candidates(id),
        FOREIGN KEY (owner) REFERENCES accounts(email), FOREIGN KEY (org) REFERENCES institution(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS schedule (
        id BIGINT PRIMARY KEY AUTO_INCREMENT, exam VARCHAR(160) NOT NULL,
        subject VARCHAR(160) NOT NULL, day CHAR(10) NOT NULL, minutes INT NOT NULL,
        examiner VARCHAR(160) COLLATE utf8mb4_bin NOT NULL, instructions VARCHAR(2000) NOT NULL,
        org TINYINT NOT NULL DEFAULT 1, cancelled TINYINT NOT NULL DEFAULT 0,
        INDEX (day), FOREIGN KEY (examiner) REFERENCES accounts(email),
        FOREIGN KEY (org) REFERENCES institution(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS assignments (
        id BIGINT PRIMARY KEY AUTO_INCREMENT, exam_id BIGINT NOT NULL,
        cid VARCHAR(48) COLLATE utf8mb4_unicode_ci NOT NULL, UNIQUE (exam_id,cid),
        FOREIGN KEY (exam_id) REFERENCES schedule(id), FOREIGN KEY (cid) REFERENCES roster(cid)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS exams (
        session VARCHAR(64) COLLATE utf8mb4_bin PRIMARY KEY, snapshot JSON NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS runs (
        session VARCHAR(64) COLLATE utf8mb4_bin PRIMARY KEY, assignment BIGINT NOT NULL UNIQUE,
        started VARCHAR(40) NOT NULL, completed VARCHAR(40), seconds DOUBLE, observations INT,
        calibration VARCHAR(64), consent TINYINT NOT NULL, finish_key CHAR(64), deadline DOUBLE,
        FOREIGN KEY (session) REFERENCES exams(session), FOREIGN KEY (assignment) REFERENCES assignments(id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS browser_reports (
        session VARCHAR(64) COLLATE utf8mb4_bin PRIMARY KEY, summary JSON NOT NULL,
        FOREIGN KEY (session) REFERENCES runs(session)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS reviews (
        id BIGINT PRIMARY KEY AUTO_INCREMENT, session VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
        episode VARCHAR(160) NOT NULL, state VARCHAR(64) NOT NULL, remarks VARCHAR(2000) NOT NULL,
        reviewer VARCHAR(160) NOT NULL, recorded_at VARCHAR(40) NOT NULL,
        INDEX (session, id), FOREIGN KEY (session) REFERENCES browser_reports(session)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id BIGINT PRIMARY KEY AUTO_INCREMENT, recorded_at VARCHAR(40) NOT NULL,
        actor VARCHAR(160) NOT NULL, action VARCHAR(48) NOT NULL, subject VARCHAR(160) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
) + ASSIGNMENT_SCHEMA + RUN_CONTROL_SCHEMA


def migrate(store):
    """Run from the operator CLI with DDL privileges, never from a web request."""
    with store.connection() as db:
        reserved = db.execute("SELECT GET_LOCK(CONCAT('pl:', SHA2(DATABASE(), 224)), 4) AS acquired").fetchone()
        if reserved["acquired"] != 1:
            raise StorageUnavailable("Another schema migration is in progress.")
        db.execute(SCHEMA[0])
        row = db.execute("SELECT version FROM pl_schema WHERE id=1").fetchone()
        if row and row["version"] == SCHEMA_VERSION:
            return
        if row:
            if row["version"] not in (1, 2):
                raise StorageUnavailable("Institutional storage has an unsupported schema version.")
            changes = ASSIGNMENT_SCHEMA + RUN_CONTROL_SCHEMA if row["version"] == 1 else RUN_CONTROL_SCHEMA
            for statement in changes:
                db.execute(statement)
            db.execute("UPDATE pl_schema SET version=? WHERE id=1", (SCHEMA_VERSION,))
            return
        for statement in SCHEMA[1:]:
            db.execute(statement)
        db.execute("INSERT INTO pl_schema (id,version) VALUES (1,?)", (SCHEMA_VERSION,))


def check(store):
    with store.connection() as db:
        row = db.execute("SELECT version FROM pl_schema WHERE id=1").fetchone()
        institution = db.execute("SELECT 1 FROM institution WHERE id=1").fetchone()
        if not row or row["version"] != SCHEMA_VERSION or not institution:
            raise StorageUnavailable("Institutional storage needs operator setup.")
