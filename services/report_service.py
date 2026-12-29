"""Authorized in-memory exports. No candidate images are embedded."""
from io import BytesIO, StringIO
from xml.sax.saxutils import escape
import csv
import json
from collections import Counter
from .report_time import local_clock
from .data_service import DURATION_FIELDS, durations, normalize, review_counts
from .evidence_service import safe_id, valid_reference
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image


def display(value, unit=""):
    if value is None or value == "":
        return "Unavailable"
    if isinstance(value, float):
        value = f"{value:.2f}"
    return f"{value}{unit}"


def percent(value):
    return display(value * 100, "%") if value is not None else "Unavailable"


def csv_bytes(record):
    stream = StringIO()
    writer = csv.writer(stream)
    keys = ("session_id","id","time","start_s","event","duration","confidence","priority",
            "explanation","evidence","state","reviewer","remarks","recorded_at","frequency",
            "end_s","started_at","confirmed_at","ended_at","captured_at","evidence_status",
            "confirmation_processed_at")
    metadata = ("candidate_id","candidate","institution","exam","subject",
                "session_duration_s","minutes","calibration_status","status")
    counters = review_counts(record)
    session_fields = ("average_webcam_fps", "average_phone_latency_ms", "monitoring_pauses", "frame_gaps",
                      "frame_gap_s", "evidence_count", "automatic_evidence_consent")
    keys += metadata + ("session_started_at","event_started_at","planned_duration_s","active_duration_s","pause_s",
                        "mysql_status","end_reason",*counters,*session_fields,"calibration_attempts","audit_history",
                        "completed_at")
    timing = durations(record)
    writer.writerow(keys)
    for index, event in enumerate(record["timeline"] or [{}]):
        latest = next((a for a in reversed(record["audit"]) if a["episode"] == str(event.get("id"))),{})
        row = {**event, **{k:latest.get(k) for k in ("reviewer","remarks","recorded_at")},
               "session_id":record["session_id"], "evidence":" | ".join(export_refs(record, event))}
        row.update({k:record.get(k) for k in metadata})
        row.update({k:record.get(k) for k in session_fields})
        if index == 0:
            row.update(calibration_attempts=json.dumps(record.get("calibration_attempts") or [], ensure_ascii=False),
                       audit_history=json.dumps(record["audit"], ensure_ascii=False))
        row.update(counters)
        row.update(timing, started_at=record.get("started_at"),
                   session_started_at=local_clock(record.get("started_at")),
                   event_started_at=local_clock(event.get("started_at")),
                   mysql_status=record.get("mysql_status"), end_reason=record.get("end_reason"),
                   completed_at=local_clock(record.get("completed_at")))
        for key in ("confirmed_at","ended_at","captured_at","confirmation_processed_at","recorded_at"):
            row[key] = local_clock(row.get(key))
        if record.get("automatic_evidence_consent") is False:
            row.update(captured_at=None, evidence_status="Consent not granted")
        values = [row.get(k) for k in keys]
        writer.writerow(["'"+v if isinstance(v,str) and (v.startswith(("\t","\r","\n"))
                         or v.lstrip().startswith(("=","+","-","@"))) else v
                         for v in values])
    return stream.getvalue().encode("utf-8-sig")


def export_refs(record, event):
    if record.get("automatic_evidence_consent") is False:
        return []
    return [ref for ref in event.get("evidence", []) if valid_reference(record["session_id"],ref)]


def export_name(record):
    sid = record["session_id"]
    if not safe_id(sid):
        raise ValueError("Invalid report session identifier.")
    return f"ProctorLens_{sid}"


def json_view(record):
    fields = ("session_id", "candidate_id", "candidate", "institution", "exam", "subject", "exam_id", "assignment_id",
              "examiner", "day", "started_at", "completed_at",
              "status", "minutes", "end_reason", "calibration_status", "calibration_counts",
              "pause_s", "frame_gaps", "frame_gap_s", "average_webcam_fps", "average_phone_latency_ms",
              "incoming_frames", "incoming_fps", "dropped_input_frames", "average_frame_processing_ms",
              "mysql_status",
              "automatic_evidence_consent", "evidence_count", "monitoring_pauses", "notice")
    event_fields = ("id", "event_id", "event_ids", "event", "family", "time", "start_s", "end_s",
                    "duration", "confidence", "priority", "explanation", "frequency", "evidence_status",
                    "started_at", "confirmed_at", "ended_at", "confirmation_processed_at", "captured_at",
                    "state", "reviewer", "remarks", "recorded_at")
    report = {k: record[k] for k in fields if k in record}
    report.update(durations(record), **review_counts(record))
    refs = {ref for event in record["timeline"] for ref in export_refs(record,event)}
    report["evidence_references"] = sorted(refs)
    report["audit"] = [{k: a[k] for k in ("episode","reviewer","state","remarks","recorded_at")}
                       for a in record["audit"]]
    report["calibration_attempts"] = [
        {key: attempt[key] for key in ("status","reason","start_s","end_s","pause_s","started_at","ended_at")
         if key in attempt} for attempt in record.get("calibration_attempts") or [] if isinstance(attempt,dict)
    ]
    for key in ("timeline","observations"):
        report[key] = []
        for i, event in enumerate(record.get(key) or [], 1):
            if not isinstance(event, dict):
                continue
            normalized = normalize(event,i)
            row = {k: normalized[k] for k in event_fields if k in normalized}
            row["evidence"] = [ref for ref in export_refs(record,normalized) if ref in refs]
            if record.get("automatic_evidence_consent") is False:
                row.update(captured_at=None, evidence_status="Consent not granted")
            report[key].append(row)
    return report


