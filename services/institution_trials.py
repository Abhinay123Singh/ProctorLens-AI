"""Authorized browser runs and durable reports for the institutional workspace."""

from datetime import datetime, timezone
import json
import secrets
import time

from . import portal
from .data_service import decorate, hide_evidence, normalize
from .evidence_service import safe_id
from .institution_db import StorageUnavailable, read_with_retry


MAX_MINUTES = 120
MAX_REPORT_BYTES = 2_000_000
REPORTS_PER_PAGE = 25


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def eligible(db, user, assignment):
    row = db.execute("""SELECT a.exam_id,a.cid,s.exam,s.subject,s.minutes,s.day,s.instructions,s.examiner,s.cancelled,c.profile,
            r.archived,x.session,e.enabled AS examiner_enabled,e.role AS examiner_role,
            cancel.assignment AS cancelled_assignment
        FROM assignments a JOIN schedule s ON s.id=a.exam_id JOIN roster r ON r.cid=a.cid
        JOIN candidates c ON c.id=a.cid JOIN accounts e ON e.email=s.examiner
        LEFT JOIN assignment_cancellations cancel ON cancel.assignment=a.id
        LEFT JOIN runs x ON x.assignment=a.id WHERE a.id=? AND a.cid=?""",
        (assignment, user["cid"])).fetchone()
    if (not row or row["cancelled"] or row["cancelled_assignment"] is not None or
            row["archived"] or row["session"] or not row["examiner_enabled"] or row["examiner_role"] != portal.STAFF
            or row["day"] != portal.exam_date(db).isoformat() or not 1 <= row["minutes"] <= MAX_MINUTES):
        raise PermissionError("This assignment is unavailable today or already started.")
    if db.execute("""SELECT 1 FROM runs x JOIN assignments a ON a.id=x.assignment
        WHERE a.cid=? AND x.completed IS NULL AND x.deadline>?""", (user["cid"], time.time())).fetchone():
        raise PermissionError("A browser examination is already active for this candidate.")
    return dict(candidate_id=row["cid"], candidate=json.loads(row["profile"])["candidate"],
                institution=user["institution"], exam=row["exam"], subject=row["subject"],
                minutes=row["minutes"], assignment_id=assignment, exam_id=row["exam_id"],
                examiner=row["examiner"], day=row["day"], instructions=row["instructions"])


