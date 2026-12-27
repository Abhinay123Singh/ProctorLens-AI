# Third-party acknowledgements and licences

ProctorLens AI's original source code is licensed under **AGPL-3.0-only**. Third-party authors retain their respective copyrights. This repository installs upstream dependencies and retrieves the pinned upstream model files. It does not redistribute installed wheels or model binaries.

| Component | Upstream licence and attribution |
| --- | --- |
| Ultralytics YOLO11n, Ultralytics and Ultralytics THOP | AGPL-3.0, with an alternative commercial licence offered by Ultralytics. [YOLO11 model and citation](https://docs.ultralytics.com/models/yolo11), [source and licence](https://github.com/ultralytics/ultralytics) |
| Google MediaPipe Face Landmarker and Hand Landmarker | Apache-2.0, subject to model-specific and bundled notices. [MediaPipe licence](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE), [Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker), [Hand Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker), [upstream model-licence clarification](https://github.com/google-ai-edge/mediapipe/issues/6355) |
| PyTorch, torchvision | BSD-style licences and bundled third-party notices. [PyTorch](https://github.com/pytorch/pytorch/blob/main/LICENSE), [torchvision](https://github.com/pytorch/vision/blob/main/LICENSE) |
| OpenCV and its Python distributions | Apache-2.0 for OpenCV, with wheel-specific third-party notices including FFmpeg and Qt where bundled. [OpenCV](https://github.com/opencv/opencv/blob/4.x/LICENSE), [wheel notices](https://github.com/opencv/opencv-python/blob/4.x/LICENSE-3RD-PARTY.txt) |
| Streamlit and streamlit-webrtc | Apache-2.0 and MIT respectively. [Streamlit](https://github.com/streamlit/streamlit/blob/develop/LICENSE), [streamlit-webrtc](https://github.com/whitphx/streamlit-webrtc) |
| PyAV and aiortc | BSD-3-Clause. PyAV wheels contain FFmpeg, whose own licence and bundled codec notices apply. [PyAV](https://github.com/PyAV-Org/PyAV), [aiortc](https://github.com/aiortc/aiortc), [FFmpeg licensing](https://ffmpeg.org/legal.html) |
| NumPy and pandas | BSD-3-Clause and component notices. [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [pandas](https://github.com/pandas-dev/pandas/blob/main/LICENSE) |
| Plotly, PyMySQL, openpyxl, argon2-cffi, Pillow, ReportLab and tzdata | MIT, MIT, MIT, MIT, MIT-CMU, BSD-style and Apache-2.0 respectively. Refer to each installed distribution's licence and notices. [PyPI package metadata](https://pypi.org/) |

The exact model release URLs, byte lengths and SHA-256 checksums are documented in [the model manifest](cloud_models.py) and [Phase 14B](docs/phase14b.md). These pinned files remain unmodified. Upstream copyright statements, licence terms and any required notices must be retained with third-party components. If a future release redistributes native wheels, executables, codecs or models, review the actual bundled notices and corresponding source requirements for that distribution.

## Compatibility review

The installed dependency metadata was reviewed before licensing this project. The primary dependencies use permissive or AGPL-compatible licences. Ultralytics Platform and THOP use AGPL terms. The transitive metadata includes permissive licences, MPL-2.0 for certifi and bundled native-component notices. The independently installed packages retain their own terms. No incompatible licence was identified for the present source-only project release using upstream dependencies as supplied. This is a dependency licence review, rather than certification of future binary distributions or untested dependency versions.

See [Ultralytics' AGPL guidance](https://docs.ultralytics.com/help/contributing), [GNU licence compatibility guidance](https://www.gnu.org/licenses/license-list.html), and [AGPL-3.0 Section 13](https://spdx.org/licenses/AGPL-3.0-only.html).
