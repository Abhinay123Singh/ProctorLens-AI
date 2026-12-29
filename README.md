---
title: ProctorLens AI
sdk: docker
app_port: 7860
license: agpl-3.0
---

# ProctorLens AI

**Browser and desktop examination monitoring with human review.**

![Cloud Python](https://img.shields.io/badge/Cloud%20Python-3.12-3776AB)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B)
![OpenCV](https://img.shields.io/badge/OpenCV-vision-5C3EE8)
![MediaPipe](https://img.shields.io/badge/MediaPipe-landmarks-0097A7)
![YOLO11](https://img.shields.io/badge/YOLO11-phone%20detection-6935D3)
![SQLite](https://img.shields.io/badge/SQLite-workspace-003B57)

## Contents

[Overview](#overview) · [Architecture](#architecture) · [Setup and run](#setup-and-run) · [Reports and privacy](#reports-and-privacy) · [Verification and performance](#verification-and-performance) · [Screenshots](#screenshots) · [Deployment](#deployment) · [Troubleshooting](#troubleshooting) · [Author](#author)

## Overview

ProctorLens AI analyzes consented webcam input and turns observations into a session timeline. An examiner can inspect timing, model confidence, camera conditions and any authorized local evidence, then record a review decision. Institutions can run the desktop workspace or a restricted browser deployment with persistent MySQL.

The hosted [dashboard walkthrough](https://proctorlens-ai-dashboard.streamlit.app/) uses fictional records. The [standalone webcam trial](https://proctorlens-ai.streamlit.app/) processes consented video and offers its own downloadable JSON summary. Streamlit sharing controls access to both URLs.

Examiners need a way to find observations worth reviewing in a long session while keeping candidate identity, exam timing and consent attached to the report. The workspace preserves that context and records the examiner’s decision alongside the original timing.

| Implemented capability | What it supports |
| --- | --- |
| Exam scheduling and role-scoped access | Administrators manage accounts and schedules. Examiners work with their assigned exams and sessions. Candidates see their own assignments. |
| Adaptive camera monitoring | Face count, horizontal head and gaze estimates, hand and finger landmarks, gesture changes, and YOLO phone observations. Candidate calibration personalizes head and gaze baselines for the current run. |
| Session timing and evidence | The countdown pauses during calibration. Session reports distinguish planned, active, paused, and elapsed time. Evidence capture is optional. |
| Human review and reporting | Timeline episodes, Pending and Reviewed views, timestamped decisions and remarks, and PDF, XLSX, CSV, and JSON downloads. |
| Synthetic demo | Explore in-memory sample reports in the dashboard or run a separate consented browser-camera trial. |
| Institutional browser examinations | Candidates start their own scheduled assignments in the browser. Scoped reviewers see server-finalized reports, calibration and monitoring metrics in the institutional database. |

Phase 19 adds password confirmation for local candidate sign-up, administrator-assisted recovery, separate candidate readiness and history pages, role-based dashboard navigation and report filters. The institutional camera can resume the same assignment after a short interruption, and a candidate confirms before submitting it. [Phase 19 implementation and verification](docs/phase19.md)

### Technology stack

| Technology | Purpose |
| --- | --- |
| Python, Streamlit, pandas, Plotly | Application services, interactive dashboard, tables, and charts |
| OpenCV, MediaPipe, NumPy | Webcam capture, frame processing, landmark inference, and geometry |
| Ultralytics YOLO11 | CPU inference for phone candidates, with bounded alternate views |
| SQLite and Argon2id | Local accounts, scheduling, audit records, and password hashing |
| MySQL and PyMySQL | Verified TLS for the institutional database and an optional desktop mirror |
| streamlit-webrtc, aiortc, PyAV | Browser camera transport and video frame decoding |
| Pillow, ReportLab, openpyxl | Evidence previews, PDF reports, and Excel workbooks |
| unittest and Streamlit AppTest | Logic, integration, and dashboard regression checks |

## Architecture

The [architecture reference](docs/architecture.md#hosted-institutional-architecture) includes the institutional system, role workflow and database relationship diagrams. See the [AI pipeline](docs/ai-pipeline.md) for how camera frames become review episodes.

```mermaid
flowchart LR
    Browser["Browser"] --> UI["Streamlit dashboard"]
    UI --> Service["Authorization and workspace services"]
    Service --> DB[("SQLite workspace")]
    Service --> Monitor["OpenCV monitor subprocess"]
    Camera["Webcam attached to host"] --> Monitor
    Monitor --> DB
    Monitor --> Files["Local JSON, CSV, and optional JPEGs"]
    Monitor -.-> SQL[("Optional MySQL mirror")]
    Files --> Service
    SQL -.-> Service
    Service --> UI
```

A candidate signs in and starts an assignment scheduled for today. The desktop workspace launches OpenCV on the same workstation. The institutional workspace checks the signed-in candidate’s assignment again when the first decoded WebRTC frame arrives, then persists the completed report in MySQL. Both paths use face and hand landmark models and a single YOLO worker. The assigned examiner or an administrator can review and export the authorized report.

### Browser monitoring pipeline

```mermaid
flowchart LR
    Consent["Camera consent and permission"] --> Video["Browser WebRTC video"]
    Video --> Frame["Newest frame, size check and decode"]
    Assignment["Authorized institutional assignment"] --> Frame
    Frame --> Face["MediaPipe face and hand landmarks"]
    Frame --> Phone["One YOLO CPU inference job"]
    Face --> Calibration["Calibration and temporal observations"]
    Phone --> Calibration
    Calibration --> Trial["Synthetic report in session memory"]
    Calibration --> Database["Institutional report in TLS MySQL"]
    Database --> Review["Scoped examiner review and exports"]
```

The public demo uses synthetic identities. The restricted institutional entry point binds camera processing to a candidate ticket and a scheduled assignment, which it claims after a frame decodes. Both browser deployments process one examination per app process. The Windows workstation runs the desktop dashboard on loopback. Institutional and workstation accounts use Argon2id, expiring tickets and role-scoped data access. [Security policy](SECURITY.md)

### Institutional data relationships

```mermaid
erDiagram
    INSTITUTION ||--o{ ACCOUNTS : belongs_to
    INSTITUTION ||--o{ SCHEDULE : owns
    INSTITUTION ||--o{ ROSTER : owns
    CANDIDATES o|--o| ACCOUNTS : has_login
    CANDIDATES ||--o| ROSTER : has_entry
    ACCOUNTS o|--o{ ROSTER : registers
    ACCOUNTS ||--o{ TICKETS : authenticates
    ACCOUNTS ||--o{ SCHEDULE : examines
    ROSTER ||--o{ ASSIGNMENTS : receives
    SCHEDULE ||--o{ ASSIGNMENTS : includes
    ASSIGNMENTS ||--o| RUNS : starts
    EXAMS ||--o| RUNS : snapshots
    RUNS ||--o{ CAPTURES : references
    EXAMS ||..o{ REVIEWS : logical_session_link
```

See [the actual SQLite and optional MySQL schemas](docs/database.md) and the [examination and review walkthroughs](docs/workflows.md).

```text
dashboard.py, dashboard_ui/    Streamlit entry point and views
services/                      Access, persistence, and report services
test_combined_phone.py         Active OpenCV monitor entry point
monitoring_pipeline.py        Shared session analysis and calibration
video_processor.py             Synthetic and institutional browser WebRTC adapter
personal_calibration.py        Head and gaze calibration
phone_detection.py             Asynchronous phone inference
review_engine.py               Episode aggregation and review priorities
session_analytics.py           Event timing, metrics, and raw exports
database.py, verify_mysql.py   Optional MySQL adapter and validation
setup_admin.py                 Local schema and administrator setup
test_*.py                      Automated suites and manual experiments
docs/                          Architecture, evidence, and project history
```

[Architecture](docs/architecture.md) · [Role and data workflows](docs/workflows.md) · [Computer vision pipeline](docs/ai-pipeline.md) · [Database reference](docs/database.md) · [Development history](docs/development-phases.md) · [Interview guide](PROJECT_INTERVIEW_GUIDE.md)

### Examination lifecycle

```mermaid
flowchart LR
    Admin["Administrator creates accounts"] --> Assign["Examiner schedules eligible candidate"]
    Assign --> Consent["Candidate reads instructions and consents"]
    Consent --> Frame["Browser permission and first decoded frame"]
    Frame --> Active["Claim assignment and start timer"]
    Active --> Calibration["Optional calibration pauses timer"]
    Calibration --> Active
    Active --> Finish["Finish or record an interruption"]
    Finish --> Review["Authorized report, review and export"]
```

## Setup and run

Clone or open the project checkout and run commands from its root. The verified workstation used Python 3.14.7 and Streamlit 1.69.0. Full monitoring requires a Windows desktop session, a webcam, writable local storage, and the following model files.

- `models/face_landmarker.task` and `models/hand_landmarker.task` from the MediaPipe model distributions
- `yolo11n.pt` in the repository root from the Ultralytics model distribution. The benchmark also uses `yolo11s.pt`.

### Windows workstation

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe setup_admin.py --migrate
.\venv\Scripts\python.exe setup_admin.py
$env:PL_LOCAL = '1'
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Run the interactive administrator command only for a new workspace. It asks for the institution, administrator email, and a password. Existing workspaces can sign in with their existing administrator account. In Git Bash on Windows, activate the environment with `source venv/Scripts/activate`, use `python` in place of the explicit executable path, and set `export PL_LOCAL=1`.

Open `http://127.0.0.1:8501`. Create an examiner, add or register a candidate, and schedule an exam for today. Sign in as that candidate, confirm readiness, and select a photo consent option. In the OpenCV window, press **C** once and look at the center during the ten-second calibration. The exam ends at its active time limit. To end early, press **Q**, release it, wait one second, and press **Q** again within five seconds. Sign in as the assigned examiner or administrator to review the completed session.

### Linux synthetic demo

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dashboard.txt
PL_LOCAL=0 python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501` and choose **Explore Demo**. This is the Linux setup path for the synthetic dashboard. The authenticated monitor explicitly uses the Windows DirectShow backend. Linux webcam operation has not been verified.

### Environment and database setup

Set variables in the launching process. [The environment template](.env.example) lists settings and contains blank database credentials. The application does not load a dotenv file automatically.

| Variable | Meaning |
| --- | --- |
| `PL_LOCAL` | Set to `1` for authenticated loopback mode or `0` for the demo. |
| `PL_BROWSER` | Set to `1` with `PL_LOCAL=0` for the opt-in synthetic browser webcam trial. |
| `PL_WEBRTC_ICE_SERVERS` | Optional JSON list of STUN/TURN servers. Hosted entry points use STUN by default. Set `[]` for loopback testing. Use short-lived credentials in any explicit TURN entry because the browser receives this list. |
| `CLOUDFLARE_TURN_KEY_ID`, `CLOUDFLARE_TURN_KEY_API_TOKEN` | Server-side TURN provider secrets. Leave the explicit ICE list unset. |
| `PL_TURN_PROVIDER`, `TURNIX_API_TOKEN` | Select `turnix` and store the project token in server secrets for a live-camera app. |
| `PL_INSTITUTION_ENABLED`, `PL_INSTITUTION_DB_*` | Enable the separate workspace and set its verified-TLS MySQL connection. See the environment template for the database and CA settings. |
| `PL_EVIDENCE_RETENTION_DAYS` | Optional workstation limit on serving stored JPEGs, measured from each file’s modification time. Set `0` to disable serving JPEGs. |
| `PL_TIMEZONE` | Display timezone, default `Asia/Kolkata`. |
| `PL_DB_HOST`, `PL_DB_PORT` | Optional MySQL endpoint, defaults `127.0.0.1` and `3306`. |
| `PL_DB_NAME` | Existing MySQL schema, default `examguard_db`. |
| `PL_DB_USER`, `PL_DB_PASSWORD` | Set both to enable the optional mirror. Supply them through the process environment. |

SQLite initializes through administrator setup. To enable the optional MySQL mirror, use a limited-privilege account and install the additive UUID mapping table for the existing `exam_sessions` and `exam_events` schema. Run `python verify_mysql.py` to verify the selected schema without writing rows. The dashboard exposes the current sync receipt and a retry control. See [migration, recovery, and verification queries](docs/database.md#install-and-recover).

## Reports and privacy

- SQLite stores workspace state, pending MySQL synchronization and review decisions. Local JSON and CSV store session measurements and timelines. The optional MySQL mirror writes a completed report and its observations in one transaction keyed by the application session UUID.
- PDF summarizes the session and review audit. XLSX includes session, observations, reviews, and analytics sheets. CSV includes one row per timeline episode (or a session-only row when there are no observations), distinct timestamps, session metrics, and the audit history. JSON exports the authorized session view.
- Passwords are hashed with Argon2id. The local workspace requires an authenticated loopback request and service-level role checks. Keep the workstation and its backups private.
- **No photos** still permits desktop observations and prevents automatic image capture. With consent, authorized reviewers can view eligible linked evidence and explicitly include previews in a PDF. Use the evidence availability setting and the session-scoped cleanup command under the institution’s retention policy. [Evidence retention and privacy](docs/database.md#privacy-and-retention)
- Browser monitoring processes video live with audio disabled. The demo holds its synthetic summary in memory. The institutional workspace stores summaries and review decisions in MySQL. Both browser modes omit saved photographs and recordings. Set retention for database records, backups and downloaded reports before onboarding candidates.
- Movement, face absence, and model outputs can all have benign causes. Observations support human review and do not establish misconduct.

## Verification and performance

```bash
python -m pip install pytest==9.2.0
python -m pytest -q
python -m pip check
```

Phase 17 passed **166 tests and 4 subtests** on the Windows development checkout. Verified-TLS MySQL 8.4.9 tests used disposable schemas. Local generated-camera tests covered preview continuity through calibration and recovered failures. In a short processor-only sweep, one admitted session processed **11.87–12.06 FPS** and used **485–523 MiB** of sampled process memory. Extra simultaneous requests received a busy response. The strict dependency audit still reports Pillow CVE-2026-137940. Hosted physical-camera acceptance remains pending. [Phase 17 verification and performance](PHASE_17_FINAL_REPORT.md)

### Turnix webcam deployment

The [live webcam app](https://proctorlens-ai.streamlit.app/) runs `cloud/app.py` from `feature/cloud-webcam`. The [fictional dashboard](https://proctorlens-ai-dashboard.streamlit.app/) runs `institution/app.py` from `feature/fullstack-cloud-deployment` and links to the webcam app. The dashboard demo needs no TURN token. A separate restricted `institution/app.py` deployment can use Turnix for authenticated candidate exams.


```toml
PL_TURN_PROVIDER = "turnix"
TURNIX_API_TOKEN = "PASTE_YOUR_REAL_API_TOKEN_HERE"
```

Save these two entries as top-level Streamlit Secrets on the live webcam app. Remove the exhausted Metered ICE override from that app. Streamlit sends only the temporary ICE credentials to the browser. Direct and relayed WebRTC carry one camera track to the CPU monitoring pipeline and return one annotated track. The default capture is 640×480 at 12 FPS ideal, capped at 15 FPS, with audio disabled. Turnix advertises 10 GB of relay traffic per monthly billing period for the free plan and refuses new credentials when the allowance is exhausted. [Turnix free plan](https://turnix.io/) · [Deployment, verification and troubleshooting](docs/deployment.md#turnix-settings-for-live-webcam-apps)

Phase 18 passed 182 Python tests and 18 subtests on this branch, plus generated-camera first-frame recovery in Chrome and Edge with mocked Turnix issuance. On the public branch, a four-second loopback sample at 640×480 delivered 11.7 annotated FPS and used 218 kbps outbound and 401 kbps inbound video payload. At 480×360 with a 10 FPS target, the sample delivered 9.2 annotated FPS and used 177 kbps outbound and 390 kbps inbound. These samples measure local media performance. Detection accuracy under reduced capture settings and hosted physical-camera acceptance still require consented live tests.

### Phase 19 verification

The candidate can see the assigned exam, examiner, and instructions throughout camera setup and monitoring. The first decoded frame starts the examination, and calibration pauses the countdown. Candidate stop, timer expiry, and a request from the assigned examiner or an administrator all use the same camera shutdown and report-saving path. Reports retain the assignment, exam, candidate, examiner, and session identity for authorized review and export.

The restricted institutional deployment requires schema v3 and an acceptance test with a physical camera on the target host. See the Phase 19 report for verification against the two deployment branches, security findings, and the deployment checklist. [Phase 19 report](docs/phase19.md)

## Screenshots

![ProctorLens AI landing page with illustrated examination review](docs/phase8/home.png)

[Desktop synthetic overview](docs/phase8/overview.png) · [Mobile synthetic overview](docs/phase8/mobile.png) · [Full gallery and pending views](docs/screenshots.md)

## Deployment

| Mode | Current scope |
| --- | --- |
| Windows workstation | Local Chrome or another modern browser, a physical webcam on the host, and private persistent storage for the SQLite database, reports, and evidence. |
| Hosted dashboard demonstration | Use a clean source checkout and `requirements-dashboard.txt`. Set `PL_LOCAL=0` and run `python -m streamlit run dashboard.py --server.address 0.0.0.0 --server.port 8501` behind the host's HTTPS endpoint. Use synthetic data only. |
| Browser webcam trial | Phase 14A accepts browser video via WebRTC in an explicitly enabled synthetic workspace. See [Phase 14A](docs/phase14a.md). |
| Community Cloud synthetic browser trial | Phase 14B adds `cloud/app.py`, Linux CPU dependencies, pinned upstream model provisioning and TURN configuration. See [cloud deployment readiness](docs/phase14b.md) for setup, verification and remaining deployment requirements. |
| Hugging Face Docker fallback | Non-root Linux Python 3.12 image for the same synthetic entry point, with a health check on port 7860. See the [deployment runbook](docs/deployment.md). |
| Dashboard role walkthrough | The Community Cloud dashboard uses fictional data and session-only state for Admin, Examiner and Candidate workflows. [Dashboard demo](https://proctorlens-ai-dashboard.streamlit.app/) |
| Restricted institutional browser workspace | Separate `institution/app.py` entry point with TLS MySQL, console administrator bootstrap, browser monitoring and role-scoped reports. Use `Dockerfile.institution` on a private host that enables CORS and XSRF protection. [Deployment and migration](docs/deployment.md#restricted-institutional-deployment) |

On 2026-12-28 the configured demo URL and its health endpoint redirected anonymous requests to Streamlit sign-in. The deployment owner can confirm sharing, the entry point, and the running source revision. See the [deployment runbook](docs/deployment.md) and the [Phase 16 release report](PHASE_16_REPORT.md).

## Known limitations

- Multiple-person review signals count visible faces. Visibility, occlusion, camera angle, and lighting affect face, gaze, gesture, and phone observations. The shared YOLO pipeline reports the phone class. Detection accuracy requires a labeled evaluation.
- Browser monitoring admits one active or initializing examination per process. A process restart can leave an interrupted assignment for staff follow-up. Hosted latency and transport depend on the device, network and relay.
- Physical-camera acceptance on the hosted revision remains pending. Workstation and generated-video results are recorded separately in the [Phase 16 report](PHASE_16_REPORT.md).

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The public URL shows Streamlit sign-in | Ask the app owner to check sharing and confirm the public app uses `cloud/app.py`. Keep institutional sharing restricted. |
| The camera cannot start | Open the app in a top-level HTTPS tab. Allow camera access in site and operating-system settings, check the camera selection, and close competing camera apps. |
| Permission is granted and the preview waits | Try a second network. The operator can check relay credentials, TURN reachability and the app logs. |
| Model initialization fails | Check the Python environment, native packages, model downloads and writable temporary storage. |
| An institutional report is pending | Keep the examination page open and select **Retry saving report**. An administrator can check verified TLS and schema health. |

[Deployment troubleshooting and hosted acceptance](docs/deployment.md#configuration-and-troubleshooting)

## Remaining work before broader rollout

Hosted physical-camera acceptance, patched dependencies, and restricted institutional cloud storage are release gates. Further work would measure CPU and browser transport under realistic multi-user workloads and test observation quality against a consented labeled dataset. [Phase 17 acceptance](PHASE_17_FINAL_REPORT.md) · [Project interview guide](PROJECT_INTERVIEW_GUIDE.md)

## Author

**Abhinay Singh**

[GitHub profile](https://github.com/Abhinay123Singh) · [Project repository](https://github.com/Abhinay123Singh/ProctorLens-AI) · [LinkedIn](https://www.linkedin.com/in/abhinaysingh-juet)

## Licence and acknowledgements

ProctorLens AI's original project source is licensed under the GNU Affero General Public License, version 3 ([AGPL-3.0-only](LICENSE)). Copyright (c) 2026 Abhinay Singh and ProctorLens AI contributors. [Project notices](NOTICE) and [third-party acknowledgements](THIRD_PARTY_NOTICES.md) identify the upstream libraries and pretrained models, including Ultralytics YOLO11 and Google MediaPipe, which retain their own licence terms.

The [historical v1.0.0 source release](https://github.com/Abhinay123Singh/ProctorLens-AI/tree/8c6a5af13491658d8422a925740f0cac4513d452) and its earlier source revisions are covered by the explicit AGPL-3.0 licensing grant in [NOTICE](NOTICE), subject to the copyright holders' rights and existing third-party terms. The original release tag remains unchanged.

The hosted browser demonstration uses synthetic candidate identities and live, consented camera processing without saving images or recordings or accessing institutional records. It is educational portfolio software. Observations require human review, and labelled detection accuracy and hosted performance remain unverified. The cloud interface offers the corresponding source at the immutable deployed GitHub revision. See [Phase 14C](docs/phase14c.md) for release configuration.