class BrowserRun:
    """A server-bound grant. A run is claimed only when a valid frame arrives."""

    def __init__(self, store, token, assignment, *, consent):
        if consent is not True:
            raise PermissionError("Camera consent is required.")
        self.store = store
        self.token = token
        self.assignment = assignment
        self.secret = secrets.token_urlsafe(32)
        self.session = None

        self.details = read_with_retry(self._preflight)
        self.minutes = self.details["minutes"]

    def _preflight(self):
        with portal.authorized(self.store, self.token, portal.STUDENT) as (db, user):
            return eligible(db, user, self.assignment)

    def start(self, session, _evidence_consent):
        if self.session is not None or not safe_id(session):
            raise PermissionError("This monitoring run cannot be started.")
        snapshot = read_with_retry(self._claim, session)
        self.session = session
        self.details = snapshot
        return snapshot

    def _claim(self, session):
        finish_key = portal.digest(self.secret)
        with portal.authorized(self.store, self.token, portal.STUDENT) as (db, user):
            # The first COMMIT may succeed even if its receipt is lost. Only the
            # same authenticated assignment and server grant may resume that claim.
            prior = db.execute("""SELECT e.snapshot FROM runs x JOIN exams e USING(session)
                JOIN assignments a ON a.id=x.assignment JOIN roster r ON r.cid=a.cid
                JOIN schedule s ON s.id=a.exam_id JOIN accounts u ON u.email=s.examiner
                WHERE x.session=? AND x.assignment=? AND a.cid=? AND x.finish_key=?
                    AND x.completed IS NULL AND x.deadline>? AND r.archived=0
                    AND s.cancelled=0 AND u.enabled=1 AND u.role=?""",
                (session, self.assignment, user["cid"], finish_key, time.time(), portal.STAFF)).fetchone()
            if prior:
                return json.loads(prior["snapshot"])
            snapshot = eligible(db, user, self.assignment)
            db.execute("INSERT INTO exams(session,snapshot) VALUES(?,?)", (session, json.dumps(snapshot)))
            db.execute("""INSERT INTO runs(session,assignment,started,consent,finish_key,deadline)
                VALUES(?,?,?,1,?,?)""", (session, self.assignment, utc_now(), finish_key,
                                          time.time() + snapshot["minutes"] * 60 + 300))
            portal.audit(db, user["email"], "browser_exam_started", session)
        return snapshot

    def check(self):
        return read_with_retry(self._check)

    def _check(self):
        with portal.authorized(self.store, self.token, portal.STUDENT) as (db, user):
            row = db.execute("""SELECT s.cancelled,r.archived,x.completed,x.deadline,er.session AS end_requested
                FROM runs x JOIN assignments a ON a.id=x.assignment JOIN schedule s ON s.id=a.exam_id
                JOIN roster r ON r.cid=a.cid JOIN accounts e ON e.email=s.examiner
                LEFT JOIN run_end_requests er ON er.session=x.session
                WHERE x.session=? AND a.cid=? AND e.enabled=1 AND e.role=?""",
                (self.session, user["cid"], portal.STAFF)).fetchone()
            if not row or row["cancelled"] or row["archived"] or row["completed"] or row["deadline"] <= time.time():
                raise PermissionError("The examination is no longer available.")
            return row["end_requested"] is not None

    def finish(self, summary):
        if self.session is None or summary.get("session_id") != self.session:
            raise PermissionError("This monitoring result does not belong to the run.")
        with self.store.connection() as db:
            db.lock()
            claim = db.execute("""SELECT x.completed,e.snapshot FROM runs x JOIN exams e USING(session)
                WHERE x.session=? AND x.finish_key=?""", (self.session, portal.digest(self.secret))).fetchone()
            if not claim:
                raise PermissionError("The monitoring result has no active server grant.")
            if claim["completed"]:
                return  # A retry after an ambiguous commit cannot overwrite a report.
            record = dict(summary, **json.loads(claim["snapshot"]))
            record.update(synthetic=False, browser_camera_consent=True, mysql_status="institutional", reviewer_remarks=[])
            hide_evidence(record)
            payload = json.dumps(record, allow_nan=False)
            if len(payload.encode()) > MAX_REPORT_BYTES:
                raise ValueError("The examination report exceeded its supported size.")
            db.execute("INSERT INTO browser_reports(session,summary) VALUES(?,?)", (self.session, payload))
            db.execute("""UPDATE runs SET completed=?,seconds=?,observations=?,calibration=? WHERE session=?""",
                       (utc_now(), record["session_duration_s"], record["raw_event_count"],
                        record["calibration_status"], self.session))
            portal.audit(db, "monitor", "browser_exam_completed", self.session)

    def persist(self, summary):
        for delay in (0, 1, 2):
            if delay:
                time.sleep(delay)
            try:
                self.finish(summary)
                return
            except StorageUnavailable:
                if delay == 2:
                    raise


def request_end(store, token, session):
    with portal.authorized(store, token, portal.ADMIN, portal.STAFF) as (db, user):
        row = db.execute("""SELECT x.completed,x.deadline,er.session AS end_requested
            FROM runs x JOIN assignments a ON a.id=x.assignment JOIN schedule s ON s.id=a.exam_id
            LEFT JOIN run_end_requests er ON er.session=x.session WHERE x.session=? AND (? OR s.examiner=?)""",
            (session, user["role"] == portal.ADMIN, user["email"])).fetchone()
        if row is None or row["completed"] or (row["deadline"] or 0) <= time.time():
            raise PermissionError("Choose an active examination assigned to you.")
        if row["end_requested"] is None:
            db.execute("INSERT INTO run_end_requests(session) VALUES(?)", (session,))
            portal.audit(db, user["email"], "browser_exam_end_requested", session)


