from collections import Counter
from statistics import mean
import plotly.graph_objects as go
import streamlit as st
from .components import cards, clock
from .sessions import filters, history
from .theme import intro
from services.report_time import local_clock

COLORS = ["#0E9B90","#4475DE","#9176D9","#E99B49","#4FAFC9","#7383A4"]


def chart(index, title, values, kind="bar", unit=""):
    with st.container(key=f'chart{index}'):
        st.subheader(title)
        if not values:
            st.caption("No measurements available for this chart.")
            return
        labels, counts = list(values), list(values.values())
        if kind == "line":
            trace = go.Scatter(x=labels,y=counts,mode="lines+markers",fill="tozeroy",
                               fillcolor="rgba(13,155,144,.09)",line=dict(color=COLORS[0],width=3),
                               hovertemplate="%{x}<br>%{y} sessions<extra></extra>")
        elif kind == "ring":
            trace = go.Pie(labels=labels,values=counts,hole=.67,sort=False,textinfo="none",
                           marker=dict(colors=COLORS),hovertemplate="%{label}: %{value}<extra></extra>")
        else:
            trace = go.Bar(x=counts,y=labels,orientation="h",marker_color=COLORS[1],
                           hovertemplate="%{y}: %{x}"+unit+"<extra></extra>")
        fig = go.Figure(trace)
        if kind=="line":
            fig.update_xaxes(type="category")
            fig.update_yaxes(tickformat="d",rangemode="tozero",dtick=1 if max(counts)<10 else None)
        fig.update_layout(height=250,margin=dict(t=12,b=14,l=8,r=10),bargap=.46,
                          plot_bgcolor="rgba(0,0,0,0)",paper_bgcolor="rgba(0,0,0,0)",
                          font=dict(size=12),legend=dict(orientation="h",x=.5,xanchor="center",y=-.05))
        if kind == "bar":
            fig.update_yaxes(autorange="reversed",automargin=True)
        st.plotly_chart(fig,key=title,width="stretch",config={"displayModeBar":False})


def render(records,profiles,demo, *, paginated=False, institutional=False):
    if institutional:
        st.subheader("Reports and analytics")
    else:
        intro("","Overview","Session activity, observations and monitoring quality.")
    if paginated:
        st.caption("Session counts, filters and charts reflect the selected report page.")
    exams = sorted({str(r["exam"]) for r in records if r.get("exam")})
    if exams:
        chosen = st.multiselect("Filter activity by exam",exams)
        if chosen:
            records = [r for r in records if r.get("exam") in chosen]
    records = filters(records, "activity")
    def numbers(key):
        return [s[key] for s in records if s.get(key) is not None]
    def avg(key):
        values = numbers(key)
        return round(mean(values),1) if values else None
    pending = sum(s["status"] in ("Pending review","Needs clarification","Technical issue") for s in records)
    people = len({s["candidate_id"] for s in records}) if demo else len(profiles)
    counts = numbers("raw_event_count")
    metrics = [("sessions", "Reports", len(records)), ("clock", "Requiring review", pending),
               ("review", "Reviewed", sum(record["status"] == "Reviewed" for record in records)),
               ("pulse", "Recorded observations", int(sum(counts)) if counts else None)]
    if not institutional:
        metrics.insert(0, ("users", "Sample candidates" if demo else "Registered candidates", people))
    cards(metrics)
    if not records:
        st.info("No reports match this view.")
        return
    events = [e for s in records for e in s["timeline"]]
    starts = [local_clock(s["started_at"]) for s in records if s.get("started_at")]
    starts = [stamp for stamp in starts if len(stamp) >= 10 and stamp[:4].isdigit()]
    dates = Counter(stamp[:10] for stamp in starts)
    if len(dates)==1:
        dates = Counter(stamp[11:13]+":00" if len(stamp)>=13
                        else "Hour unavailable" for stamp in starts)
    cal = Counter()
    for s in records:
        cal.update(s.get("calibration_counts") or {})
    left,right = st.columns([1.3,1])
    with left:
        chart(0,"Sessions over time",dict(sorted(dates.items())),"line")
    with right:
        chart(1,"Review status",Counter(s["status"] for s in records),"ring")
    evidence = numbers("evidence_count")
    cards([("image","Available images",0 if demo else sum(evidence) if evidence else None),
           ("clock","Mean total elapsed",clock(avg("session_duration_s"))),
           ("pulse","Mean webcam FPS",avg("average_webcam_fps")),
           ("chart","Mean inference time (ms)",avg("average_phone_latency_ms"))])
    st.caption("Averages use recorded session values. A dash means no measurement is available.")
    with st.expander("Observation analysis & calibration"):
        a,b = st.columns(2)
        with a:
            chart(6,"Observations by type",Counter(e["event"] for e in events),"ring")
            scores = [min(9,int(e["confidence"]*10)) for e in events if e["event"]=="Phone Detected" and e.get("confidence") is not None]
            chart(2,"Phone confidence", {f"{i*10}–{(i+1)*10}%":scores.count(i) for i in sorted(set(scores))})
            chart(3,"Review priorities", Counter(e["priority"] for e in events if e.get("priority")),"ring")
        with b:
            measured = [e for e in events if e.get("duration") is not None]
            chart(4,"Mean duration by type",{name:round(mean(e["duration"] for e in measured if e["event"]==name),2)
                                           for name in sorted({e["event"] for e in measured})},unit=" s")
            chart(5,"Calibration outcomes",cal,"ring")
    history(records,recent=True)
