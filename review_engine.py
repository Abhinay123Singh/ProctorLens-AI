"""Human review of timed observations. All numeric times are seconds."""
from math import isfinite


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if isfinite(value) and value >= 0 else None


def confidence(record):
    value = number(record.get("confidence"))
    return value if value is not None and value <= 1 else None


def covered(intervals):
    """Union length. Unknown durations and gaps contribute no measured time."""
    end = None
    total = 0
    for start, stop in sorted(intervals):
        total += max(0, stop - (start if end is None else max(start, end)))
        end = stop if end is None else max(end, stop)
    return round(total, 3) if end is not None else None


def interval(record):
    # Legacy warning times mark the END of the recorded duration.
    duration = number(record.get("duration"))
    start = number(record.get("start_s"))
    if start is None and "start_s" in record:
        return None, None
    if start is None:
        try:
            h, m, s = map(int, record["time"].split(":"))
            if not (0 <= h < 24 and 0 <= m < 60 and 0 <= s < 60):
                return None, None
            start = h * 3600 + m * 60 + s - (duration or 0)
        except (KeyError, AttributeError, ValueError):
            return None, None
    return start, start + (duration or 0)


class ReviewEngine:
    # Head and gaze share one signal family. Context never raises priority.
    families = {"Head Deviation": "orientation", "Gaze Deviation": "orientation",
                "Phone Detected": "phone", "No Face": "quality",
                "Multiple Faces": "quality", "Gaze Unavailable": "quality",
                "Gaze Uncertain": "quality", "Camera interruption": "quality"}

    def __init__(self, merge_gap=0.5, phone_min=0.5, long_seconds=8):
        if any(number(v) is None for v in (merge_gap, phone_min, long_seconds)) or phone_min > 1:
            raise ValueError("Invalid review settings")
        self.merge_gap = merge_gap
        self.phone_min = phone_min
        self.long_seconds = long_seconds

    def aggregate(self, records):
        """Pass session-relative start_s or a same-day HH:MM:SS legacy log."""
        episodes = []
        last = {}
        rows = [(interval(row), i, row) for i, row in enumerate(records)]
        rows.sort(key=lambda item: (item[0][0] is None, item[0][0] or 0))
        for (start, end), i, row in rows:
            name = row.get("event") or "Unknown"
            family = self.families.get(name, "context")
            if (row.get("uncertain") or row.get("quality") == "uncertain") and family == "orientation":
                family = "quality"
            key = (name, family, row.get("direction"), row.get("segment"))
            ep = last.get(key)
            if ep is None or start is None or start > ep["end_s"] + self.merge_gap:
                ep = dict(event=name, family=family, start_s=start, end_s=end,
                          id=len(episodes)+1, source_indices=[], evidence=[],
                          intervals=[], scores=[], overlaps=[], corroboration=[])
                episodes.append(ep)
                last[key] = ep
            ep["source_indices"].append(i)
            ep["end_s"] = end if start is None else max(end, ep["end_s"])
            if start is not None:
                ep["intervals"].append((start, end))
            score = confidence(row)
            if score is not None:
                ep["scores"].append(score)
            ref = row.get("evidence") or row.get("evidence_path") or row.get("evidence_reference")
            if ref and str(ref) not in ep["evidence"]:
                ep["evidence"].append(str(ref))

        active = []
        for ep in episodes:
            scores = ep.pop("scores")
            ep["confidence"] = min(scores, default=None)
            ep["frequency"] = len(ep["source_indices"])
            ep["uncertain"] = ep["event"] == "Gaze Uncertain" or any(
                records[i].get("uncertain") or records[i].get("quality") == "uncertain"
                for i in ep["source_indices"])
            if ep["family"] == "phone" and (
                    len(scores) < ep["frequency"] or min(scores) < self.phone_min):
                ep["uncertain"] = True
            timed = [span for span, i in zip(ep["intervals"], ep["source_indices"])
                     if number(records[i].get("duration")) is not None]
            ep["duration"] = covered(timed)
            if ep["start_s"] is None:
                # Duration may still be known even without a timestamp.
                ep["duration"] = number(records[ep["source_indices"][0]].get("duration"))
                continue
            active = [a for a in active if a["end_s"] >= ep["start_s"]]
            for a in active:
                if not any(x <= v and u <= y for x, y in a["intervals"]
                           for u, v in ep["intervals"]):
                    continue
                ep["overlaps"].append(a["id"])
                a["overlaps"].append(ep["id"])
                if ({a["family"], ep["family"]} == {"phone", "orientation"}
                        and not a["uncertain"] and not ep["uncertain"]):
                    for target, other in ((a, ep), (ep, a)):
                        if other["family"] not in target["corroboration"]:
                            target["corroboration"].append(other["family"])
            active.append(ep)

        for ep in episodes:
            del ep["intervals"]
            self._explain(ep)
        return episodes

    def _explain(self, ep):
        duration = ep["duration"]
        if ep["family"] == "quality":
            priority, reason = "quality", "Check monitoring conditions and visibility."
        elif ep["family"] == "context":
            priority, reason = "context", "Context only. Ordinary movements can produce this signal."
        elif ep["uncertain"]:
            priority, reason = "verify", "Phone confidence is low, missing or flagged uncertain. Verify the object."
        elif ep["corroboration"]:
            priority, reason = "earlier", "Overlaps a separate signal: " + ", ".join(ep["corroboration"]) + "."
        elif duration is not None and duration >= self.long_seconds:
            priority, reason = "earlier", f"Measured duration reached {self.long_seconds:g} seconds."
        else:
            priority, reason = "standard", "Check the observation in its original context."
        ep["priority"] = priority
        length = "duration unavailable" if duration is None else f"{duration:g} s measured"
        ep["explanation"] = f"{ep['event']} ({length}, {ep['frequency']} records). {reason} Human review required."