def assign_roster(store, token, cid, examiner):
    with portal.authorized(store, token, portal.ADMIN) as (db, user):
        if not db.execute("SELECT 1 FROM accounts WHERE email=? AND role=? AND enabled=1",
                          (examiner, portal.STAFF)).fetchone():
            raise ValueError("Select an active examiner.")
        if not db.execute("SELECT 1 FROM roster WHERE cid=? AND archived=0", (cid,)).fetchone():
            raise PermissionError("This candidate is unavailable.")
        db.execute("UPDATE roster SET owner=? WHERE cid=?", (examiner, cid))
        portal.audit(db, user["email"], "roster_examiner_assigned", cid)


REPORT_SCOPE = """FROM browser_reports b JOIN runs x USING(session)
    JOIN assignments a ON a.id=x.assignment JOIN schedule s ON s.id=a.exam_id
    WHERE (? OR s.examiner=?)"""


def report_count(store, token):
    with portal.authorized(store, token, portal.ADMIN, portal.STAFF) as (db, user):
        return db.execute("SELECT COUNT(*) AS total " + REPORT_SCOPE,
                          (user["role"] == portal.ADMIN, user["email"])).fetchone()["total"]


def _query(db, user, sid=None, offset=0):
    scope = REPORT_SCOPE
    params = (user["role"] == portal.ADMIN, user["email"])
    if sid is not None:
        scope += " AND b.session=?"
        params += (sid,)
    records = db.execute("SELECT b.session,b.summary " + scope + " ORDER BY x.started DESC,b.session LIMIT ? OFFSET ?",
                         params + (REPORTS_PER_PAGE, offset)).fetchall()
    if not records:
        return [], []
    ids = tuple(row["session"] for row in records)
    placeholders = ",".join("?" for _ in ids)
    reviews = db.execute(f"SELECT * FROM reviews WHERE session IN ({placeholders}) ORDER BY id", ids).fetchall()
    return [json.loads(row["summary"]) for row in records], reviews


def reports(store, token, *, offset=0):
    with portal.authorized(store, token, portal.ADMIN, portal.STAFF) as (db, user):
        rows, reviews = _query(db, user, offset=offset)
    for row in rows:
        row["timeline"] = [normalize(event, index) for index, event in enumerate(row.get("timeline", ()), 1)]
        row["reviewer_remarks"] = [item["remarks"] for item in reviews if item["session"] == row["session_id"]]
    return decorate(rows, reviews)


def review(store, token, sid, episode, state, remarks):
    with portal.authorized(store, token, portal.ADMIN, portal.STAFF) as (db, user):
        rows, reviews = _query(db, user, sid)
        if not rows:
            raise PermissionError("This session is unavailable.")
        if not any(normalize(event, index)["id"] == episode
                   for index, event in enumerate(rows[0].get("timeline", ()), 1)):
            raise ValueError("This observation is unavailable.")
        last = next((item for item in reversed(reviews) if item["episode"] == episode), None)
        if last and (last["state"], last["remarks"], last["reviewer"]) == (state, remarks, user["email"]):
            return
        db.execute("""INSERT INTO reviews(session,episode,state,remarks,reviewer,recorded_at)
            VALUES(?,?,?,?,?,?)""", (sid, episode, state, remarks, user["email"], utc_now()))
        portal.audit(db, user["email"], "review_recorded", sid)


def audit_history(store, token):
    with portal.authorized(store, token, portal.ADMIN) as (db, _):
        return db.execute("""SELECT recorded_at,actor,action,subject FROM audit_log
                             ORDER BY id DESC LIMIT 100""").fetchall()
