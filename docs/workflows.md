# Workflows

## End-to-end application workflow

```mermaid
flowchart LR
    Setup["Administrator initializes workspace"] --> Schedule["Staff schedules exam and selects candidates"]
    Schedule --> Access["Candidate signs in and chooses today's assignment"]
    Access --> Ready["Confirm readiness and choose photo consent"]
    Ready --> Launch["Monitor validates assignment and camera"]
    Launch --> Run["Calibrate, monitor, and measure the session"]
    Run --> Final["Finalize local session and optionally mirror MySQL"]
    Final --> Review["Authorized human review"]
    Review --> Download["Export the current authorized report"]
```

## Administrator workflow

```mermaid
flowchart TD
    Console["Interactive setup_admin.py on a new workspace"] --> SignIn["Sign in on loopback"]
    SignIn --> Manage["Manage institution and staff accounts"]
    SignIn --> Roster["Register, update, or archive candidates"]
    Manage --> Schedule["Schedule with an active examiner"]
    Roster --> Schedule
    Schedule --> Assign["Create assignments for selected candidates"]
    SignIn --> Review["Review authorized workspace sessions"]
```

Staff can also schedule within their roster. An examiner can schedule only with their own examiner identity.

## Candidate exam workflow

```mermaid
flowchart TD
    SignIn["Sign in and open My examinations"] --> Eligible{"Assigned today and unused?"}
    Eligible -- "No" --> Wait["Show assignment status"]
    Eligible -- "Yes" --> Consent["Read instructions and choose photo consent"]
    Consent --> Ready{"Camera ready and assignment still eligible?"}
    Ready -- "No" --> Retry["Exit without starting a run"]
    Ready -- "Yes" --> Run["Reserve local run and start active countdown"]
    Run --> Cal{"C accepted?"}
    Cal -- "Yes" --> Pause["Sample calibration and pause the active countdown"]
    Pause --> Run
    Cal -- "No" --> Monitor["Record eligible observations"]
    Monitor --> End{"Timeout, confirmed Q, or interruption?"}
    End -- "No" --> Run
    End -- "Yes" --> Save["Finalize and release resources"]
```

The monitor blocks calibration attempts while one is active or during its cooldown. The first **Q** arms exit. A subsequent press after the debounce interval and within five seconds confirms it.

## Examiner review workflow

```mermaid
flowchart TD
    SignIn["Examiner signs in"] --> Scope["Load sessions linked to assigned exams"]
    Scope --> Filter["Select session, then Pending or Reviewed"]
    Filter --> Inspect["Inspect timeline, confidence, context, and latest remarks"]
    Inspect --> Evidence{"Authorized evidence available?"}
    Evidence -- "Yes" --> Preview["Inspect adjusted preview or original"]
    Evidence -- "No" --> Decide["Record human decision and remarks"]
    Preview --> Decide
    Decide --> Audit["Append audit row with signed-in reviewer and timestamp"]
    Audit --> Export["Download report with current review information"]
```

Administrators can access workspace-wide reports. Changing a decision appends an audit row. The current episode view uses the latest recorded decision for that episode.

## Evidence capture and storage workflow

```mermaid
flowchart TD
    Event["Confirmed or sustained observation"] --> Consent{"Photo consent given?"}
    Consent -- "No" --> Record["Record observation"]
    Consent -- "Yes" --> Gate{"Eligible type, cooldown, and capacity?"}
    Gate -- "No" --> Record
    Gate -- "Yes" --> Write["Save JPEG from the associated frame"]
    Write --> Link["Attach relative reference and capture time"]
    Link --> Store["Persist session references"]
    Store --> Auth{"Reviewer scope, consent, and valid reference?"}
    Auth -- "Yes" --> View["Optional preview or original"]
    Auth -- "No" --> Unavailable["Evidence unavailable"]
```

The phone callback uses the submitted inference frame when the confirmation result returns. The dashboard generates its contrast-adjusted thumbnail from the stored original in memory.

## Report generation workflow

```mermaid
flowchart LR
    Child["Monitor finalization"] --> Raw["Raw summary JSON and review timeline CSV"]
    Raw --> Load["Load and normalize authorized records"]
    Audit[("SQLite review audit")] --> Load
    Mirror[("Optional MySQL records")] -. "Administrator view" .-> Load
    Load --> Model["Consent-aware session view and latest decisions"]
    Model --> PDF["PDF summary and audit"]
    Model --> XLSX["XLSX session, observations, reviews, analytics"]
    Model --> CSV["CSV with one row per episode"]
    Model --> JSON["JSON session view"]
    Images["Authorized selected PDF previews"] -.-> PDF
```

Presentation exports apply the configured timezone to aware values. The export CSV keeps the legacy session `started_at` field alongside separate session and event start fields. Read-only loading preserves naive legacy clock strings.
