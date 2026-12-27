
import streamlit as st

# Page configuration
st.set_page_config(
    page_title="ExamGuard AI",
    page_icon="🛡️",
    layout="wide"
)

# Main heading
st.title("🛡️ ExamGuard AI")
st.subheader("AI-Powered Online Exam Monitoring System")

st.divider()

# Sidebar
with st.sidebar:
    st.header("Exam Configuration")

    candidate_name = st.text_input("Candidate Name")
    exam_id = st.text_input("Exam ID")

    exam_duration = st.number_input(
        "Exam Duration (Minutes)",
        min_value=1,
        max_value=180,
        value=30
    )

    st.divider()

    st.header("Monitoring Features")
    st.write("Face Detection")
    st.write("Head Pose Detection")
    st.write("Eye Gaze Tracking")
    st.write("Multiple Face Detection")
    st.write("Warning Management")
    st.write("CSV Report Generation")

# Dashboard metrics
col1, col2, col3, col4 = st.columns(4)

col1.metric("Exam Time", "00:00")
col2.metric("Faces Detected", "0")
col3.metric("Total Warnings", "0")
col4.metric("Session Status", "Ready")

st.divider()

# Main dashboard
left, right = st.columns([2, 1])

with left:
    st.header("Live Camera Monitoring")

    st.info("Live camera integration is pending.")

    st.button(
        "Start Exam",
        type="primary",
        disabled=True
    )

    st.button("End Exam", disabled=True)

with right:
    st.header("Monitoring Status")

    st.write("Face Detection: Standby")
    st.write("Head Direction: Standby")
    st.write("Eye Gaze: Standby")
    st.write("Exam Status: Not Started")

    st.divider()

    st.header("Exam Report")
    st.info("Report will be available after integration.")

st.divider()

st.caption(
    "ExamGuard AI | Developed by Abhinay Singh"
)

st.caption(
    "Monitoring alerts require human review "
    "and do not establish cheating."
)
