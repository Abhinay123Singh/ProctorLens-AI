"""Session-local metrics and separate review reports. No database dependency."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from statistics import mean
from uuid import uuid4

from review_engine import ReviewEngine, confidence, covered, interval, number


def clean_record(record):
    # JSON has no NaN or infinity. Keep the caller's original dictionary intact.
    return {key: None if isinstance(value, float) and not isfinite(value) else value
            for key, value in record.items()}


def stats(values):
    valid = [x for x in values if number(x) is not None]
    return dict(measured=len(valid), missing=len(values)-len(valid),
                minimum=min(valid, default=None), maximum=max(valid, default=None),
                average=round(mean(valid), 4) if valid else None)


class SessionAnalytics:
    def __init__(self, session_id, start, cooldown=30, engine=None):
        self.session_id = str(session_id if session_id is not None else uuid4().hex)
        if not self.session_id.replace("-", "").replace("_", "").isalnum():
            raise ValueError("Invalid session ID")
        self.start = start
        self.wall_start = datetime.now(timezone.utc)
        self.started_at = self.wall_start.isoformat()
        self.engine = engine or ReviewEngine()
        if number(cooldown) is None:
            raise ValueError("Cooldown must be nonnegative")
        self.cooldown = cooldown
        self.next_allowed = start
        self.attempts = []
        self.pause = None
        self.paused_seconds = 0
        self.frames = 0
        self.last_frame = None
        self.records = []
        self.gesture = None
        self.warning = None

    def request(self, now):
        attempt = dict(start_s=now-self.start, status="blocked", pause_s=0)
        self.attempts.append(attempt)
        if self.pause is not None or now < self.next_allowed:
            attempt["reason"] = "active" if self.pause is not None else "cooldown"
            attempt["end_s"] = attempt["start_s"]
            return False
        attempt["status"] = "active"
        self.pause = attempt
        self.gesture = None
        return True

    def resume(self, now, status, reason=None):
        if self.pause is None:
            return
        end = now - self.start
        self.pause.update(status=status, end_s=end, pause_s=end-self.pause["start_s"],
                          reason=reason)
        self.paused_seconds += self.pause["pause_s"]
        self.pause = None
        self.next_allowed = now + self.cooldown

    def paused_at(self, now):
        active = max(0, now-self.start-self.pause["start_s"]) if self.pause else 0
        return self.paused_seconds + active

    @property
    def calibration_status(self):
        # Failed retries leave the last successful detector settings in place.
        if any(attempt["status"] == "success" for attempt in self.attempts):
            return "success"
        return next((a["status"] for a in reversed(self.attempts)
                     if a["status"] != "blocked"), "Not attempted")

    def clock_at(self, seconds):
        offset = number(seconds)
        return (self.wall_start + timedelta(seconds=offset)).isoformat(
            timespec="milliseconds") if offset is not None else None

    def frame(self, now, *, track_gaps=True):
        self.frames += 1
        if self.last_frame is not None and now-self.last_frame > 1:
            if track_gaps:
                self.records.append(dict(event="Camera interruption",
                                         start_s=self.last_frame-self.start,
                                         duration=now-self.last_frame))
            self.gesture = None
        self.last_frame = now

    def observe(self, monitor, duration, gesture, now):
        # Keep one working copy per warning. Legacy records stay untouched.
        if monitor.warning_issued:
            if self.warning is None or self.warning["segment"] != len(monitor.events):
                self.warning = dict(monitor.events[-1], segment=len(monitor.events),
                                    threshold_duration_s=monitor.events[-1]["duration"],
                                    start_s=monitor.event_start-self.start,
                                    confirmed_s=now-self.start)
                self.records.append(self.warning)
            self.warning["duration"] = round(duration, 3)
        if gesture != "Frequent Finger Changes":
            self.gesture = None
        elif self.gesture is None:
            self.gesture = dict(event=gesture, start_s=now-self.start)
            self.records.append(self.gesture)
        else:
            self.gesture["duration"] = round(now-self.start-self.gesture["start_s"], 3)

    def finish(self, now, phone, *, evidence=None, include_first_hit=False):
        """Finalize copies. Legacy callers retain V4 confirmation-to-last timing."""
        records = []
        for index, original in enumerate(self.records, 1):
            row = dict(original)
            if "segment" in row:
                row["event_id"] = f"exam-{row['segment']}"
            else:
                row["event_id"] = f"context-{index}"
            records.append(row)
        self.resume(now, "interrupted", "Session ended during calibration")
        spans = getattr(phone, "event_spans", [])
        for i, event in enumerate(phone.events):
            record = dict(event, event_id=f"phone-{i+1}", duration=None)
            if i < len(spans):
                first, last = spans[i]
                confirmations = getattr(phone, "confirmed_times", [])
                record["confirmed_s"] = first-self.start
                if i < len(confirmations):
                    record["confirmation_processed_s"] = confirmations[i]-self.start
                hits = getattr(phone, "first_hits", [])
                if include_first_hit and i < len(hits) and self.start <= hits[i] <= first:
                    first = hits[i]
                record["start_s"] = first-self.start
                if last > first:
                    record["duration"] = round(last-first, 3)
                else:
                    record["duration_reason"] = "Only one timed phone measurement"
            else:
                # A wall clock alone cannot locate a legacy event on this session clock.
                record["start_s"] = None
                record["duration_reason"] = "No monotonic phone timestamps"
            records.append(record)
        if evidence is not None:
            for row in records:
                row.update(evidence.files.get(row["event_id"], {}))
                if row.get("evidence"):
                    status = "Captured"
                elif row["event_id"].startswith("context-"):
                    status = "Context only · no automatic photo"
                else:
                    status = "No capture recorded" if evidence.enabled else "Capture disabled"
                row["evidence_status"] = evidence.failures.get(row["event_id"], status)
        completed = getattr(phone, "completed", 0)
        total = number(getattr(phone, "total_latency_ms", None))
        latency = total / completed if completed and total is not None else None
        return self.summary(records, now-self.start, latency)

    def summary(self, records, duration=None, latency=None):
        duration = number(duration)
        records = [clean_record(row) for row in records]
        for index, row in enumerate(records, 1):
            row.setdefault("event_id", f"record-{index}")
            row["session_id"] = self.session_id
            row.setdefault("duration", None)
            if number(row.get("start_s")) is not None:
                row["end_s"] = (row["start_s"] + row["duration"]
                                if number(row["duration"]) is not None else None)
            for offset, stamp in (("start_s","started_at"),("confirmed_s","confirmed_at"),
                                  ("end_s","ended_at")):
                row[stamp] = self.clock_at(row.get(offset))
            if "confirmation_processed_s" in row:
                row["confirmation_processed_at"] = self.clock_at(row["confirmation_processed_s"])
        episodes = self.engine.aggregate(records)
        for episode in episodes:
            members = [records[i] for i in episode["source_indices"]]
            episode["session_id"] = self.session_id
            episode["event_ids"] = [row["event_id"] for row in members]
            episode["time"] = members[0].get("time")
            if episode["duration"] is None:
                episode["end_s"] = None
                episode["explanation"] += " " + members[0].get(
                    "duration_reason", "Insufficient timed measurements.")
            episode["started_at"] = self.clock_at(episode["start_s"]) if any(
                r["started_at"] for r in members) else None
            episode["ended_at"] = self.clock_at(episode["end_s"]) if episode["started_at"] else None
            episode["confirmed_at"] = next((r["confirmed_at"] for r in members if r["confirmed_at"]), None)
            episode["confirmation_processed_at"] = next((r["confirmation_processed_at"]
                    for r in members if r.get("confirmation_processed_at")), None)
            episode["captured_at"] = next((r["captured_at"] for r in members if r.get("captured_at")), None)
            episode["evidence_status"] = "; ".join(dict.fromkeys(
                r["evidence_status"] for r in members if r.get("evidence_status"))) or "Unavailable"
            for row in members:
                row["priority"] = episode["priority"]
                row["explanation"] = episode["explanation"]
        by_type = {}
        for name in sorted({e["event"] for e in episodes}):
            lengths = [e["duration"] for e in episodes if e["event"] == name]
            by_type[name] = dict(episodes=len(lengths), total_s=sum(
                x for x in lengths if x is not None) if any(x is not None for x in lengths)
                else None, **stats(lengths))
        spans = [interval(r) for r in records if number(r.get("duration")) is not None]
        pauses = [a for a in self.attempts if "end_s" in a and a["status"] != "blocked"]
        gaps = [r for r in records if r.get("event") == "Camera interruption"]
        return dict(session_id=self.session_id, started_at=self.started_at, completed_at=self.clock_at(duration),
                    time_basis="Seconds from session start (legacy time-only input: seconds from midnight)",
                    session_duration_s=duration, raw_event_count=len(records),
                    unique_episodes=len(episodes), duplicates_merged=len(records)-len(episodes),
                    measured_union_s=covered(s for s in spans if s[0] is not None),
                    event_duration_s=by_type,
                    phone_confidence=stats([confidence(r) for r in records
                                            if r.get("event") == "Phone Detected"]),
                    calibration_status=self.calibration_status,
                    calibration_attempts=[{**a, "started_at": self.clock_at(a["start_s"]),
                                           "ended_at": self.clock_at(a.get("end_s"))} for a in self.attempts],
                    calibration_counts=dict(Counter(a["status"] for a in self.attempts)),
                    monitoring_pauses=len(pauses), pause_s=sum(a["pause_s"] for a in pauses),
                    frame_gaps=len(gaps), frame_gap_s=sum(r["duration"] for r in gaps)
                    if all(number(r.get("duration")) is not None for r in gaps) else None,
                    average_webcam_fps=self.frames/duration if self.frames and duration else None,
                    average_phone_latency_ms=number(latency),
                    review_settings=vars(self.engine), cooldown_s=self.cooldown,
                    observations=records, timeline=episodes,
                    notice="Human review required. Priorities only order review.")

    def write(self, summary, directory="reports"):
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        summary_path = folder / f"review_summary_{self.session_id}.json"
        timeline_path = folder / f"review_timeline_{self.session_id}.csv"
        fields = ["session_id", "event_ids", "time", "id", "start_s", "end_s", "event", "family", "duration", "frequency",
                  "confidence", "uncertain", "priority", "explanation", "evidence",
                  "overlaps", "corroboration", "source_indices", "started_at", "confirmed_at",
                  "ended_at", "captured_at", "confirmation_processed_at", "evidence_status",
                  "session_started_at", "event_started_at"]
        with summary_path.open("x", encoding="utf-8") as file:
            json.dump(summary, file, indent=2, allow_nan=False)
        with timeline_path.open("x", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields)
            writer.writeheader()
            for episode in summary["timeline"]:
                writer.writerow({k: json.dumps(v) if isinstance(v, list) and v
                                 else "" if v == [] else v for k, v in dict(
                                     episode, session_started_at=summary["started_at"],
                                     event_started_at=episode.get("started_at")).items()})
        return summary_path, timeline_path