def json_bytes(record):
    return json.dumps(json_view(record),ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")


def pdf(record, evidence_images=()):
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer,pagesize=A4,leftMargin=40,rightMargin=40,
                            topMargin=78,bottomMargin=60,title="ProctorLens AI | Session report")
    styles = getSampleStyleSheet()
    body = ParagraphStyle("content", parent=styles["BodyText"], textColor=colors.HexColor("#243850"),
                          fontSize=10,leading=15,spaceAfter=6)
    heading = ParagraphStyle("section", parent=styles["Heading2"], textColor=colors.HexColor("#00756D"))
    def p(text):
        return Paragraph(escape(str(text)),body)
    def page(canvas, document):
        canvas.setFillColorRGB(.05,.12,.22)
        canvas.rect(0,786,595,56,fill=1,stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold",16)
        canvas.drawString(40,806,"ProctorLens AI")
        canvas.setFont("Helvetica",10)
        canvas.drawRightString(555,806,"SESSION REVIEW   /   CONFIDENTIAL")
        canvas.setFillColorRGB(.2,.3,.4)
        canvas.drawString(40,30,"Human review required. Observations alone do not establish misconduct.")
        canvas.drawRightString(555,30,str(document.page))
    content = [Paragraph("Examination summary",heading)]
    details = []
    for label, key in (("Candidate ID","candidate_id"),("Session","session_id"),("Started","started_at"),
                       ("Completed","completed_at"),("Candidate","candidate"),
                       ("Institution","institution"),("Exam","exam"),("Subject","subject"),
                       ("Review status","status"),("MySQL mirror","mysql_status"),("Ended","end_reason"),
                       ("Webcam FPS","average_webcam_fps"),
                       ("Phone inference (ms)","average_phone_latency_ms"),
                       ("Monitoring pauses","monitoring_pauses"),("Frame gaps","frame_gaps"),
                       ("Frame gap duration (s)","frame_gap_s")):
        value = local_clock(record.get(key)) if key in ("started_at", "completed_at") else record.get(key)
        details.append([p(label),p(display(value))])
    if record.get("examiner"):
        details.append([p("Examiner"), p(display(record["examiner"]))])
    timing = durations(record)
    for key, value in review_counts(record).items():
        details.append([p(key.replace("_"," ").capitalize()),p(display(value))])
    details.extend([p(label), p(display(timing[key], " s"))] for label, key in DURATION_FIELDS)
    content.append(Table(details,colWidths=[135,368],splitInRow=1,style=[
        ("ROWBACKGROUNDS",(0,0),(-1,-1),[colors.white,colors.HexColor("#F1F5FA")]),
        ("VALIGN",(0,0),(-1,-1),"TOP")]))
    counts = record.get("calibration_counts")
    content.append(p("Calibration: " + display(record.get("calibration_status")) + (
        " (" + ", ".join(f"{k} {v}" for k,v in counts.items()) + ")" if counts else "")))
    types = Counter(e["event"] for e in record["timeline"])
    content.append(p("Observation breakdown: "+(", ".join(f"{event} ({count})"
                      for event,count in sorted(types.items())) or "No observations")))
    content.append(Paragraph("Observation timeline",heading))
    rows = [["Time / offset","Observation","Duration","Confidence","Review"]]
    for e in record["timeline"]:
        clock = local_clock(e.get("started_at")) or e.get("time")
        rows.append([p(x) for x in [f"{display(clock)} / {display(e.get('start_s'),' s')}",e["event"],
                                    display(e.get("duration")," s"),percent(e.get("confidence")),
                                    e["state"],"Consent not granted" if record.get("automatic_evidence_consent") is False
                                    else e.get("evidence_status") or "Unavailable"]])
    rows[0] = [p(label) for label in (*rows[0],"Evidence")]
    table = Table(rows,colWidths=[106,89,55,63,90,100],repeatRows=1,splitInRow=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#D9F3F0")),
                               ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#F1F5FA")]),
                               ("VALIGN",(0,0),(-1,-1),"TOP")]))
    content.append(table if len(rows)>1 else p("No timeline entries available."))
    for e in record["timeline"]:
        refs = export_refs(record, e)
        if refs:
            content.append(p(f"Episode {e['id']} evidence: "+", ".join(refs)))
    content.append(Paragraph("Reviewer audit trail",heading))
    for a in record["audit"]:
        content.extend([p(f"{local_clock(a['recorded_at'])} / Episode {a['episode']} / {a['reviewer']} / {a['state']}"),
                        p(a["remarks"]), Spacer(1,5)])
    if not record["audit"]:
        content.append(p("No review decisions recorded."))
    if evidence_images and not record.get("synthetic") and any(export_refs(record,e) for e in record["timeline"]):
        content.append(Paragraph("Authorized evidence previews",heading))
        for label, thumbnail in evidence_images:
            png = BytesIO()
            thumbnail.save(png,format="PNG")
            png.seek(0)
            content.extend([p(label+" · Contrast-adjusted preview"),
                            Image(png,width=220,height=135,kind="proportional"),Spacer(1,8)])
    doc.build(content,onFirstPage=page,onLaterPages=page)
    return buffer.getvalue()

