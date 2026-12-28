"""Normalize local reports without assuming missing measurements were zero."""
import csv
import json
import math
from .evidence_service import safe_id, resolve
from .report_time import chronological_key


def numeric(value):
    if isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) and n >= 0 else None
    except (TypeError, ValueError):
        return None


def normalize(row, index):
    item = dict(row)
    if item.get("event_started_at"):
        item["started_at"] = item["event_started_at"]
    for key in ("duration", "confidence", "start_s", "end_s"):
        item[key] = numeric(item.get(key))
    if item["confidence"] is not None and item["confidence"] > 1:
        item["confidence"] = None
    if "frequency" in item:
        frequency = numeric(item["frequency"])
        item["frequency"] = int(frequency) if frequency is not None else None
    refs = item.get("evidence") or item.get("evidence_path") or []
    if isinstance(refs, str):
        try:
            refs = json.loads(refs) if refs.startswith("[") else [refs]
        except ValueError:
            refs = []
    item["evidence"] = [r for r in refs if isinstance(r, str)] if isinstance(refs, list) else []
    item["id"] = str(item.get("id") or item.get("event_id") or index)
    item["event"] = str(item.get("event") or "Unclassified")
    return item


DURATION_FIELDS = (
    ("Planned exam", "planned_duration_s"),
    ("Active exam", "active_duration_s"),
    ("Calibration pause", "pause_s"),
    ("Total elapsed", "session_duration_s"),
)


def durations(record):
    total = numeric(record.get("session_duration_s"))
    pause = numeric(record.get("pause_s"))
    minutes = numeric(record.get("minutes"))
    return dict(planned_duration_s=minutes * 60 if minutes is not None else None,
                active_duration_s=total - pause if total is not None and pause is not None and pause <= total else None,
                pause_s=pause, session_duration_s=total)


def hide_evidence(record):
    record.update(automatic_evidence_consent=False, evidence_count=0, evidence_references=[])
    for key in ("timeline", "observations"):
        for event in record.get(key) or []:
            if isinstance(event, dict):
                for field in ("evidence_path", "captured_at"):
                    event.pop(field, None)
                event.update(evidence=[], evidence_status="Consent not granted")


def load(root, session_id=None):
    folder = root / "reports"
    problems, result = [], {}
    if session_id is not None and not safe_id(session_id):
        return result, problems
    if folder.resolve() != folder.absolute():
        return result, ["Redirected report directory skipped."]
    for pattern, prefix in (("review_summary_*.json","review_summary_"),
                            ("review_timeline_*.csv","review_timeline_")):
        files = folder.glob(pattern if session_id is None else pattern.replace("*", str(session_id)))
        for file in files:
            sid = file.stem[len(prefix):]
            try:
                if not safe_id(sid) or file.is_symlink() or file.stat().st_size > 25_000_000:
                    raise ValueError
                with file.open(encoding="utf-8-sig", newline="") as stream:
                    if file.suffix == ".json":
                        data = json.load(stream,parse_constant=lambda _: None)
                        if not isinstance(data, dict) or str(data.get("session_id",sid)) != sid:
                            raise ValueError
                        if any(not isinstance(data.get(k, []), list) for k in ("timeline","observations","calibration_attempts")
                               if data.get(k) is not None):
                            raise ValueError
                        result[sid] = dict(data, session_id=sid)
                    else:
                        rows = list(csv.DictReader(stream))
                        if any(str(r.get("session_id") or sid) != sid for r in rows):
                            raise ValueError
                        record = result.setdefault(sid, dict(session_id=sid))
                        if rows and rows[0].get("session_started_at") and not record.get("started_at"):
                            record["started_at"] = rows[0]["session_started_at"]
                        if not record.get("timeline"):
                            record["timeline"] = rows
            except (ValueError, csv.Error, OSError, TypeError):
                problems.append("A report could not be read safely.")
    for sid, record in result.items():
        events = record.get("timeline") or record.get("observations") or []
        record["timeline"] = [normalize(e, i) for i,e in enumerate(events,1) if isinstance(e,dict)]
        available = set()
        for event in record["timeline"]:
            if record.get("automatic_evidence_consent") is False:
                continue
            refs = event["evidence"]
            found = {ref for ref in refs if resolve(root,sid,ref)}
            available.update(found)
            if refs and len(found) < len(set(refs)):
                event["evidence_status"] = "Some files missing" if found else "Files unavailable"
            else:
                event.setdefault("evidence_status","Available" if found else "No reference recorded")
        record["evidence_count"] = len(available)
        if record.get("automatic_evidence_consent") is False:
            hide_evidence(record)
        if record.get("raw_event_count") is None and isinstance(record.get("observations"), list):
            record["raw_event_count"] = len(record["observations"])
        for key in ("session_duration_s","average_webcam_fps","average_phone_latency_ms","raw_event_count"):
            record[key] = numeric(record.get(key))
        if record["raw_event_count"] is not None:
            record["raw_event_count"] = int(record["raw_event_count"])
        attempts = [a for a in record.get("calibration_attempts") or [] if isinstance(a,dict)]
        if attempts:
            outcomes = [a.get("status") for a in attempts if a.get("status") in
                        {"success","failed","interrupted"}]
            if record.get("calibration_status") in (None,"blocked"):
                if "success" in outcomes:
                    record["calibration_status"] = "success"
                elif outcomes:
                    record["calibration_status"] = outcomes[-1]
    return result, problems


