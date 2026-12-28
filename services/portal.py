"""One institution per local installation. Only verified runs grant report access."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
from hashlib import sha256
import json
import re
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from . import registry
from .institution_db import InstitutionStore, Transaction, migrate as migrate_institution

ADMIN, STAFF, STUDENT = "Administrator", "Examiner", "Candidate"
HASH = PasswordHasher()
DUMMY = HASH.hash(secrets.token_hex())
SCHEMA = """
CREATE TABLE IF NOT EXISTS institution(id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts(
 email TEXT PRIMARY KEY, digest TEXT NOT NULL, role TEXT NOT NULL,
 cid TEXT UNIQUE REFERENCES candidates(id), org INTEGER DEFAULT 1 REFERENCES institution(id),
 enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS tickets(
 digest TEXT PRIMARY KEY, email TEXT REFERENCES accounts(email), expires REAL, idle REAL);
CREATE TABLE IF NOT EXISTS attempts(email TEXT PRIMARY KEY, since REAL, failures INTEGER);
CREATE TABLE IF NOT EXISTS roster(
 cid TEXT PRIMARY KEY REFERENCES candidates(id), owner TEXT REFERENCES accounts(email),
 archived INTEGER DEFAULT 0, org INTEGER DEFAULT 1 REFERENCES institution(id));
CREATE TABLE IF NOT EXISTS schedule(
 id INTEGER PRIMARY KEY, exam TEXT, subject TEXT, day TEXT, minutes INTEGER,
 examiner TEXT REFERENCES accounts(email), instructions TEXT, org INTEGER DEFAULT 1 REFERENCES institution(id));
CREATE TABLE IF NOT EXISTS assignments(
 id INTEGER PRIMARY KEY, exam_id INTEGER REFERENCES schedule(id), cid TEXT REFERENCES roster(cid),
 UNIQUE(exam_id,cid));
CREATE TABLE IF NOT EXISTS runs(
 session TEXT PRIMARY KEY REFERENCES exams(session), assignment INTEGER UNIQUE REFERENCES assignments(id),
 started TEXT, completed TEXT, seconds REAL, observations INTEGER, calibration TEXT, consent INTEGER);
CREATE TABLE IF NOT EXISTS captures(
 session TEXT REFERENCES runs(session), reference TEXT, PRIMARY KEY(session,reference));
CREATE TABLE IF NOT EXISTS assignment_cancellations(
 assignment INTEGER PRIMARY KEY REFERENCES assignments(id), cancelled_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS schedule_requests(
 request_id TEXT PRIMARY KEY, signature TEXT NOT NULL, exam_id INTEGER NOT NULL REFERENCES schedule(id));
"""

def connection(root):
    return root.connection() if isinstance(root, InstitutionStore) else registry.connection(root)


def begin(db):
    if isinstance(db, Transaction):
        db.lock()
    else:
        db.execute("BEGIN IMMEDIATE")


def audit(db, actor, action, subject):
    if isinstance(db, Transaction):
        db.execute("INSERT INTO audit_log(recorded_at,actor,action,subject) VALUES(?,?,?,?)",
                   (datetime.now(timezone.utc).isoformat(), actor, action, str(subject)))


def exam_date(db):
    return datetime.now(timezone.utc).date() if isinstance(db, Transaction) else date.today()


def ensure_roster(db, cid, archived=False):
    statement = "INSERT INTO roster(cid,archived) VALUES(?,?)"
    if isinstance(db, Transaction):
        statement += " ON DUPLICATE KEY UPDATE archived=IF(?,1,archived)"
        db.execute(statement, (cid, int(archived), archived))
    else:
        update = "DO UPDATE SET archived=1" if archived else "DO NOTHING"
        db.execute(statement + " ON CONFLICT(cid) " + update, (cid, int(archived)))


def migrate(root):
    if isinstance(root, InstitutionStore):
        return migrate_institution(root)
    with registry.connection(root) as db:
        db.executescript(SCHEMA)

def clean(field, value, limit=160):
    value = value.strip()
    if not value or not value.isprintable() or len(value)>limit:
        raise ValueError(f"{field} requires 1–{limit} printable characters.")
    return value

def address(value):
    email = clean("Email", value).casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email):
        raise ValueError("Email address is invalid.")
    return email

def account(db,email,password,role,cid=None):
    email = address(email)
    if not 12 <= len(password) <= 256 or not password.strip():
        raise ValueError("Password must contain 12–256 characters.")
    if db.execute("SELECT 1 FROM accounts WHERE email=?", (email,)).fetchone():
        raise ValueError("Email already registered.")
    db.execute("INSERT INTO accounts(email,digest,role,cid) VALUES(?,?,?,?)",
               (email,HASH.hash(password),role,cid))

def setup(root,org,email,password):
    migrate(root)
    with connection(root) as db:
        begin(db)
        if db.execute("SELECT 1 FROM accounts").fetchone():
            raise ValueError("Setup already completed.")
        db.execute("INSERT INTO institution VALUES(1,?)",(clean("Institution",org),))
        account(db,email,password,ADMIN)
        audit(db, address(email), "administrator_bootstrapped", "institution")

def digest(token):
    return sha256(token.encode()).hexdigest()

def login(root,email,password):
    email = email.strip().casefold()[:320]
    with connection(root) as db:
        begin(db)
        now = time.time()
        user = db.execute("SELECT * FROM accounts WHERE email=? AND enabled=1",(email,)).fetchone()
        # Invalid identities share one bucket to bound Argon2 work and attempts storage.
        rate_key = email if user else ""
        rate = db.execute("SELECT * FROM attempts WHERE email=?", (rate_key,)).fetchone()
        if rate and now-rate["since"]<900 and rate["failures"]>=5:
            if isinstance(db, Transaction):
                raise ValueError("Sign-in failed. Check your credentials or retry in 15 minutes.")
            raise ValueError("Too many attempts. Try again after 15 minutes.")
        try:
            valid = HASH.verify(user["digest"] if user else DUMMY,password[:257])
        except VerificationError:
            valid = False
        if valid and user:
            if HASH.check_needs_rehash(user["digest"]):
                db.execute("UPDATE accounts SET digest=? WHERE email=?", (HASH.hash(password), email))
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM tickets WHERE expires<=? OR idle<=?", (now, now))
            db.execute("INSERT INTO tickets VALUES(?,?,?,?)",(digest(token),email,now+28800,now+1800))
            db.execute("DELETE FROM attempts WHERE email=? OR since<=?", (email, now-900))
            audit(db, email, "sign_in", "account")
            return token
        fresh = not rate or now-rate["since"]>=900
        since, failures = (now, 1) if fresh else (rate["since"], rate["failures"]+1)
        if rate:
            db.execute("UPDATE attempts SET since=?,failures=? WHERE email=?", (since, failures, rate_key))
        else:
            db.execute("INSERT INTO attempts VALUES(?,?,?)", (rate_key, since, failures))
    if isinstance(root, InstitutionStore):
        raise ValueError("Sign-in failed. Check your credentials or retry in 15 minutes.")
    raise ValueError("Sign-in failed. Check your email and password.")

def logout(root,token):
    with connection(root) as db:
        db.execute("UPDATE tickets SET expires=0 WHERE digest=?",(digest(token),))


def change_password(root, token, current, new):
    if not 12 <= len(new) <= 256 or not new.strip() or secrets.compare_digest(new.encode(), current.encode()):
        raise ValueError("Choose a different password with 12–256 characters.")
    with authorized(root, token, ADMIN, STAFF, STUDENT) as (db, user):
        email = user["email"]
        row = db.execute("SELECT digest FROM accounts WHERE email=?", (email,)).fetchone()
        try:
            HASH.verify(row["digest"], current[:257])
        except VerificationError:
            raise ValueError("Current password is incorrect.") from None
        db.execute("UPDATE accounts SET digest=? WHERE email=?", (HASH.hash(new), email))
        db.execute("UPDATE tickets SET expires=0 WHERE email=?", (email,))
        audit(db, email, "password_changed", "account")

@contextmanager
def authorized(root,token,*roles):
    with connection(root) as db:
        begin(db)
        now = time.time()
        u = db.execute("""SELECT a.email,a.role,a.cid,i.name institution FROM tickets t
            JOIN accounts a USING(email) JOIN institution i ON i.id=a.org
            WHERE t.digest=? AND t.expires>? AND t.idle>? AND a.enabled=1""",
            (digest(token),now,now)).fetchone()
        if not u or (roles and u["role"] not in roles):
            raise PermissionError("Please sign in with an authorized account.")
        db.execute("UPDATE tickets SET idle=? WHERE digest=?",(now+1800,digest(token)))
        yield db,dict(u)

def register(root,name,email,password,cid="",token=None):
    if token is None:
        if isinstance(root, InstitutionStore):
            raise PermissionError("Institutional accounts require an administrator or examiner invitation.")
        with registry.connection(root) as db:
            db.execute("BEGIN IMMEDIATE")
            return create(db,name,email,password,"",None)
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        cid = create(db,name,email,password,cid,u["email"])
        audit(db, u["email"], "candidate_created", cid)
        return cid

def create(db,name,email,password,cid,owner):
    org = db.execute("SELECT name FROM institution").fetchone()
    if not org:
        raise ValueError("Administrator setup required.")
    cid = cid.strip() or "PL-"+secrets.token_hex(6).upper()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}",cid):
        raise ValueError("Candidate ID must use 1–48 letters, digits, underscores or hyphens.")
    collation = "" if isinstance(db, Transaction) else " COLLATE NOCASE"
    if db.execute("SELECT 1 FROM candidates WHERE id=?" + collation,(cid,)).fetchone():
        raise ValueError("Candidate ID already exists.")
    profile = dict(candidate_id=cid,candidate=clean("Name",name),email=address(email),institution=org["name"])
    db.execute("INSERT INTO candidates VALUES(?,?)",(cid,json.dumps(profile)))
    db.execute("INSERT INTO roster(cid,owner) VALUES(?,?)",(cid,owner))
    account(db,email,password,STUDENT,cid)
    return cid

def people(db,u):
    return [dict(json.loads(r["profile"]),archived=bool(r["archived"])) for r in db.execute("""
        SELECT c.profile,r.archived FROM candidates c LEFT JOIN roster r ON c.id=r.cid
        WHERE ? OR c.id=? OR (? AND (r.owner=? OR EXISTS(
        SELECT 1 FROM assignments a JOIN schedule s ON s.id=a.exam_id
        WHERE a.cid=c.id AND s.examiner=?))) ORDER BY c.id""",
        (u["role"]==ADMIN,u["cid"] if u["role"]==STUDENT else None,
         u["role"]==STAFF,u["email"],u["email"]))]

def activate(root,token,cid,password):
    """An administrator verifies identity in person before enabling a legacy profile."""
    with authorized(root,token,ADMIN) as (db,u):
        row = db.execute("""SELECT profile FROM candidates c LEFT JOIN roster r ON r.cid=c.id
            WHERE c.id=? AND coalesce(r.archived,0)=0 AND NOT EXISTS
            (SELECT 1 FROM accounts WHERE cid=c.id)""",(cid,)).fetchone()
        if not row:
            raise ValueError("Select an active candidate without a login.")
        ensure_roster(db, cid)
        account(db,json.loads(row["profile"])["email"],password,STUDENT,cid)
        audit(db, u["email"], "candidate_activated", cid)

def update_candidate_email(db,cid,email):
    """Update the login and revoke its tickets in the caller's transaction."""
    email = address(email)
    duplicate_account = any(
        row["email"].strip().casefold() == email
        for row in db.execute("SELECT email FROM accounts WHERE cid IS NULL OR cid<>?", (cid,))
    )
    duplicate_profile = any(
        json.loads(row["profile"]).get("email", "").strip().casefold() == email
        for row in db.execute("SELECT profile FROM candidates WHERE id<>?", (cid,))
    )
    if duplicate_account or duplicate_profile:
        raise ValueError("That email address is already in use.")

    account = db.execute("SELECT email FROM accounts WHERE cid=?", (cid,)).fetchone()
    if account and account["email"] != email:
        old_email = account["email"]
        # Keep ticket rows while moving their account reference and revoking access.
        if not isinstance(db, Transaction):
            db.execute("PRAGMA defer_foreign_keys=ON")
        db.execute("UPDATE accounts SET email=? WHERE cid=?", (email,cid))
        if isinstance(db, Transaction):
            db.execute("UPDATE tickets SET expires=0 WHERE email=?", (email,))
        else:
            db.execute("UPDATE tickets SET email=?,expires=0 WHERE email=?", (email,old_email))
    return email


def edit(root,token,cid,name,archive=False,*,email=None):
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        profile = next((p for p in people(db,u) if p["candidate_id"]==cid),None)
        if not profile or (u["role"]!=ADMIN and not db.execute(
                "SELECT 1 FROM roster WHERE cid=? AND owner=?",(cid,u["email"])).fetchone()):
            raise PermissionError("Only the registering examiner or administrator can edit this profile.")
        profile.pop("archived")
        profile["candidate"] = clean("Name",name)
        if email is not None:
            if u["role"] != ADMIN:
                raise PermissionError("Only administrators can update candidate email addresses.")
            # Saving the name alone must still work for legacy profiles with duplicate emails.
            if email != profile.get("email"):
                profile["email"] = update_candidate_email(db,cid,email)
        db.execute("UPDATE candidates SET profile=? WHERE id=?",(json.dumps(profile),cid))
        if archive:
            ensure_roster(db, cid, archived=True)
            db.execute("UPDATE accounts SET enabled=0 WHERE cid=?",(cid,))
        audit(db, u["email"], "candidate_archived" if archive else "candidate_updated", cid)

def manage(root,token,action,value,role=None,password=None):
    with authorized(root,token,ADMIN) as (db,u):
        if action=="institution":
            db.execute("UPDATE institution SET name=?",(clean("Institution",value),))
            audit(db, u["email"], "institution_updated", "institution")
        elif action=="create" and role in (ADMIN,STAFF):
            account(db,value,password,role)
            audit(db, u["email"], "account_created", address(value))
        elif action=="reset" and value!=u["email"]:
            if not isinstance(password, str) or not 12 <= len(password) <= 256 or not password.strip():
                raise ValueError("Password must contain 12–256 characters.")
            if not db.execute("SELECT 1 FROM accounts WHERE email=?", (value,)).fetchone():
                raise ValueError("Select an existing account.")
            db.execute("UPDATE accounts SET digest=? WHERE email=?", (HASH.hash(password), value))
            db.execute("UPDATE tickets SET expires=0 WHERE email=?", (value,))
            audit(db, u["email"], "password_reset", value)
        elif action=="update" and value!=u["email"] and role in (ADMIN,STAFF,"Disabled",STUDENT):
            row = db.execute("SELECT cid FROM accounts WHERE email=?",(value,)).fetchone()
            if not row or (role!="Disabled" and bool(row["cid"])!=(role==STUDENT)):
                raise ValueError("Keep staff and candidate identities separate.")
            if db.execute("SELECT 1 FROM roster WHERE cid=? AND archived=1",(row["cid"],)).fetchone():
                raise ValueError("Archived candidate.")
            db.execute("UPDATE tickets SET expires=0 WHERE email=?",(value,))
            db.execute("UPDATE accounts SET enabled=?,role=CASE WHEN ? THEN role ELSE ? END WHERE email=?",
                       (role!="Disabled",role=="Disabled",role,value))
            audit(db, u["email"], "access_updated", value)
        else:
            raise PermissionError("Invalid account action.")


def validate_exam_date(db, day, minutes):
    maximum = 720
    if isinstance(db, Transaction):
        from .institution_trials import MAX_MINUTES
        maximum = MAX_MINUTES
    if not isinstance(day, date) or day < exam_date(db) or type(minutes) is not int or not 1 <= minutes <= maximum:
        raise ValueError(f"Choose today or later and a duration of 1–{maximum} minutes.")


def duplicate_assignment(db, cids, exam, subject, day, minutes, *, exclude=None):
    ids = ",".join("?" for _ in cids)
    legacy = " AND s.cancelled=0" if isinstance(db, Transaction) else ""
    rows = db.execute(f"""SELECT s.exam,s.subject FROM schedule s JOIN assignments a ON a.exam_id=s.id
        LEFT JOIN assignment_cancellations c ON c.assignment=a.id
        WHERE s.day=? AND s.minutes=? AND a.cid IN ({ids}) AND c.assignment IS NULL
            AND (? IS NULL OR a.id<>?) {legacy}""", (day, minutes, *sorted(cids), exclude, exclude))
    return any(row["exam"].casefold() == exam.casefold() and row["subject"].casefold() == subject.casefold()
               for row in rows)


def schedule(root,token,exam,subject,day,minutes,examiner,instructions,cids, *, retake=False, request_id=None):
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        if u["role"]==STAFF and examiner!=u["email"]:
            raise PermissionError
        if not db.execute("SELECT 1 FROM accounts WHERE email=? AND role=? AND enabled=1",
                          (examiner,STAFF)).fetchone():
            raise ValueError("Select an active examiner.")
        validate_exam_date(db, day, minutes)
        cids = set(cids)
        allowed = {p["candidate_id"] for p in people(db,u) if not p["archived"]}
        if not cids or not cids <= allowed:
            raise ValueError("Select active candidates within your roster.")
        exam, subject = clean("Exam", exam), clean("Subject", subject)
        instructions = clean("Instructions", instructions, 2000)
        day = day.isoformat()
        if request_id is not None:
            if not re.fullmatch(r"[a-f0-9]{32}", request_id):
                raise ValueError("Invalid scheduling request.")
            signature = digest(json.dumps([u["email"], exam, subject, day, minutes, examiner, instructions,
                                           sorted(cids), retake is True], ensure_ascii=False))
            prior = db.execute("SELECT signature,exam_id FROM schedule_requests WHERE request_id=?",
                               (request_id,)).fetchone()
            if prior:
                if prior["signature"] != signature:
                    raise ValueError("The scheduling form changed. Refresh it and submit again.")
                return prior["exam_id"]
        if retake is not True and duplicate_assignment(db, cids, exam, subject, day, minutes):
            raise ValueError("An identical assignment already exists. Confirm an intentional retake to continue.")
        eid = db.execute("""INSERT INTO schedule(exam,subject,day,minutes,examiner,instructions)
            VALUES(?,?,?,?,?,?)""",(exam,subject,day,minutes,examiner,instructions)).lastrowid
        for cid in sorted(cids):
            ensure_roster(db, cid)
            db.execute("INSERT INTO assignments(exam_id,cid) VALUES(?,?)",(eid,cid))
        if request_id is not None:
            db.execute("INSERT INTO schedule_requests(request_id,signature,exam_id) VALUES(?,?,?)",
                       (request_id,signature,eid))
        audit(db, u["email"], "examination_scheduled", eid)
        return eid

def assigned(db,u):
    hosted = isinstance(db, Transaction)
    extra = (",r.deadline, EXISTS (SELECT 1 FROM run_end_requests er WHERE er.session=r.session) AS end_requested"
             if hosted else "")
    cancelled = "s.cancelled=1 OR " if hosted else ""
    return [dict(r) for r in db.execute("""SELECT a.id,a.cid,s.exam,s.subject,s.day,s.minutes,
        s.instructions,s.examiner,r.session,r.started,r.completed,r.seconds,r.observations,r.calibration,
        s.id AS exam_id, CASE WHEN """ + cancelled + """c.assignment IS NOT NULL THEN 1 ELSE 0 END AS cancelled
        """ + extra + """
        FROM assignments a JOIN schedule s ON a.exam_id=s.id LEFT JOIN runs r ON r.assignment=a.id
        LEFT JOIN assignment_cancellations c ON c.assignment=a.id
        WHERE ? OR s.examiner=? OR a.cid=? ORDER BY day DESC,a.id DESC""",
        (u["role"]==ADMIN,u["email"] if u["role"]==STAFF else None,
         u["cid"] if u["role"]==STUDENT else None))]

def pending_assignment(db, user, assignment):
    row = next((item for item in assigned(db, user) if item["id"] == assignment), None)
    if not row or row["cancelled"] or row["session"]:
        raise PermissionError("Choose an available assignment that has not started.")
    return row


def cancel_assignment(root, token, assignment):
    with authorized(root, token, ADMIN, STAFF) as (db, user):
        row = pending_assignment(db, user, assignment)
        db.execute("INSERT INTO assignment_cancellations(assignment,cancelled_at) VALUES(?,?)",
                   (row["id"], datetime.now(timezone.utc).isoformat()))
        audit(db, user["email"], "assignment_cancelled", row["id"])


def reschedule_assignment(root, token, assignment, day, minutes, *, retake=False):
    with authorized(root, token, ADMIN, STAFF) as (db, user):
        row = pending_assignment(db, user, assignment)
        validate_exam_date(db, day, minutes)
        day = day.isoformat()
        if (day, minutes) == (row["day"], row["minutes"]):
            return
        if retake is not True and duplicate_assignment(
                db, {row["cid"]}, row["exam"], row["subject"], day, minutes, exclude=row["id"]):
            raise ValueError("An identical assignment already exists on that date.")
        schedule_id = db.execute("""INSERT INTO schedule(exam,subject,day,minutes,examiner,instructions)
            VALUES(?,?,?,?,?,?)""", (row["exam"],row["subject"],day,minutes,row["examiner"],row["instructions"])).lastrowid
        db.execute("UPDATE assignments SET exam_id=? WHERE id=?", (schedule_id, assignment))
        audit(db, user["email"], "assignment_rescheduled", assignment)

def workspace(root,token):
    with authorized(root,token,ADMIN,STAFF,STUDENT) as (db,u):
        users = [dict(r) for r in db.execute("SELECT email,role,enabled,cid FROM accounts")] if u["role"]==ADMIN else []
        return u,people(db,u),assigned(db,u),users

def prepare(root,token,aid,sid=None,consent=False):
    with authorized(root,token,STUDENT) as (db,u):
        a = next((x for x in assigned(db,u) if x["id"]==aid),None)
        if not a or a["cancelled"] or a["session"] or a["day"]!=date.today().isoformat():
            raise PermissionError("This assignment is unavailable today or already started.")
        if not db.execute("SELECT 1 FROM accounts WHERE email=? AND role=? AND enabled=1",
                          (a["examiner"], STAFF)).fetchone():
            raise PermissionError("This assignment is unavailable today or already started.")
        p = people(db,u)[0]
        if p["archived"]:
            raise PermissionError
        snapshot = dict(candidate_id=a["cid"],candidate=p["candidate"],institution=u["institution"],
                        exam=a["exam"],subject=a["subject"],minutes=a["minutes"],assignment_id=aid)
        if sid is not None:
            from .evidence_service import safe_id
            if not safe_id(sid):
                raise ValueError("Invalid session ID.")
            sid = str(sid)
            if not isinstance(root, registry.DemoWorkspace):
                report_files = (root / "reports" / f"review_summary_{sid}.json",
                                root / "reports" / f"review_timeline_{sid}.csv")
                if any(path.exists() for path in report_files) or (root / "evidence" / f"session_{sid}").exists():
                    raise ValueError("Session ID already used.")
            db.execute("INSERT INTO exams VALUES(?,?)",(sid,json.dumps(snapshot)))
            db.execute("INSERT INTO runs(session,assignment,started,consent) VALUES(?,?,?,?)",
                       (sid,aid,datetime.now(timezone.utc).isoformat(),int(consent)))
        return snapshot

def check_local_run(root, token, sid):
    """Stop desktop monitoring when the bound account or assignment loses access."""
    with authorized(root, token, STUDENT) as (db, user):
        active = db.execute("""SELECT 1 FROM runs r JOIN assignments a ON a.id=r.assignment
            JOIN schedule s ON s.id=a.exam_id JOIN roster p ON p.cid=a.cid
            JOIN accounts e ON e.email=s.examiner
            WHERE r.session=? AND a.cid=? AND r.completed IS NULL AND p.archived=0
                AND e.enabled=1 AND e.role=?""", (sid, user["cid"], STAFF)).fetchone()
        if not active:
            raise PermissionError("The examination is no longer authorized.")

def finish(root,summary, *, mirror=None):
    sid = str(summary["session_id"])
    with registry.connection(root) as db:
        if db.execute("""UPDATE runs SET completed=?,seconds=?,observations=?,calibration=?
            WHERE session=? AND completed IS NULL""",(datetime.now(timezone.utc).isoformat(),
            summary["session_duration_s"],summary["raw_event_count"],summary["calibration_status"],sid)).rowcount:
            db.executemany("""INSERT INTO captures(session,reference)
                SELECT session, ? FROM runs WHERE session=? AND consent=1""",
                [(ref,sid) for ref in summary.get("evidence_references", [])])
            if isinstance(root, registry.DemoWorkspace):
                db.execute("INSERT INTO demo_reports VALUES (?,?)", (sid, json.dumps(summary, allow_nan=False)))
            elif mirror is not None:
                from database import enqueue
                enqueue(db, summary, *mirror)

def remaining(start,minutes,now):
    import math
    return max(0,math.ceil(minutes*60-(now-start)))

def scope(db,u):
    if u["role"]==ADMIN:
        return None
    return {a["session"] for a in assigned(db,u) if a["session"]}

def reports(root,token):
    if isinstance(root, InstitutionStore):
        from .institution_trials import reports as institutional_reports
        return institutional_reports(root, token), "Institutional database", []
    from .data_service import load,mysql_sessions,decorate,hide_evidence
    from .evidence_service import resolve
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        allowed = scope(db,u)
        if isinstance(root, registry.DemoWorkspace):
            records = [json.loads(row["summary"]) for row in db.execute("SELECT * FROM demo_reports")
                       if allowed is None or row["session"] in allowed]
            audit = [dict(row) for row in db.execute("SELECT * FROM reviews ORDER BY id")]
            return decorate(records, audit), "Synthetic data only", []
        consent = dict(db.execute("SELECT session,consent FROM runs").fetchall())
        captures = {}
        for sid, ref in db.execute("SELECT session,reference FROM captures"):
            captures.setdefault(sid, set()).add(ref)
        reserved = {row[0] for row in db.execute("SELECT session FROM exams")}
    _,links,audit = registry.read(root)
    records,errors = load(root)
    from database import queued_status
    for sid, receipt in queued_status(root).items():
        if sid in records:
            records[sid].update(receipt)
    source = mysql_sessions(records, reserved) if allowed is None else "Assigned reports"
    rows = []
    for sid,row in records.items():
        if allowed is not None and sid not in allowed:
            continue
        row.update(links.get(sid,{}))
        row["session_id"] = sid
        if not row.get("candidate"):
            row["candidate"] = "Legacy candidate unknown"
        if not row.get("exam"):
            row["exam"] = "Legacy examination unknown"
        if consent.get(sid) == 0:
            hide_evidence(row)
        elif sid in consent:
            linked = captures.get(sid, set())
            for event in row["timeline"]:
                event["evidence"] = [ref for ref in event["evidence"] if ref in linked]
            row["evidence_references"] = sorted({ref for event in row["timeline"] for ref in event["evidence"]})
            row["evidence_count"] = sum(resolve(root,sid,ref) is not None for ref in row["evidence_references"])
        row["reviewer_remarks"] = [a["remarks"] for a in audit if a["session"]==sid]
        rows.append(row)
    return decorate(rows,audit),source,errors if allowed is None else []

def review(root,token,sid,episode,state,remarks):
    if state not in registry.STATES or not isinstance(remarks, str) or not remarks.strip() or len(remarks)>2000:
        raise ValueError("Choose a decision and enter up to 2,000 characters.")
    sid, episode = str(sid), str(episode)
    if isinstance(root, InstitutionStore):
        from .institution_trials import review as institutional_review
        return institutional_review(root, token, sid, episode, state, remarks.strip())
    records, _, _ = reports(root,token)
    record = next((row for row in records if row["session_id"] == sid),None)
    if record is None:
        raise PermissionError("This session is unavailable.")
    if not any(str(event["id"]) == episode for event in record["timeline"]):
        raise ValueError("This observation is unavailable.")
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        allowed = scope(db,u)
        if allowed is not None and str(sid) not in allowed:
            raise PermissionError
        db.execute("""INSERT INTO reviews(session,episode,state,remarks,reviewer,recorded_at)
                    VALUES(?,?,?,?,?,?)""",(str(sid),str(episode),state,remarks.strip(),u["email"],
                    datetime.now(timezone.utc).isoformat(timespec="seconds")))

def evidence(root,token,record,ref,thumb=False):
    from .data_service import load
    from .evidence_service import image
    with authorized(root,token,ADMIN,STAFF) as (db,u):
        allowed = scope(db,u)
        sid = str(record["session_id"])
        if allowed is not None and sid not in allowed:
            raise PermissionError
        run = db.execute("SELECT consent FROM runs WHERE session=?",(sid,)).fetchone()
        if run is not None and not run["consent"]:
            return None
        if (run is not None or allowed is not None) and not db.execute(
                "SELECT 1 FROM captures WHERE session=? AND reference=?",(sid,ref)).fetchone():
            return None
    canonical = load(root,sid)[0].get(sid)
    return image(root,canonical,ref,thumb) if canonical else None

