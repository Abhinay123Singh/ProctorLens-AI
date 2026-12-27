if __name__ == "__main__":
    import streamlit as st

    from streamlit_webrtc import webrtc_streamer
    from streamlit_webrtc import WebRtcMode
    from video_processor import ExamVideoProcessor

    st.set_page_config(
        page_title="ExamGuard AI - Live Test",
        page_icon="🛡️",
        layout="wide"
    )

    st.title("🛡️ ExamGuard AI")
    st.subheader("Real-Time AI Monitoring Test")

    st.divider()

    # Divide screen into two columns
    left, right = st.columns([3, 2])

    with left:

        st.header("Live Camera")

        webrtc_streamer(
            key="examguard-ai-test",
            mode=WebRtcMode.SENDRECV,

            video_processor_factory=ExamVideoProcessor,

            media_stream_constraints={
                "video": {
                    "width": {"ideal": 640},
                    "height": {"ideal": 480},
                    "frameRate": {"ideal": 20}
                },
                "audio": False
            },

            async_processing=True
        )

    with right:

        st.header("Monitoring Features")

        st.write("🟢 Face Detection")
        st.write("🟢 Head Direction Detection")
        st.write("🟢 Eye Gaze Tracking")
        st.write("🟢 Multiple Face Detection")
        st.write("🟢 Warning Management")

        st.divider()

        st.header("Upcoming Features")

        st.write("Hand and Finger Tracking")
        st.write("Adaptive Calibration")
        st.write("Event Pattern Analysis")

    st.divider()

    st.caption(
        "Monitoring alerts require human review "
        "and do not establish cheating."
    )

    st.caption("Developed by Abhinay Singh")