def xlsx(record):
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book = Workbook()
    def append(ws, values):
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value,str) else value for value in values])
        for cell in ws[ws.max_row]:
            if isinstance(cell.value,str):
                cell.data_type = "s"

    sheet = book.active
    sheet.title = "Session"
    append(sheet,["ProctorLens AI","Session summary"])
    for key in ("candidate_id","candidate","institution","exam","subject","session_id","started_at",
                "calibration_status","status","evidence_count","mysql_status","end_reason",
                "average_webcam_fps","average_phone_latency_ms","monitoring_pauses","frame_gaps", "frame_gap_s",
                "completed_at"):
        value = local_clock(record.get(key)) if key in ("started_at", "completed_at") else record.get(key)
        append(sheet,[key.replace("_"," ").title(),value if value is not None else "Unavailable"])
    if record.get("examiner"):
        append(sheet, ["Examiner", record["examiner"]])
    for key, value in review_counts(record).items():
        append(sheet,[key.replace("_"," ").title(),value if value is not None else "Unavailable"])
    timing = durations(record)
    for label, key in DURATION_FIELDS:
        value = timing[key]
        append(sheet,[f"{label} (s)", value if value is not None else "Unavailable"])
    events = book.create_sheet("Observations")
    events.append(["ID","Local start time","Observation","Duration (s)","Confidence","Priority","Decision","Evidence",
                   "Start offset (s)","End offset (s)","Confirming frame","Capture","Evidence status",
                   "Confirmation processed","Event end","Reviewer","Remarks","Review recorded"])
    for e in record["timeline"]:
        duration = e.get("duration")
        append(events,[str(e["id"]),local_clock(e.get("started_at")) or e.get("time"),e["event"],
                       duration,e.get("confidence"),e.get("priority") or "Unrated",e["state"],
                       "\n".join(export_refs(record, e)),e.get("start_s"),e.get("end_s"),
                       local_clock(e.get("confirmed_at")),
                       None if record.get("automatic_evidence_consent") is False else local_clock(e.get("captured_at")),
                       "Consent not granted" if record.get("automatic_evidence_consent") is False else e.get("evidence_status"),
                       local_clock(e.get("confirmation_processed_at")),local_clock(e.get("ended_at")),
                       e.get("reviewer"),e.get("remarks"),local_clock(e.get("recorded_at"))])
        events.cell(events.max_row,4).number_format = "0.00"
        events.cell(events.max_row,5).number_format = "0.0%"
        cell = events.cell(events.max_row,6)
        color = {"high":"FFC9C2","medium":"FFE6A6","low":"C7EADD","earlier":"FFC9C2",
                 "verify":"FFE6A6","quality":"D9D2FF","context":"C7EADD"}.get(str(cell.value).lower(),"DFE7F0")
        cell.fill = PatternFill("solid",fgColor=color)
    audit = book.create_sheet("Reviews")
    audit.append(["Observation","Reviewer","Decision","Remarks","Recorded"])
    for a in record["audit"]:
        append(audit,[a[k] for k in ("episode","reviewer","state","remarks")]+[local_clock(a["recorded_at"])])
    analytics = book.create_sheet("Analytics")
    analytics.append(["Observation","Episodes"])
    for event,count in sorted(Counter(e["event"] for e in record["timeline"]).items()):
        append(analytics,[event,count])
    if analytics.max_row>1:
        chart = BarChart()
        chart.title = "Observation episodes"
        chart.add_data(Reference(analytics,min_col=2,min_row=1,max_row=analytics.max_row),titles_from_data=True)
        chart.set_categories(Reference(analytics,min_col=1,min_row=2,max_row=analytics.max_row))
        analytics.add_chart(chart,"D2")
    for status,count in sorted((record.get("calibration_counts") or {}).items()):
        append(analytics,["Calibration · "+status,count])
    for ws in book:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            width = 16
            for cell in col:
                width = max(width,len(str(cell.value))+4)
                cell.alignment = Alignment(vertical="top",wrap_text=True)
                if cell.row==1:
                    cell.font = Font(bold=True,color="FFFFFF")
                    cell.fill = PatternFill("solid",fgColor="096D69")
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(width,65)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
