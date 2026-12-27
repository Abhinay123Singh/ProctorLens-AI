# System architecture

The local workstation starts at [`dashboard.py`](../dashboard.py). The dashboard serves one institution per workspace. Mode selection occurs before workspace data loads. The authenticated path requires local mode, a loopback bind, and a matching local browser origin. The demo builds synthetic sessions in memory.

## System components

```mermaid
flowchart TB
    Browser["Browser"] --> Dashboard["dashboard.py and dashboard_ui"]
    Dashboard --> Access{"Mode selection / local access checks"}
    Access -- "Demo" --> Demo["Synthetic fixtures and in-memory practice"]
    Access -- "Local sign-in" --> Portal["Portal and registry services"]
    Portal --> SQLite[("SQLite workspace")]
    Portal --> Reports["Report loader and latest review projection"]
    Portal --> Launch["Monitor launcher"]
    Launch --> Child["OpenCV monitor subprocess"]
    Host["Host webcam"] --> Child
    Access -- "Synthetic browser trial" --> RTC["WebRTC session adapter"]
    Browser --> RTC
    RTC --> Vision["Shared monitoring pipeline"]
    RTC --> Trial["Session-local synthetic report"]
    Child --> Vision
    Vision --> Analytics["Session analytics and episode aggregation"]
    Vision -- "Local consent only" --> Capture["Optional evidence writer"]
    Analytics -- "Local finalization" --> Raw["Review JSON and timeline CSV"]
    Analytics -- "Local finalization" --> SQLite
    Analytics -. "Local finalization" .-> Mirror[("Optional MySQL mirror")]
    Capture --> JPEG["Session JPEGs"]
    Raw --> Reports
    Mirror -. "Administrator read" .-> Reports
    JPEG --> Evidence["Authorized evidence resolver"]
    Portal --> Evidence
    Reports --> Export["PDF, XLSX, CSV, and JSON download"]
    Evidence -. "Opt-in PDF previews" .-> Export
```

| Layer | Responsibility |
| --- | --- |
| UI | `dashboard_ui/landing.py`, `accounts.py`, `overview.py`, and `sessions.py` present role-specific actions, metrics, reviews, and exports. |
| Access and scope | [`access.py`](../services/access.py) checks the local request. [`portal.py`](../services/portal.py) validates tickets, roles, and assignment scope. |
| Process boundary | [`monitor.py`](../services/monitor.py) launches the child without a shell, sends the request through stdin, and uses a local file lock to serialize camera access. The child revalidates the request. |
| Capture and analysis | [`monitoring_pipeline.py`](../monitoring_pipeline.py) owns session-local models, frame processing, calibration and analytics. [`video_processor.py`](../video_processor.py) decodes WebRTC frames and serializes access to the same pipeline for a synthetic trial. |
| Data boundary | The SQLite workspace owns identities and permissions. The raw reports hold measurements. Evidence resolution checks consent, authorization, and session references. The optional MySQL mirror uses a separate numeric ID. |
| Rendering | [`data_service.py`](../services/data_service.py) loads and normalizes records and folds the audit into the display model. [`report_service.py`](../services/report_service.py) builds downloads in memory. |

[`app.py`](../app.py) is an earlier Streamlit shell with placeholder camera controls. [`main.py`](../main.py) runs an early standalone face-count path. The active browser trial is selected by `PL_BROWSER=1` with `PL_LOCAL=0` and is isolated from institutional accounts, reports and evidence.

## Database entity relationships

Solid edges correspond to relationships declared in the SQLite schema. The review edges are logical string references. MySQL's tables are separate from SQLite. The adapter joins them by its numeric session ID, and a new mirrored local report stores its remote ID and server/schema identity.

```mermaid
erDiagram
    INSTITUTION ||--o{ ACCOUNTS : contains
    INSTITUTION ||--o{ ROSTER : contains
    INSTITUTION ||--o{ SCHEDULE : contains
    CANDIDATES o|--o| ACCOUNTS : links
    CANDIDATES ||--o| ROSTER : identifies
    ACCOUNTS o|--o{ ROSTER : owns
    ACCOUNTS ||--o{ TICKETS : authenticates
    ACCOUNTS ||--o{ SCHEDULE : examines
    SCHEDULE ||--|{ ASSIGNMENTS : groups
    ROSTER ||--o{ ASSIGNMENTS : receives
    ASSIGNMENTS ||--o| RUNS : starts
    EXAMS ||--o| RUNS : snapshots
    RUNS ||--o{ CAPTURES : references
    EXAMS o|..o{ REVIEWS : logical_session
    ACCOUNTS o|..o{ REVIEWS : logical_reviewer
    MYSQL_EXAM_SESSIONS ||..o{ MYSQL_EXAM_EVENTS : joins_by_session_id
```

