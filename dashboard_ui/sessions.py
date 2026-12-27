import json
import pandas as pd
import streamlit as st
from .components import clock, cards, button
from .theme import intro, ROOT
from services.report_service import display, percent, pdf, csv_bytes
from services import registry, portal
from services.report_service import xlsx
from services.report_time import local_clock
from services.data_service import DURATION_FIELDS, durations


def event_time(event):
    clock = local_clock(event.get("started_at")) or event.get("time") or "Clock unavailable"
    elapsed = display(event.get("start_s"), " s")
    return f"{clock} · elapsed {elapsed}"


def history(records,recent=False):
    if not recent:
        intro("Review","Session history","Search by session, candidate or examination.")
    else:
        st.subheader("Recent sessions")
    a,b = st.columns([2,1])
    query = a.text_input("Search sessions",placeholder="Session ID, candidate or exam",key=f"search{recent}").strip().casefold()
    state = b.selectbox("Review status",["All statuses"]+sorted({s["status"] for s in records}), key=f"filter{recent}")
    found = [s for s in records if (state=="All statuses" or state==s["status"]) and
             query in " ".join(str(s.get(k,"")) for k in ("session_id","candidate","exam")).casefold()]
    if not found:
        st.info("No sessions match this view.")
        return
    if recent:
        found = found[:6]
    frame = pd.DataFrame([{"Session":s["session_id"],"Candidate":s.get("candidate"),"Exam":s.get("exam"),
                          "Started":local_clock(s.get("started_at")) or "—",
                          "Total elapsed":clock(s.get("session_duration_s")),"Observations":s.get("raw_event_count"),
                          "Evidence":s.get("evidence_count"),"Review":s["status"]} for s in found])
    selected = st.dataframe(frame.astype(object).where(frame.notna(),'—'),hide_index=True,width="stretch",on_select="rerun",
                            selection_mode="single-row",key=f"history{recent}")
    idx = next(iter(selected.selection.rows),0)
    sid = found[idx if idx < len(found) else 0]["session_id"]
    a,b = st.columns([2,1])
    a.caption("Select a row to change the session below.")
    with b:
        button(f"Open {sid}","Session detail","open_session",sid,True)


def choose(records):
    if not records:
        st.info("No session reports are available.")
        return None
    lookup = {s["session_id"]:s for s in records}
    ids = list(lookup)
    current = st.session_state.get("selected")
    sid = st.selectbox("Session",ids,index=ids.index(current) if current in ids else 0,
                       format_func=lambda k:" · ".join(str(x) for x in [k,lookup[k].get("candidate"),lookup[k].get("exam")] if x),
                       key="pick_"+st.session_state.page)
    st.session_state.selected = sid
    return lookup[sid]


def detail(s):
    intro("Session detail",s.get("exam") or "Examination session",local_clock(s.get("started_at")) or "Start time unavailable")
    timing = durations(s)
    cards([("clock",label,display(timing[key], " s")) for label, key in DURATION_FIELDS])
    cards([("pulse","Webcam FPS",display(s.get("average_webcam_fps"))),
           ("chart","Phone latency",display(s.get("average_phone_latency_ms")," ms")),
           ("review","Review status",s["status"])])
    storage = s.get("mysql_status")
    if storage == "failed":
        st.warning("MySQL sync could not be confirmed. The local report was saved.")
    elif storage == "saved":
        st.caption("MySQL mirror saved.")
    elif storage == "local":
        st.caption("Saved in local report mode.")
    if s.get("end_reason"):
        st.caption(f"Session ended · {s['end_reason']}")
    a,b,c = st.columns(3)
    for column,label,page in [(a,"Review items","Review center"),(b,"View evidence","Evidence gallery"),(c,"Session report","Reports")]:
        with column:
            button(label,page,"jump_"+page,s["session_id"])
    timeline,calibration,context = st.tabs(["Timeline","Calibration","Exam details"])
    with timeline:
        if not s["timeline"]:
            st.info("No timeline entries available.")
        for e in s["timeline"]:
            with st.container(border=True):
                st.subheader(e["event"])
                st.text(event_time(e))
                st.text(f"Duration {display(e.get('duration'),' s')}   /   Confidence {percent(e.get('confidence'))}   /   Priority {e.get('priority') or '—'}")
                st.text(e.get("explanation") or "Human review required.")
                if e["evidence"]:
                    st.text("Evidence: " + ", ".join(e["evidence"]))
    with calibration:
        if s.get("calibration_attempts"):
            st.dataframe(pd.DataFrame(s["calibration_attempts"]),hide_index=True,width="stretch")
        else:
            st.caption("No calibration attempts recorded.")
    with context:
        for key in ("candidate_id","candidate","institution","exam","subject","raw_event_count","automatic_evidence_consent"):
            st.text(f"{key.replace('_',' ').title()}   ·   {display(s.get(key))}")


