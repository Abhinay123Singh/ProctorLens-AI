# ProctorLens AI

ProctorLens AI (ExamGuard-AI) is a Windows workstation application for running scheduled examinations and reviewing webcam observations. When an examiner cannot watch every candidate continuously, the application records timestamped observations and optional evidence so a person can review the relevant context. The project aims to keep examination timing accurate, preserve review history and make evidence collection an explicit candidate choice.

## Roles and workflow

| Role | Workflow |
| --- | --- |
| Administrator | Sets up the institution, manages accounts and candidates, schedules exams and can review any session. |
| Examiner | Manages assigned work, reviews assigned sessions, records decisions and downloads reports. |
| Candidate | Signs in, opens an assignment scheduled for today, confirms readiness and chooses whether to allow photos. Starts the exam on the workstation. |

The webcam window shows the active countdown. Press **C** once and follow the calibration instructions. The countdown pauses during calibration and resumes when the attempt ends. The exam ends automatically at the time limit. To end early, press **Q**, release it, wait one second, then press **Q** again within five seconds.

In **Review center**, select a session and use the **Pending** or **Reviewed** filter. The observation shows its latest saved remarks and reviewer. Saving a changed decision adds a new audit entry. **Reports** generates PDF, XLSX, CSV and JSON downloads with the current review information. The original session files remain intact. The upper-right Streamlit menu offers Light, Dark and System appearance.

## Architecture

The dashboard uses Python, Streamlit, pandas and Plotly. OpenCV opens the host webcam and renders its window. MediaPipe supplies face and hand landmarks, and Ultralytics YOLO supplies phone observations. SQLite stores the local workspace, Argon2id hashes passwords, and PyMySQL provides the optional database mirror. ReportLab and openpyxl create in-memory PDF and XLSX downloads.

~~~mermaid
flowchart LR
    B[Browser] --> S[Streamlit dashboard]
    S --> L[(SQLite workspace)]
    S --> P[OpenCV monitor subprocess]
    W[Host webcam] --> P
    P --> L
    P --> R[Local JSON and timeline CSV]
    P --> E[Optional evidence JPEGs]
    P --> M[(Optional MySQL mirror)]
    R --> S
    E --> S
    M --> S
    S --> X[PDF, XLSX, CSV and JSON downloads]
~~~

~~~mermaid
flowchart TD
    A[Check webcam and authorize assignment] --> B[Read webcam frames]
    B --> C{Calibrating?}
    C -- Yes --> D[Pause active clock and sample landmarks]
    D --> B
    C -- No --> E[Track face, hands and possible phones]
    E --> F[Measure and group observations]
    F --> G{Photos permitted and capture eligible?}
    G -- Yes --> H[Save local evidence]
    G -- No --> I[Keep observation only]
    H --> J{Session ended?}
    I --> J
    J -- No --> B
    J -- Yes --> K[Finalize and make available for human review]
~~~

### Storage

- **SQLite** in `.proctorlens/workspace.sqlite3` owns accounts, candidate profiles, assignments, authenticated runs, consent, evidence links and reviews.
- **Local session files** in `reports/` hold the measurements, calibration attempts, raw observations and grouped review timeline. New runs use a local UUID. New raw timestamps use UTC. The dashboard and presentation exports convert aware values to `Asia/Kolkata` by default. Naive legacy values keep their recorded wall clock.
- **MySQL** optionally mirrors completed runs into the existing InnoDB `exam_sessions` and `exam_events` tables. MySQL generates its own numeric session key. It writes the session and observations in a single transaction. Local session detail records whether MySQL committed, was unavailable, or was disabled. SQLite remains the authority for access and review.
- Session detail and exports distinguish planned examination, active time, calibration pause and total elapsed time. Old reports without pause measurements show active time as unavailable. CSV carries `session_started_at` and `event_started_at` separately and retains the legacy `started_at` session field.

### Project layout

~~~text
dashboard.py                  Streamlit entry point
dashboard_ui/                 Dashboard pages and theme
services/                     Access, workspace, report and evidence services
test_combined_phone.py        OpenCV monitor entry point
database.py, verify_mysql.py  Optional MySQL adapter and validation command
setup_admin.py                Administrator setup and SQLite migration
models/                       Local MediaPipe model assets
test_phase*.py                Focused phase regression suites
reports/, evidence/           Private generated output
docs/phase11.md               Verification notes and storage inventory
~~~

