if __name__ == "__main__":
    import streamlit as st
    import av
    import cv2

    from streamlit_webrtc import webrtc_streamer, WebRtcMode

    st.set_page_config(
        page_title="ExamGuard AI - Camera Test",
        page_icon="🛡️",
        layout="wide"
    )

    st.title("ExamGuard AI - Live Camera Test")

    st.info("Click START and allow camera permission.")


    def video_frame_callback(frame):

        image = frame.to_ndarray(format="bgr24")

        cv2.putText(
            image,
            "ExamGuard AI - Camera Active",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2
        )

        return av.VideoFrame.from_ndarray(
            image,
            format="bgr24"
        )


    webrtc_streamer(
        key="examguard-camera",
        mode=WebRtcMode.SENDRECV,
        video_frame_callback=video_frame_callback,
        media_stream_constraints={
            "video": True,
            "audio": False
        },
        async_processing=True
    )

