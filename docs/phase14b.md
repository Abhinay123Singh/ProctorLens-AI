# Phase 14B — Browser improvements and Community Cloud readiness

The latest user-reported physical browser trial had 120.254 seconds of active examination time, successful 10.026-second calibration, six raw observations grouped into five episodes, two phone observations (81.27% and 89.96% model confidence), 4.1 seconds of measured phone observation coverage, 8.40 average webcam FPS and 197.83 ms mean phone inference latency. The application acknowledged WebRTC closure. These are results from one physical trial, without labelled ground truth.

## Detection and interface

The existing pipeline mirrors and resizes video to 640 × 480, uses the YOLO11n 416-pixel primary input and up to 640 pixels for a larger fallback, and admits one inference job at a time. Full-frame misses can trigger one alternate view every third sample. Previously, even a strong fallback-only detection waited for the next regular fallback. At the reported inference rate that delay may exceed a second. A movement, occlusion or changed visibility can prevent a second matching vote.

Browser trials now allow a single immediate retry on the next independent sample after a successful regular fallback, provided the primary full frame still has no strong match. Browser scheduling compares acquisition timestamps on the same monotonic clock rather than mixing acquisition and post-landmark-processing times. The primary detector, 0.15 candidate floor, 0.35 confirmation threshold, two strong spatially consistent votes in four samples, 1.2-second result freshness and 2.5-second track expiration are preserved. A new test checks that the retry confirms a fallback-only match on the next frame and subsequent matches do not duplicate the alert. Weak candidates do not trigger early retries. Calibration clears pending browser retry hints along with tracking state. Local mode retains its existing three-sample fallback cadence and scheduling behavior.

Head direction and no-face events already use the same face monitor in both paths. The new browser regression supplies sustained off-center landmarks and face absence, and verifies two separate report episodes at the existing three- and five-second thresholds. The camera must see a single reasonably sized face for usable orientation estimates. Phones that are small, edge-on, obscured, out of frame or poorly lit can still be missed. Resizing is unchanged pending labelled evidence for an alternative. The retry has a bounded inference cost, and its field accuracy and physical FPS have yet to be measured.

The browser interface now provides setup and calibration guidance before capture, preserves manual recalibration and its paused countdown, and displays raw observations separately from unique review episodes. Synthetic trials explain why evidence is disabled. Video remains live-only, audio is disabled, and reports remain in the current server session until downloaded or reset. Every observation requires human review.

## Exact Community Cloud configuration

The existing `dashboard.py` and its authenticated loopback configuration remain the workstation entry point. The new `cloud/app.py` entry point exposes only the synthetic browser trial, regardless of local-mode flags. It never opens institutional accounts, assignments, reports, evidence, or MySQL. It uses the project's existing theme and shared detection pipeline. Admin, Examiner, Candidate, examination management, Review Center, evidence and MySQL remain available through the original local workflow.

| Community Cloud field | Value |
| --- | --- |
| Repository | `Abhinay123Singh/ProctorLens-AI` |
| Branch | `feature/cloud-webcam`, after approval and push |
| Main file path | `cloud/app.py` |
| Advanced Python version | `3.12` |
| Python dependencies | `cloud/requirements.txt` |
| Linux system dependencies | Root `packages.txt` |
| Streamlit configuration | Root `.streamlit/config.toml` and overriding `cloud/.streamlit/config.toml` |
| Subdomain | Choose an available name in the deployment form |

