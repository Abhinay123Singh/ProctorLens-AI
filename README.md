---
title: ProctorLens AI
sdk: docker
app_port: 7860
license: agpl-3.0
---

# ProctorLens AI

**Local computer vision for examination monitoring and human review.**

![Cloud Python](https://img.shields.io/badge/Cloud%20Python-3.12-3776AB)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B)
![OpenCV](https://img.shields.io/badge/OpenCV-vision-5C3EE8)
![MediaPipe](https://img.shields.io/badge/MediaPipe-landmarks-0097A7)
![YOLO11](https://img.shields.io/badge/YOLO11-phone%20detection-6935D3)
![SQLite](https://img.shields.io/badge/SQLite-workspace-003B57)

## Contents

[Overview](#overview) · [Architecture](#architecture) · [Setup and run](#setup-and-run) · [Reports and privacy](#reports-and-privacy) · [Verification and performance](#verification-and-performance) · [Screenshots](#screenshots) · [Deployment and roadmap](#deployment-and-roadmap) · [Author](#author)

## Overview

An examiner reviewing a recorded exam needs to know when a signal appeared, how long it lasted, and whether camera conditions made it unreliable. ProctorLens AI runs a host webcam monitor and turns its observations into a session timeline. An examiner can inspect the timing, model confidence, and any consented evidence, then record a review decision.

| Implemented capability | What it supports |
| --- | --- |
| Exam scheduling and role-scoped access | Administrators manage accounts and schedules. Examiners work with their assigned exams and sessions. Candidates see their own assignments. |
| Adaptive camera monitoring | Face count, horizontal head and gaze estimates, hand context, and phone observations. Candidate calibration personalizes head and gaze baselines for the current run. |
| Session timing and evidence | The countdown pauses during calibration. Session reports distinguish planned, active, paused, and elapsed time. Evidence capture is optional. |
| Human review and reporting | Timeline episodes, Pending and Reviewed views, timestamped decisions and remarks, and PDF, XLSX, CSV, and JSON downloads. |
| Synthetic demo | Explore in-memory sample reports in the dashboard or run a separate consented browser-camera trial. |

### Technology stack

| Technology | Purpose |
| --- | --- |
| Python, Streamlit, pandas, Plotly | Application services, interactive dashboard, tables, and charts |
| OpenCV, MediaPipe, NumPy | Webcam capture, frame processing, landmark inference, and geometry |
| Ultralytics YOLO11 | CPU inference for phone candidates, with bounded alternate views |
| SQLite and Argon2id | Local accounts, scheduling, audit records, and password hashing |
| MySQL and PyMySQL | Optional completed-session and observation mirror |
| Pillow, ReportLab, openpyxl | Evidence previews, PDF reports, and Excel workbooks |
| unittest and Streamlit AppTest | Logic, integration, and dashboard regression checks |

## Architecture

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

A candidate signs in and starts an assignment scheduled for today. Streamlit validates the assignment and passes a launch request to an OpenCV process on the same machine. Camera frames feed face and hand landmark models and a single YOLO worker. Geometry checks, smoothing, and temporal confirmation convert frame signals into observations. Finalization records session metadata and grouped episodes. The assigned examiner or an administrator can then review and export the authorized session.

### Browser monitoring pipeline

```mermaid
flowchart LR
    Consent["Synthetic trial and camera consent"] --> Video["Browser WebRTC video"]
    Video --> Frame["Newest frame and size check"]
    Frame --> Face["MediaPipe face and hand landmarks"]
    Frame --> Phone["One YOLO CPU inference job"]
    Face --> Calibration["Calibration and temporal observations"]
    Phone --> Calibration
    Calibration --> Review["Session-only JSON for human review"]
```

The cloud entry point uses synthetic identities. A process admits one browser trial at a time, and the synthetic report stays in its own Streamlit session. The institutional workspace is loopback-only and uses Argon2id, expiring login tickets and scoped report access. See the [security policy](SECURITY.md).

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
video_processor.py             Synthetic browser WebRTC adapter
personal_calibration.py        Head and gaze calibration
phone_detection.py             Asynchronous phone inference
review_engine.py               Episode aggregation and review priorities
session_analytics.py           Event timing, metrics, and raw exports
database.py, verify_mysql.py   Optional MySQL adapter and validation
setup_admin.py                 Local schema and administrator setup
test_*.py                      Automated suites and manual experiments
docs/                          Architecture, evidence, and project history
```

[Architecture](docs/architecture.md) · [Role and data workflows](docs/workflows.md) · [Computer vision pipeline](docs/ai-pipeline.md) · [Database reference](docs/database.md) · [Development history](docs/development-phases.md) · [Interview guide](docs/interview-guide.md)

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
| `PL_WEBRTC_ICE_SERVERS` | JSON list of ICE servers for remote WebRTC connections. Defaults to an empty list for local loopback. |
| `CLOUDFLARE_TURN_KEY_ID`, `CLOUDFLARE_TURN_KEY_API_TOKEN` | Optional server-side TURN provider credentials. Leave the explicit ICE list unset to use this integration. |
| `PL_TIMEZONE` | Display timezone, default `Asia/Kolkata`. |
| `PL_DB_HOST`, `PL_DB_PORT` | Optional MySQL endpoint, defaults `127.0.0.1` and `3306`. |
| `PL_DB_NAME` | Existing MySQL schema, default `examguard_db`. |
| `PL_DB_USER`, `PL_DB_PASSWORD` | Set both to enable the optional mirror. Supply them through the process environment. |

SQLite initializes through the administrator setup. For MySQL, provision the existing `exam_sessions` and `exam_events` schema separately and use a limited-privilege application account. Run `python verify_mysql.py` with credentials loaded to check the schema without writing rows. For the optional rollback check, point `PL_DB_NAME` at a dedicated existing test schema and run `python verify_mysql.py --rollback-check examguard_test`. See [database setup and validation](docs/database.md#mysql-validation).

## Reports and privacy

- SQLite stores workspace state and review decisions. Local JSON and CSV store session measurements and timelines. MySQL can mirror completed sessions and observations in a transaction.
- PDF summarizes the session and review audit. XLSX includes session, observations, reviews, and analytics sheets. CSV provides one row per timeline episode with distinct session and event timestamps. JSON exports the authorized session view.
- Passwords are hashed with Argon2id. The local workspace requires an authenticated loopback request and service-level role checks. Keep the workstation and its backups private.
- **No photos** still permits observations and prevents automatic capture. With consent, authorized reviewers can view eligible linked evidence and explicitly include adjusted previews in a PDF. Reports can contain personal information. Retention and deletion require a local operating policy.
- Movement, face absence, and model outputs can all have benign causes. Observations support human review and do not establish misconduct.

## Verification and performance

```bash
python -m pip install pytest==9.2.0
python -m pytest -q
python -m pip check
```

See the [Phase 12 release checks](docs/phase12.md) and [benchmark methodology](docs/testing.md). Automated camera and MySQL coverage uses simulated hardware and driver responses. A separate manual workstation run recorded **13.96 webcam FPS**, **99.30 ms mean phone inference latency**, and **zero recorded frame interruptions**. These are measurements from one run. Labeled model-accuracy results and an authenticated live MySQL recheck remain unverified.

### Turnix webcam deployment

The [live webcam app](https://proctorlens-ai.streamlit.app/) runs `cloud/app.py` from `feature/cloud-webcam`. The [fictional dashboard](https://proctorlens-ai-dashboard.streamlit.app/) links to the webcam app and needs no TURN token.

```toml
PL_TURN_PROVIDER = "turnix"
TURNIX_API_TOKEN = "PASTE_YOUR_REAL_API_TOKEN_HERE"
```

Save these two entries as top-level Streamlit Secrets on the live webcam app. Remove the exhausted Metered ICE override from that app. Streamlit sends only temporary ICE credentials to the browser. Direct and relayed WebRTC carry one camera track to the CPU monitoring pipeline and return one annotated track. The default capture is 640×480 at 12 FPS ideal, capped at 15 FPS, with audio disabled. Turnix advertises 10 GB of relay traffic per monthly billing period for the free plan and refuses new credentials when the allowance is exhausted. [Turnix free plan](https://turnix.io/) · [Deployment, verification and troubleshooting](docs/deployment.md#turnix-settings-for-live-webcam-apps)

Phase 18 passed 156 Python tests and 21 subtests on this branch. Generated-camera first-frame recovery passed in Chrome and Edge with mocked Turnix issuance. In four-second loopback samples on this branch, 640×480 delivered 11.7 annotated FPS and 218 kbps outbound and 401 kbps inbound video payload. At 480×360 with a 10 FPS target, the sample delivered 9.2 annotated FPS and used 177 kbps outbound and 390 kbps inbound. These samples measure local media performance. Detection accuracy under reduced capture settings and hosted physical-camera acceptance still require consented live tests.

## Screenshots

![ProctorLens AI landing page with illustrated examination review](docs/phase8/home.png)

[Desktop synthetic overview](docs/phase8/overview.png) · [Mobile synthetic overview](docs/phase8/mobile.png) · [Full gallery and pending views](docs/screenshots.md)

## Deployment and roadmap

| Mode | Current scope |
| --- | --- |
| Windows workstation | Local Chrome or another modern browser, a physical webcam on the host, and private persistent storage for the SQLite database, reports, and evidence. |
| Hosted dashboard demonstration | Use a clean source checkout and `requirements-dashboard.txt`. Set `PL_LOCAL=0` and run `python -m streamlit run dashboard.py --server.address 0.0.0.0 --server.port 8501` behind the host's HTTPS endpoint. Use synthetic data only. |
| Browser webcam trial | Phase 14A accepts browser video via WebRTC in an explicitly enabled synthetic workspace. See [Phase 14A](docs/phase14a.md). |
| Community Cloud synthetic browser trial | Phase 14B adds `cloud/app.py`, Linux CPU dependencies, pinned upstream model provisioning and TURN configuration. See [cloud deployment readiness](docs/phase14b.md) for setup, verification and remaining deployment requirements. |
| Hugging Face Docker fallback | Non-root Linux Python 3.12 image for the same synthetic entry point, with a health check on port 7860. See the [deployment runbook](docs/deployment.md). |
| Remote candidate monitoring | Requires authenticated browser session binding, durable storage, model provisioning, and hosted transport validation before use with institutional accounts. |

The next engineering priorities are hosted validation of the synthetic browser trial, authenticated remote examination design, a consented, labeled evaluation of phone and orientation observations, a live MySQL integration check on a dedicated schema, and a retention policy for evidence.

The configured [Streamlit Community Cloud URL](https://proctorlens-ai.streamlit.app/) still requires hosted acceptance checks. Use the [deployment runbook](docs/deployment.md) for Windows or Linux setup, platform secrets, model loader and WebRTC troubleshooting, and the [Phase 15 record](docs/phase15.md) for verification status and measurement scope.

## Author

**Abhinay Singh**

[GitHub profile](https://github.com/Abhinay123Singh) · [Project repository](https://github.com/Abhinay123Singh/ProctorLens-AI) · [LinkedIn](https://www.linkedin.com/in/abhinaysingh-juet)

## Licence and acknowledgements

ProctorLens AI's original project source is licensed under the GNU Affero General Public License, version 3 ([AGPL-3.0-only](LICENSE)). Copyright (c) 2026 Abhinay Singh and ProctorLens AI contributors. [Project notices](NOTICE) and [third-party acknowledgements](THIRD_PARTY_NOTICES.md) identify the upstream libraries and pretrained models, including Ultralytics YOLO11 and Google MediaPipe, which retain their own licence terms.

The [historical v1.0.0 source release](https://github.com/Abhinay123Singh/ProctorLens-AI/tree/8c6a5af13491658d8422a925740f0cac4513d452) and its earlier source revisions are covered by the explicit AGPL-3.0 licensing grant in [NOTICE](NOTICE), subject to the copyright holders' rights and existing third-party terms. The original release tag remains unchanged.

The hosted browser demonstration uses synthetic candidate identities and live, consented camera processing without saving images or recordings or accessing institutional records. It is educational portfolio software. Observations require human review, and labelled detection accuracy and hosted performance remain unverified. The cloud interface offers the corresponding source at the immutable deployed GitHub revision. See [Phase 14C](docs/phase14c.md) for release configuration.
