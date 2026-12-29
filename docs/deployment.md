# Deploy and verify the synthetic browser trial

Use `cloud/app.py` for public deployments. The institutional dashboard is a separate loopback application. Its installation and account setup are in the [project README](../README.md).

## Streamlit Community Cloud

1. Publish the reviewed `feature/cloud-webcam` revision to the GitHub repository. Keep the stable branch and release separate.
2. Sign in as the Community Cloud app owner. Confirm the repository is `Abhinay123Singh/ProctorLens-AI`, branch is `feature/cloud-webcam`, and entry point is `cloud/app.py`. Select Python **3.12** for a new deployment. If changing an existing Python version requires a new instance, follow the platform's migration instructions and retain the current deployment until the replacement is verified.
3. Confirm that the build uses the requirements next to the entry point and the root `packages.txt`. The Debian list includes the EGL and GLES dependencies required by MediaPipe's CPU Tasks library. The app uses the platform's assigned listener and keeps CORS and XSRF protection enabled.
4. Verify sharing in the owner workspace and save the Turnix settings below. For a Git checkout, leave PL_SOURCE_REVISION unset. For an archive, set it to the full SHA represented by the archive.
5. Confirm **Sharing** is set to **This app is public and searchable**. Community Cloud redeploys when the branch is pushed. Use **Manage app → menu → Reboot app** if the instance still shows the prior revision after redeployment or has stale secrets. In a new tab, verify the full SHA in **Corresponding source revision** matches the published commit and the source link targets that SHA. Check **Manage app** logs if build or startup fails. [Streamlit app management](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)
6. Open the [application URL](https://proctorlens-ai.streamlit.app/) and `/_stcore/health` from a signed-out browser as well. If they redirect to Streamlit sign-in, recheck app access from the owner’s workspace. Run a browser trial to verify the media path.

### Turnix settings for live webcam apps

In **My apps → ⋮ → Settings → Secrets** for the [live webcam app](https://proctorlens-ai.streamlit.app/), add these top-level entries before any TOML tables.

```toml
PL_TURN_PROVIDER = "turnix"
TURNIX_API_TOKEN = "PASTE_YOUR_REAL_API_TOKEN_HERE"
```

Replace the placeholder in Streamlit and save. Remove the exhausted Metered `PL_WEBRTC_ICE_SERVERS` block and any unused `METERED_TURN_DOMAIN` and `METERED_TURN_CREDENTIAL_API_KEY` entries from this app. Selecting Turnix takes priority over a leftover static override. Static configurations remain supported when no provider is selected or when `PL_TURN_PROVIDER = "explicit"` is set, and a Turnix error stays on the selected provider.

The [fictional dashboard](https://proctorlens-ai-dashboard.streamlit.app/) uses `feature/fullstack-cloud-deployment` with `institution/app.py` and `PL_INSTITUTION_ENABLED = "0"` or unset. Its webcam links open the separate live trial and it needs no Turnix token. Set the same two configuration keys on a **restricted institutional host** only if it uses Turnix for assigned live exams. Use a separate project token there and retain the existing MySQL, TLS, authentication and institutional controls. Preserve unrelated settings such as model sampling and timezone.

The server requests 3,600-second credentials and validates the returned expiry and ICE entries. It keeps a lease in the current Streamlit session and sends the returned ICE servers and short-lived relay login to the peer. The browser negotiates normally using direct, STUN or TURN candidates. aiortc uses the first compatible TURN route for its side of the connection. The configured relay may carry both the input frames and the annotated return video. Established allocations can continue past credential expiry. A controlled retry closes the prior peer, reuses an eligible lease or renews it near expiry, and favors the alternate TCP/TLS route when available. [Turnix quickstart](https://turnix.io/docs/getting-started/quickstart) · [Credentials and expiry](https://turnix.io/docs/concepts/credentials)

The Turnix free plan currently includes 10 GB per monthly billing period across the organization's projects, with trial regions. When the included relay traffic runs out, new credential requests return HTTP 429. Direct media paths do not consume the relay allowance. Check Billing and Stats in Turnix for current usage. [Turnix free plan](https://turnix.io/) · [Usage limits](https://turnix.io/docs/concepts/usage-limits)

Optional integer settings are `PL_WEBRTC_WIDTH` (320–640), `PL_WEBRTC_HEIGHT` (240–480) and `PL_WEBRTC_FPS` (10–15). Defaults are 640×480 at 12 FPS ideal and 15 FPS maximum, with one input video track, one annotated output track and audio disabled. The pinned Streamlit WebRTC component has no supported per-session bitrate setting, so the browser and aiortc use adaptive encoding. Keep the defaults for detection acceptance. A lower-resolution or lower-FPS trial should be evaluated on the same consented scenarios before changing deployment defaults.

If the camera preview is blank, allow access in browser site settings and close other applications using the camera. If negotiation or the first frame stalls, use **Retry camera connection** when it appears, then **Start camera** after the replacement route is prepared. The Turnix retry reuses eligible credentials and requests up to 480 × 360 camera capture. A new trial also offers **Try alternate TCP/TLS camera relay**. **Check TURN relay from server** checks allocation from the application host without sending video. To verify actual media, run the hosted trial below and inspect selected ICE candidate types in `chrome://webrtc-internals` or `edge://webrtc-internals`. Keep candidate types, protocol, timing and outcome in the test record. [Phase 20 verification](phase20.md)

See [Community Cloud dependencies](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies), [app deployment](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), and [secrets management](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management).

## Linux and Windows smoke checks

Use a fresh CPython 3.12 environment on Debian x86-64. From the repository root:

```bash
sudo apt-get update
xargs -r sudo apt-get install -y --no-install-recommends < packages.txt
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r cloud/requirements.txt
python -m pip check
python -B -m cloud.smoke
python -m streamlit run cloud/app.py --server.address=127.0.0.1 --server.port=8501
```

The Cloud requirements reference Linux CPU wheels. For Windows, use the workstation environment described in the README. In PowerShell from the same directory:

```powershell
.\venv\Scripts\python.exe -m pip check
.\venv\Scripts\python.exe -B -m cloud.smoke
.\venv\Scripts\python.exe -m streamlit run cloud/app.py --server.address=127.0.0.1 --server.port=8501
```

The Windows smoke requires a CPU-only PyTorch installation. The smoke runs cold and warm trials in one process, validates all model artifacts, runs MediaPipe and YOLO on generated frames, and finalizes each in-memory report. It reports startup and YOLO sample times and Linux peak process RSS. Generated frames do not measure physical camera FPS or detection accuracy.

## Hugging Face Docker Space fallback

The root README configures a Docker Space on port **7860**. The image installs pinned Linux CPU wheels, runs as UID 1000, and keeps model downloads in a private writable temporary directory. The Docker context permits only an explicit set of public source files. Use the CPU hardware tier unless a different contractual or resource requirement justifies a change.

```bash
docker build --platform linux/amd64 -t proctorlens-ai .
docker run --rm --read-only --tmpfs /tmp:mode=1777 --tmpfs /home/app:mode=1777 proctorlens-ai python -B -m cloud.smoke
docker run --rm -p 127.0.0.1:7860:7860 -e PL_SOURCE_REVISION="$(git rev-parse HEAD)" proctorlens-ai
```

To publish to a Space after GitHub review and publication, create a Docker Space and set its `PL_SOURCE_REVISION` variable to the exact published GitHub commit. Set TURN credentials in Space **Secrets** if needed. Clone the Space into a separate empty directory, overlay a Git archive of the same reviewed revision, review and commit the changes in the Space checkout, then push to the Space's own remote.

```powershell
$revision = git rev-parse HEAD
$archive = Join-Path ([System.IO.Path]::GetTempPath()) "proctorlens-$revision.tar"
git archive --format=tar --output=$archive $revision
git clone "https://huggingface.co/spaces/<owner>/<space>" proctorlens-space
tar -xf $archive -C proctorlens-space
git -C proctorlens-space remote get-url origin
git -C proctorlens-space add --all
git -C proctorlens-space diff --cached --check
git -C proctorlens-space diff --cached --stat
git -C proctorlens-space commit -m "Deploy the reviewed ProctorLens synthetic trial"
git -C proctorlens-space push origin HEAD:main
```

Replace the placeholder URL with the Space's clone URL. The last command targets the Space repository only. Review the new Space build logs and run the same browser acceptance trial. See [Docker Spaces](https://huggingface.co/docs/hub/spaces-sdks-docker) and [Space configuration](https://huggingface.co/docs/hub/spaces-config-reference).

## Configuration and troubleshooting

| Setting or signal | What to do |
| --- | --- |
| `PL_SOURCE_REVISION` | Use the 40-character published GitHub SHA corresponding to the source used in the image or archive. Review the exact source link before enabling camera access. |
| `PL_WEBRTC_ICE_SERVERS` | Optional JSON array of ICE servers. Anything supplied in the ICE list is visible to browsers. Use short-lived credentials and approved STUN/TURN URLs. Omit this setting when using the supported Cloudflare provider path. |
| `CLOUDFLARE_TURN_KEY_ID`, `CLOUDFLARE_TURN_KEY_API_TOKEN` | Supply both through platform secrets to request short-lived TURN credentials. Inspect relay or quota errors in private logs. |
| `PL_CLOUD_PHONE_INTERVAL_SECONDS` | Optional 0.3–2.0 second sampling interval. Start at the default of 0.3. A larger value lowers YOLO load and can miss short phone appearances. |
| Native model loader error | Check the system packages and run `ldd -r` against the installed MediaPipe library. See the [native diagnostic command](phase14b.md#verification-and-local-smoke-commands). |
| Model preparation error | Check the host's outbound HTTPS access and writable temporary space. Corrupt artifacts fail verification. A restart creates a new private cache. |
| Browser preview never starts | Open the app directly over HTTPS, grant camera permission, and check that another tab is not using the device. If the reverse proxy rewrites the host and Streamlit rejects the WebSocket origin, set `STREAMLIT_BROWSER_SERVER_ADDRESS` to the public app hostname and preserve both CORS and XSRF protection. Test on a second network. STUN alone can fail across restrictive NAT or firewall rules. Use an authorized TURN relay where required. |
| Processing continues but the annotated preview stalls | When the preview is in view and the browser has a live video track, it tries to resume playback, then reattaches the existing stream once if needed. If **Resume preview** appears, select it to retry playback on the current WebRTC connection. The examination timer and observations continue. |
| Health succeeds while the trial fails | Read the app's sanitized startup traceback, confirm source revision and test the media path. HTTP health does not verify a camera track. |

### Hosted browser acceptance

1. Open the HTTPS app directly on a supported browser and confirm its source revision. Confirm **Start browser examination** is disabled before consent.
2. Consent, select a one-minute trial, grant browser camera access and confirm live preview. Calibrate, observe the paused countdown, and verify it resumes. Use controlled inputs to observe real face or phone observations. Treat observations as candidates for human review.
3. Stop manually. Confirm the camera and connection close, the JSON report downloads, and a second trial can start. Repeat and let the timer expire.
4. Repeat on desktop Chrome, desktop Edge, Chrome Incognito or Edge InPrivate while signed out, and another network such as a mobile hotspot. Use a physical webcam. Include a restrictive network and verify the selected candidate types.
5. Repeat with permission declined, deliberate camera disconnect, and tab closure. Confirm a later trial starts after the prior one releases its slot. Record browser, network, observed results, commit and deployment date. Keep the report synthetic and store no screenshots or frames from participants.