## Install and run on Windows

Use the existing environment if it is already working. Phase 11 was checked with Python 3.14.7 and Streamlit 1.69.0.

**PowerShell**

~~~powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe setup_admin.py --migrate
.\venv\Scripts\python.exe setup_admin.py
$env:PL_LOCAL = '1'
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
~~~

**Git Bash**

~~~bash
python -m venv venv
source venv/Scripts/activate
python -m pip install -r requirements.txt
python setup_admin.py --migrate
python setup_admin.py
export PL_LOCAL=1
python -m streamlit run dashboard.py --server.address 127.0.0.1
~~~

Run the interactive administrator command once for a new workspace. For an existing workspace, use its existing administrator account. Open `http://127.0.0.1:8501` and keep the Streamlit process on the workstation that has the webcam. Obtain the MediaPipe `face_landmarker.task` and `hand_landmarker.task` models from their official model downloads and place them in `models/`. The configured phone model uses `yolo11n.pt` in the project root. Obtain approved local copies before running offline.

### Environment

`.env.example` documents settings. Set them in the process environment before starting Streamlit. The application does not load a dotenv file automatically.

| Variable | Value |
| --- | --- |
| `PL_LOCAL` | `1` for the authenticated loopback workstation, `0` for synthetic demo mode. |
| `PL_TIMEZONE` | IANA timezone for presentation, default `Asia/Kolkata`. |
| `PL_DB_HOST`, `PL_DB_PORT` | MySQL address and port, defaults `127.0.0.1` and `3306`. |
| `PL_DB_NAME` | Existing MySQL schema, default `examguard_db`. |
| `PL_DB_USER`, `PL_DB_PASSWORD` | Optional application database credentials. Supply both to enable the mirror. |

Use an existing limited-privilege MySQL account with SELECT, INSERT and UPDATE on the two application tables. Load its password from your secret store or enter it in a shell prompt. In PowerShell, for example:

~~~powershell
$mysqlCredential = Get-Credential -Message 'MySQL application credentials'
$env:PL_DB_USER = $mysqlCredential.UserName
$env:PL_DB_PASSWORD = $mysqlCredential.GetNetworkCredential().Password
.\venv\Scripts\python.exe verify_mysql.py
~~~

The default command checks connectivity and schema without writing any rows. For an existing dedicated test schema with the same table definitions, set `PL_DB_NAME` to that schema and run `python verify_mysql.py --rollback-check examguard_test`. It checks a synthetic session and observation then rolls back. MySQL can still advance its auto-increment counters. Run the write check only against the dedicated test schema. This project includes no MySQL schema reset or provisioning command.

## Testing and deployment

~~~bash
python -B -m unittest test_phase11 test_phase10 test_phase9 test_dashboard test_personal_calibration test_phase7 test_phone_v3 test_phone_v4 test_review_engine test_session_analytics
python -m pip check
~~~

The selected suite passed 82 tests with zero failures or skips. It uses temporary fixtures and simulated camera and MySQL paths. Several other `test_*.py` files are interactive hardware scripts. See [the Phase 11 verification record](docs/phase11.md) for live checks and remaining limitations.

| Deployment | Support |
| --- | --- |
| Local workstation | Use the commands above, a Windows desktop session, a local webcam and model files. Preserve `.proctorlens/`, `reports/` and `evidence/` on writable private storage. |
| Public dashboard demonstration | Publish a clean source copy with `requirements-dashboard.txt`, set `PL_LOCAL=0`, and run `python -m streamlit run dashboard.py --server.address 0.0.0.0 --server.port 8501` behind the hosting platform’s HTTPS endpoint. The demo uses synthetic in-memory records and needs no webcam, models, database or private data. |
| Remote candidate monitoring | Requires a separate browser camera integration, permission handling and end-to-end privacy and timing validation. The existing OpenCV path opens a camera on the Streamlit host. |

Keep reports, images, workspace databases and server credentials private. Back up local data before migrations and use filesystem permissions appropriate for the workstation. Choosing **No photos** still permits observations and prevents automatic photo capture. For sessions with consent, authorized reviewers can access linked originals and can explicitly include labeled previews in a PDF. Reports can contain candidate details and review remarks.

Tracking depends on lighting, framing, camera access and inference speed. Low-confidence phone matches need visual verification. Finger movement provides context and face absence indicates monitoring quality. AI observations support human assessment and never trigger automatic penalties.