`attempts` is intentionally independent so failed sign-ins can be counted before an account is resolved. Review episode IDs point into a report timeline. [Database reference](database.md)

## Local and cloud deployment

```mermaid
flowchart LR
    subgraph Workstation["Windows workstation"]
        LB["Local browser"] --> LD["Loopback Streamlit"]
        LD --> CV["DirectShow and OpenCV child"]
        W["Physical webcam"] --> CV
        LD --> Storage["Private SQLite, reports, and evidence"]
        CV --> Storage
        CV -.-> DB[("Optional MySQL")]
    end
    subgraph Demo["Hosted synthetic demo"]
        V["Remote visitor"] --> HTTPS["Hosting HTTPS endpoint"]
        HTTPS --> SD["Streamlit with PL_LOCAL=0"]
        SD --> Sample["Synthetic sessions in memory"]
    end
```

Cloud hosting can serve the synthetic demo. Phase 14A additionally implements the opt-in browser-camera trial on the shared computer vision pipeline. Its synthetic JSON is returned to the current Streamlit session in memory. Authenticated remote examination workflows and hosted validation are future work. See [Phase 14A](phase14a.md).

## Hosted institutional architecture

```mermaid
flowchart LR
    Public[Public visitor] --> Demo[cloud/app.py]
    User[Institutional user] --> Portal[institution/app.py]
    Operator[Local operator] --> Local[dashboard.py on loopback]
    Demo --> Browser[WebRTC video-only adapter]
    Portal --> Browser
    Local --> Desktop[Local OpenCV camera]
    Browser --> AI[Shared MediaPipe and YOLO11n pipeline]
    Desktop --> AI
    Portal --> Access[Argon2id and role checks]
    Access --> SQL[(Dedicated TLS MySQL schema)]
    Local --> SQLite[(Local SQLite and reports)]
    AI --> Results[Server-generated summary]
    Results --> SQL
    Results --> DemoJSON[Synthetic browser-session JSON]
    Results --> SQLite
```

`cloud/app.py` runs without institutional credentials or report storage. `institution/app.py` requires an explicit enable flag and verified database TLS. Each institution has its own application deployment, schema, and database identity. Do not attach multiple institutions to one schema or reuse the synthetic demo's hosting settings. The local dashboard continues using private filesystem reports and SQLite. Its optional MySQL mirror retains its own configuration and schema.

```mermaid
flowchart TD
    SignIn[Institution sign-in] --> Role{Server-side role}
    Role --> Admin[Administrator manages institution, staff and roster]
    Admin --> Examiner[Examiner receives candidate roster]
    Role --> Examiner
    Examiner --> Exam[Schedule and assign examination]
    Role --> Candidate[Candidate opens own assignment]
    Exam --> Candidate
    Candidate --> Consent[Consent and first camera frame]
    Consent --> Monitor[Calibration and AI observations]
    Monitor --> Complete[Server finalizes report once]
    Complete --> Review[Assigned examiner reviews and exports]
    Complete --> Admin
```

```mermaid
erDiagram
    INSTITUTION ||--o{ ACCOUNTS : owns
    INSTITUTION ||--o{ SCHEDULE : owns
    ACCOUNTS ||--o{ TICKETS : authenticates
    ACCOUNTS o|--o| CANDIDATES : identifies
    ACCOUNTS o|--o{ ROSTER : manages
    CANDIDATES ||--o| ROSTER : joins
    ACCOUNTS ||--o{ SCHEDULE : examines
    SCHEDULE ||--o{ ASSIGNMENTS : includes
    ROSTER ||--o{ ASSIGNMENTS : receives
    ASSIGNMENTS ||--o| RUNS : admits
    EXAMS ||--o| RUNS : snapshots
    RUNS ||--o| BROWSER_REPORTS : finalizes
    BROWSER_REPORTS ||--o{ REVIEWS : receives
```

The schema stores role accounts, short-lived hashed tickets, assignments, durable reports, review decisions and a separate administrative audit history. The report JSON column contains normalized review inputs, calibration, observation timing and monitoring metrics. The unique assignment and session keys, a locked write transaction, and a server-generated finalization grant prevent concurrent admission and report replacement. UTC dates govern eligibility. Filesystem evidence stays local.

### Browser and AI lifecycle

The shared browser adapter processes bounded video-only input and drops queued outdated frames. MediaPipe handles face and hand landmarks. The existing head, gaze and gesture logic and YOLO11n handle contextual observations. Calibration pauses the exam clock. The watchdog bounds negotiation and stops stalled media. One run per process can hold model resources, and transactional admission also protects assignments across processes. Human reviewers decide how to interpret the observations.