def review(s,demo):
    intro("Human review","Review center","Inspect each observation in context. Only a person can determine the next step.")
    if not s["timeline"]:
        st.info("There are no review items in this session.")
        return
    pending = [e for e in s["timeline"] if e["state"]=="Pending review"]
    reviewed = [e for e in s["timeline"] if e["state"]!="Pending review"]
    st.progress(len(reviewed)/len(s["timeline"]),text=f"{len(s['timeline'])} review items · {len(reviewed)} reviewed · {len(pending)} pending")
    view = st.radio("Show observations",["All","Pending","Reviewed"],horizontal=True)
    options = {"All":s["timeline"],"Pending":pending,"Reviewed":reviewed}[view]
    e = st.selectbox("Observation",options,format_func=lambda x:f"{x['id']} · {x['event']} · {x['state']}")
    if e is None:
        st.info("No observations in this view.")
        if s["audit"]:
            st.dataframe(pd.DataFrame(s["audit"]),hide_index=True,width="stretch")
        return
    with st.container(border=True):
        st.text(e.get("explanation") or "Review this observation with its surrounding context.")
        st.text(f"{event_time(e)} · Duration {display(e.get('duration'),' s')} · Confidence {percent(e.get('confidence'))}")
        if e.get("remarks"):
            st.caption(f"Latest decision · {e['state']} · {e['reviewer']} · {local_clock(e['recorded_at'])}")
            st.text(e["remarks"])
        if e["evidence"]:
            if st.button("Inspect evidence",key="examine"):
                st.session_state.evidence_focus = (s["session_id"],e["id"])
                st.session_state.page = "Evidence gallery"
                st.rerun()
    if demo:
        st.caption("Practice decisions stay only in this demo session. Use synthetic remarks.")
    with st.form(f"review_{s['session_id']}_{e['id']}",clear_on_submit=True):
        state = st.selectbox("Decision",registry.STATES,index=registry.STATES.index(e["state"]))
        reviewer = "Demo reviewer" if demo else "Signed-in reviewer"
        remarks = st.text_area("Reviewer remarks",max_chars=2000)
        if st.form_submit_button("Record review",type="primary"):
            if not remarks.strip() or not reviewer.strip():
                st.error("Add reviewer details and a remark.")
            else:
                if demo:
                    from datetime import datetime, timezone
                    st.session_state.practice.append(dict(session=s["session_id"],episode=str(e["id"]),state=state,
                        reviewer=reviewer,remarks=remarks, recorded_at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
                else:
                    portal.review(ROOT,st.session_state.token,s["session_id"],e["id"],state,remarks)
                st.session_state.flash = "Review added to the audit trail."
                st.rerun()
    st.subheader("Session audit trail")
    if s["audit"]:
        st.dataframe(pd.DataFrame(s["audit"]),hide_index=True,width="stretch")
    else:
        st.caption("No decisions recorded yet.")


def downloads(s,demo):
    intro("Exports","Reports","Review report contents and download a local copy.")
    st.text(f"Session {s['session_id']}   ·   {s['status']}   ·   {len(s['timeline'])} timeline entries")
    if demo:
        st.info("Downloads are restricted to the local workspace. Explore the sample report below.")
    else:
        base = "ProctorLens_"+s["session_id"]
        previews = []
        if any(e["evidence"] for e in s["timeline"]) and st.checkbox(
                "Include up to 12 authorized evidence previews in the PDF"):
            for e,ref in [(e,ref) for e in s["timeline"] for ref in e["evidence"]][:12]:
                thumb = portal.evidence(ROOT,st.session_state.token,s,ref,True)
                if thumb is not None:
                    previews.append((f"Observation {e['id']} · {e['event']}",thumb))
        st.download_button("Excel workbook",xlsx(s),base+".xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        for column,label,ext,mime,content in zip(st.columns(3),("PDF report","CSV timeline","JSON session"),
                ("pdf","csv","json"),("application/pdf","text/csv","application/json"),
                (pdf(s,previews),csv_bytes(s),json.dumps(s,indent=2).encode())):
            column.download_button(label,content,base+"."+ext,mime,icon=":material/download:",width="stretch")
    st.caption("Human review is mandatory. No automatic misconduct decisions.")
    with st.expander("Session report preview",expanded=demo):
        st.json(s,expanded=1)


def gallery(s,demo):
    intro("Session files","Evidence gallery","Only images linked to this session are eligible for display.")
    if demo:
        st.info("The demo contains no webcam images. Review the synthetic timeline instead.")
        button("View sample timeline","Session detail","sample_detail",s["session_id"])
        return
    from functools import partial
    image = partial(portal.evidence,ROOT,st.session_state.token)
    if not s["timeline"]:
        st.info("No observations in this session.")
        return
    focus = st.session_state.pop("evidence_focus",None)
    index = next((i for i,e in enumerate(s["timeline"]) if focus==(s["session_id"],e["id"])),0)
    e = st.selectbox("Observation",s["timeline"],index=index,
                     format_func=lambda e:f"{e['id']} · {e['event']}")
    st.text(event_time(e))
    st.caption(f"Duration {display(e.get('duration'),' s')} · Confidence {percent(e.get('confidence'))}")
    st.info(e.get("evidence_status") or "Evidence status unavailable")
    cols = st.columns(2)
    for i,ref in enumerate(e["evidence"]):
        with cols[i%2], st.container(border=True):
            st.subheader(e["event"])
            st.text(f"{s['session_id']} · {e.get('time') or display(e.get('start_s'),' s')} · {display(e.get('duration'),' s')} · {percent(e.get('confidence'))}")
            thumb = image(s,ref,True)
            if thumb is not None:
                st.image(thumb,caption="Contrast-adjusted preview",width="stretch")
                if st.toggle("Show original",key=f"{s['session_id']}_{e['id']}_{ref}_{i}"):
                    original = image(s,ref)
                    if original:
                        st.image(original,caption="Original evidence",width="stretch")
            else:
                st.warning("Image unavailable or outside the permitted session folder.")
            st.text(e.get("explanation") or "Review required.")
