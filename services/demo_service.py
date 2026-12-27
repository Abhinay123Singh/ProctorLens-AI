"""Synthetic, in-memory fixtures. This module never opens a file or database."""
from datetime import datetime, timedelta, timezone
from random import Random


def sessions():
    rng = Random(745)
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    signals = [
        ("Head Deviation", "standard", "Check whether the movement relates to reading or working on paper."),
        ("Phone Detected", "verify", "The object needs visual verification. Similar shapes can trigger the detector."),
        ("Gaze Deviation", "standard", "Consider screen position and the calibration baseline."),
        ("No Face", "quality", "Check camera position and lighting before interpreting this gap."),
        ("Frequent Finger Changes", "context", "Ordinary hand movements are contextual information only."),
        ("Multiple Faces", "quality", "Check the setting and any permitted assistance.")]
    out = []
    for i in range(42):
        start = now - timedelta(hours=2+i*7+rng.randint(0, 4))
        sid = f"DEMO-{len(range(42))-i:03}"
        events = []
        for j in range(rng.randint(1, 5) if i % 5 != 4 else 0):
            kind, priority, text = signals[(i+j) % len(signals)]
            offset = 85+j*430+rng.randrange(150)
            length = round(rng.uniform(3, 14), 1)
            score = round(rng.uniform(.36, .92), 3) if kind == "Phone Detected" else None
            if kind == "Head Deviation" and length > 8:
                priority = "earlier"
            events.append(dict(id=j+1, event=kind, duration=length, confidence=score,
                               priority=priority, start_s=offset, end_s=offset+length,
                               time=(start+timedelta(seconds=offset)).strftime("%H:%M:%S"),
                               explanation=text, evidence=[]))
        status = "failed" if i % 9 == 6 else "success"
        out.append(dict(session_id=sid, started_at=start.isoformat(),
                        candidate=f"Sample learner {i%28+1:02}", candidate_id=f"S-{i%28+1:02}",
                        exam=("Quantitative reasoning", "Computer science", "Business analytics")[i%3],
                        session_duration_s=rng.randint(2200, 4500), raw_event_count=len(events),
                        average_webcam_fps=round(rng.uniform(12, 24), 2),
                        average_phone_latency_ms=rng.randint(88, 189),
                        calibration_counts={status:1}, calibration_attempts=[
                            dict(status=status, start_s=3, end_s=13, pause_s=10)],
                        timeline=events, observations=events, synthetic=True))
    return out