def mysql_sessions(records, reserved_ids=()):
    from database import Database, configured, requested
    if not configured():
        return "MySQL configuration incomplete · local reports" if requested() else "Local reports"
    import os
    if os.getenv("PL_DB_USER", "").casefold() == "root":
        return "MySQL requires an application account · local reports"
    try:
        with Database() as db:
            server = db.identity()
            mappings = {}
            if db.has_mirror_table():
                db.cursor.execute("""SELECT legacy_session_id,session_uuid,report
                    FROM proctorlens_mirror_sessions WHERE legacy_session_id IS NOT NULL""")
                mappings = {str(sid): (uuid, report) for sid, uuid, report in db.cursor.fetchall()}
            db.cursor.execute("""SELECT session_id,candidate_name,start_time,
                              TIMESTAMPDIFF(MICROSECOND,start_time,end_time)/1000000
                              FROM exam_sessions""")
            sessions = db.cursor.fetchall()
            db.cursor.execute("""SELECT session_id,event_time,event_name,duration,confidence
                              FROM exam_events ORDER BY session_id,event_time,event_name,duration,confidence""")
            mirrored = {str(r.get("mysql_session_id")) for r in records.values()
                        if r.get("mysql_server") == server}
            pending = {}
            keys = {}
            for sid, name, started, seconds in sessions:
                sid = str(sid)
                if sid in mappings:
                    uuid, payload = mappings[sid]
                    if uuid in records:
                        # A UUID lookup alone cannot confirm that the saved snapshot
                        # matches this local report. The durable receipt is authoritative.
                        continue
                    record = json.loads(payload)
                    if safe_id(uuid) and record.get("session_id") == uuid:
                        record["timeline"] = [normalize(event, i) for i, event in enumerate(
                            record.get("timeline") or [], 1)]
                        record.update(mysql_status="saved", mysql_session_id=int(sid), mysql_server=server)
                        record.update(evidence_count=0, evidence_references=[])
                        for event in record["timeline"] + (record.get("observations") or []):
                            if event.pop("evidence_path", None) or event.get("evidence"):
                                event["evidence_status"] = "Evidence retained in workstation storage"
                            event["evidence"] = []
                        pending[uuid] = record
                        continue
                if sid in mirrored:
                    continue
                key = f"mysql-{sid}" if sid in records or sid in reserved_ids else sid
                while key in records or key in reserved_ids:
                    key = f"mysql-{key}"
                keys[sid] = key
                pending[key] = dict(session_id=key, candidate=name or "Legacy candidate unknown",
                                    exam="Legacy examination unknown", timeline=[],
                                    started_at=started.isoformat() if started else None,
                                    session_duration_s=numeric(seconds))
            for key, stamp, name, duration, score in db.cursor.fetchall():
                if str(key) in keys:
                    rows = pending[keys[str(key)]]["timeline"]
                    rows.append(normalize(dict(event=name,time=str(stamp) if stamp is not None else None,duration=duration,
                                               confidence=float(score)/100 if score is not None else None),len(rows)+1))
            for key in keys.values():
                pending[key]["raw_event_count"] = len(pending[key]["timeline"])
        records.update(pending)
        return "MySQL + local reports"
    except Exception:
        return "MySQL unavailable · local reports"


def review_counts(record):
    episodes = len(record["timeline"])
    pending = sum(e.get("state", "Pending review") == "Pending review" for e in record["timeline"])
    raw = numeric(record.get("raw_event_count"))
    merged = record.get("duplicates_merged")
    if merged is None and raw is not None and record.get("unique_episodes") is not None and raw >= episodes:
        merged = int(raw) - episodes
    return dict(raw_event_count=int(raw) if raw is not None else None, unique_episodes=episodes,
                duplicates_merged=merged, reviewed_count=episodes-pending, pending_count=pending)


def decorate(records, audit):
    for record in records:
        entries = [a for a in audit if a["session"] == record["session_id"]]
        latest = {a["episode"]:a for a in entries}
        record.update(durations(record))
        record["audit"] = entries
        states = []
        record["timeline"].sort(key=lambda e: (e.get("start_s") is None, e.get("start_s") or 0))
        for e in record["timeline"]:
            decision = latest.get(str(e["id"]), {})
            e["state"] = decision.get("state", "Pending review")
            e.update({field: decision.get(field) for field in ("reviewer", "remarks", "recorded_at")})
            states.append(e["state"])
        record["status"] = next((s for s in ("Needs clarification","Technical issue","Pending review")
                                 if s in states), "Reviewed" if states else "No review items")
    return sorted(records, key=lambda r: chronological_key(r.get("started_at")), reverse=True)