The dedicated configuration binds the cloud app to `0.0.0.0` with CORS and XSRF protection enabled. The root configuration continues to bind the workstation to loopback. Community Cloud supports entry-point-specific configuration and dependencies. See the [file organization's documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization) and [dependency documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies).

The cloud requirements pin Streamlit-WebRTC, PyAV, MediaPipe, OpenCV and Ultralytics to the versions exercised on the workstation. They also pin the workstation's FlatBuffers, sounddevice, Ultralytics Platform and Ultralytics THOP versions. The Linux x86-64 CPython 3.12 PyTorch and torchvision wheels come from the official CPU index and have SHA-256 pins. The binary requirements and CPU smoke test passed on Debian 11.11 x86-64 with Python 3.12.16. A hosted camera trial still requires Community Cloud verification.

Ultralytics publishes a [headless package variant](https://docs.ultralytics.com/quickstart) but the installed MediaPipe version declares `opencv-contrib-python` and normal Ultralytics declares `opencv-python`. A headless-only wheel substitution would leave declared dependencies unsatisfied; mixing headless and GUI distributions would still need the GUI libraries. The compatible pinned OpenCV pair and Debian `libgl1`, `libglib2.0-0`, PortAudio and X11 support packages preserve both imports. Browser processing uses no OpenCV window APIs.

The cloud entry point caps numerical library threads at two, limits OpenCV and PyTorch threads to two at model initialization, disables YOLO automatic dependency installation and online checks, and retains the single active trial per process, one inference worker, newest-frame processing and 15 FPS/640 × 480 browser constraints. These bounds reduce resource pressure. They cannot guarantee that a free hosting instance will meet latency or memory requirements.

## Model provisioning and licensing

Cloud model preparation runs after consent, before camera startup. It downloads to a private, writable process cache and gives all three detectors explicit paths from that cache. The fixed manifest in `cloud_models.py` verifies size and SHA-256 before any detector loads a file. Temporary downloads are bounded and published atomically. If the GitHub asset fails, YOLO11n can use Ultralytics' pinned Hugging Face revision with the same size and hash checks. Asset status, runtime versions and detector readiness appear in the server logs. Failed startup releases the trial slot and logs the stage, exception type and traceback while omitting raw exception messages that might contain credentials. The browser displays a safe startup error or an active-trial message.

| Asset | Upstream release | SHA-256 |
| --- | --- | --- |
| Face Landmarker | [Google MediaPipe float16/1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| Hand Landmarker | [Google MediaPipe float16/1](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task) | `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1` |
| YOLO11n | [Ultralytics assets v8.3.0](https://github.com/ultralytics/assets/releases/tag/v8.3.0) | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` |

MediaPipe's maintainers describe the source and models as Apache-2.0 unless otherwise noted. Review the [model bundle terms](https://github.com/google-ai-edge/mediapipe/issues/6355), [Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) and [Hand Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker) documentation for accompanying component notices. Ultralytics publishes YOLO11 under AGPL-3.0 or an Enterprise license. Its guidance for hosted AGPL integrations requires corresponding project source to be offered under that license. At the end of Phase 14B no project LICENSE had been assigned. The owner selected AGPL-3.0 in [Phase 14C](phase14c.md). [YOLO11 licensing](https://docs.ultralytics.com/models/yolo11) · [Ultralytics source and license guidance](https://docs.ultralytics.com/help/contributing)

## STUN/TURN configuration

For Community Cloud, use a TURN provider where remote clients cannot connect through STUN alone. For Cloudflare Realtime TURN, enter the following root-level string secrets in **Advanced settings → Secrets**.

```toml
CLOUDFLARE_TURN_KEY_ID = "<TURN key ID>"
CLOUDFLARE_TURN_KEY_API_TOKEN = "<TURN API token>"
```

Leave `PL_WEBRTC_ICE_SERVERS` unset for this provider path. Streamlit exposes root-level secrets to the process environment. Streamlit-WebRTC retrieves short-lived relay credentials via its supported provider integration; the API key and token stay server-side. The provider integration may fall back to STUN if credentials cannot be retrieved. The no-frame watchdog finalizes failed connections and displays a shutdown acknowledgement or an unconfirmed-camera message. See [Streamlit secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management) and [Streamlit-WebRTC TURN guidance](https://github.com/whitphx/streamlit-webrtc).

Alternatively supply an explicit JSON string through the environment or root-level secret:

```toml
PL_WEBRTC_ICE_SERVERS = '[{"urls":"stun:stun.l.google.com:19302"},{"urls":"turns:relay.example.com:443","username":"<short-lived relay username>","credential":"<short-lived relay credential>"}]'
```

Explicit configuration takes precedence. The ICE list is delivered to browsers, so use only temporary, appropriately scoped TURN credentials, never a provider API token in the ICE list. Rotate them before expiration. The cloud default is public STUN; it does not guarantee remote connectivity. Loopback defaults to an empty list. No `PL_LOCAL`, `PL_BROWSER`, database credentials, or institutional secrets are required by the dedicated cloud entry point.

## Verification and local smoke commands

For a cold-cache check from the repository root in a fresh Linux x86-64 Python 3.12 environment with the system packages in `packages.txt` installed:

```bash
python -m pip install -r cloud/requirements.txt
python -m pip check
python -B -m cloud.smoke
```

The smoke command fetches and validates all three models, runs the browser pipeline on a generated frame with CPU inference, and finalizes a synthetic report in memory.

MediaPipe 1.4.0's Linux wheel links against EGL and OpenGL ES even when the landmarker uses the CPU delegate. Before installing the fix, face landmarker creation failed with `libEGL.so.1: cannot open shared object file: No such file or directory`, and `ldd` also reported `libGLESv2.so.2` missing. Debian's `libegl1` and `libgles2` supplied both libraries. After installing them, `ldd -r` reported no missing libraries or unresolved symbols and the cold-cache CPU smoke test passed. When diagnosing another native startup error, run this on the target Linux environment from the same Python environment as the app:

```bash
mp_lib="$(python -c 'from importlib.metadata import distribution; print(distribution("mediapipe").locate_file("mediapipe/tasks/c/libmediapipe.so"))')"
ldd -r "$mp_lib"
```

The server traceback preserves missing library names, ABI versions and undefined symbols when the Linux loader reports them. Application errors shown in the browser remain generic.

```powershell
.\venv\Scripts\python.exe -B -m unittest test_phase12 test_phase11 test_phase10 test_phase9 test_dashboard test_personal_calibration test_phase7 test_phone_v3 test_phone_v4 test_review_engine test_session_analytics test_browser_webcam test_phase14b
.\venv\Scripts\python.exe -m pip check
```

The final combined suite passed **113/113 tests**, including the preceding 102 tests and eleven focused Phase 14B tests, in 33.280 seconds. The existing Windows environment passed `pip check`. The local pinned model cache passed `python -m cloud_models`. A headless Chrome test against the dedicated cloud entry point on the Windows development machine used the generated camera and real AI models with the cloud CPU limits. Browser-initiated media termination ended the acquired camera track and closed its peer connection, and the synthetic JSON remained downloadable. No post-change physical phone-detection or hosted Linux camera test was run.

For a local check of the dedicated cloud entry point with the existing Windows development dependencies:

```powershell
$env:PL_WEBRTC_ICE_SERVERS = '[]'
.\venv\Scripts\python.exe -B -m streamlit run cloud/app.py --server.address 127.0.0.1 --server.port 8501
```

Open http://127.0.0.1:8501, select a duration, consent, start the examination and camera, calibrate, then stop or let the deadline expire. Check camera closure and the raw/unique counts. Run the original local institutional app using its established command.

## Git review and push after approval

Review the entire feature branch working tree, including prior Phase 14A changes. Stage only the intended source, configuration, tests and documentation.

```powershell
git status --short --branch
git diff --stat
git diff --check
git diff
git add -- .env.example README.md dashboard.py dashboard_ui/browser_monitor.py docs/ai-pipeline.md docs/architecture.md docs/database.md docs/phase14a.md docs/phase14b.md personal_calibration.py phone_detection.py requirements.txt test_combined_phone.py video_processor.py monitoring_pipeline.py cloud_models.py cloud/app.py cloud/requirements.txt cloud/.streamlit/config.toml packages.txt test_browser_lifecycle.cjs test_browser_webcam.py test_phase14b.py
git diff --cached --stat
git diff --cached --check
git diff --cached
git status --short --branch
git commit -m "Prepare synthetic browser monitoring for Community Cloud"
git push -u origin feature/cloud-webcam
```

At the end of Phase 14B the branch remained local and uncommitted. Phase 14C subsequently selected AGPL-3.0 and added the licence and source offer. See [Phase 14C](phase14c.md). Deployment still awaits approval, a real Linux Cloud build and remote STUN/TURN validation. Real institutional monitoring and durable remote evidence storage are outside this synthetic trial.
