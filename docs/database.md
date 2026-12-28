# Database and storage design

SQLite is the source of truth for identity, scheduling, assignment scope, consent, and review. Canonical local JSON and CSV hold raw observations and grouped timeline episodes. Session JPEGs remain on disk. MySQL optionally mirrors a completed run and its observations.

The Phase 14A synthetic browser trial has no database or evidence access. Its report is retained in memory for the current Streamlit session and can be downloaded as JSON. Authenticated examination persistence remains on the local workstation.

## SQLite schema

The schema comes from [`services/registry.py`](../services/registry.py) and [`services/portal.py`](../services/portal.py). The file is `.proctorlens/workspace.sqlite3`.

| Table | Columns and keys |
| --- | --- |
| `institution` | `id` integer PK constrained to 1, `name` |
| `candidates` | `id` text PK, `profile` JSON text |
| `exams` | `session` text PK, `snapshot` JSON text |
| `accounts` | `email` PK, `digest`, `role`, `cid` unique FK to candidates, `org` FK to institution, `enabled` |
| `tickets` | `digest` PK, `email` FK to accounts, `expires`, `idle` |
| `attempts` | `email` PK, `since`, `failures` |
| `roster` | `cid` PK and FK to candidates, `owner` FK to accounts, `archived`, `org` FK to institution |
| `schedule` | `id` integer PK, `exam`, `subject`, `day`, `minutes`, `examiner` FK to accounts, `instructions`, `org` FK to institution |
| `assignments` | `id` integer PK, `exam_id` FK to schedule, `cid` FK to roster, unique pair `(exam_id, cid)` |
| `runs` | `session` PK and FK to exams, `assignment` unique FK to assignments, `started`, `completed`, `seconds`, `observations`, `calibration`, `consent` |
| `captures` | Composite PK `(session, reference)`, `session` FK to runs, `reference` relative path |
| `reviews` | `id` integer PK, `session`, `episode`, `state`, `remarks`, `reviewer`, `recorded_at`. The session, episode, and reviewer are logical references. |
| `mysql_attempts` | `session` text PK, `result` JSON receipt or null while the outcome is unconfirmed. Created on the first configured mirror attempt. |

The schema declares foreign keys. The connection factory does not explicitly enable SQLite foreign-key enforcement, so the application also relies on explicit checks and unique constraints. It uses parameterized SQL and scoped transactions for operations such as account and candidate email updates. See the [entity diagram](architecture.md#database-entity-relationships).

### Authentication and session management

The console setup creates the first administrator and schema. Local access is gated by loopback server configuration, request host and origin, and authenticated role. Passwords are hashed with Argon2id. Successful sign-in creates a cryptographically random token and SQLite stores its SHA-256 digest. Tickets expire after eight hours or 30 minutes idle. Authorized requests renew the idle window. Logout expires the ticket. The login path limits failures to five in a 15-minute window per address.

### Scheduling and review

An administrator or examiner schedules an exam and selects active candidates. An examiner schedules work under their own account and operates within roster and assignment scope. The dated assignment can start once. At start, the monitor assigns a UUID, stores the exam snapshot and consent, and records completion metadata after finalization.

Raw observations in `reports/review_summary_<session>.json` retain event IDs, timing and any associated evidence. `reports/review_timeline_<session>.csv` stores grouped review episodes. `captures.reference` associates an eligible JPEG path with the run. The report loader projects the latest decision onto each timeline episode from the append-only review entries in application behavior. The log stores the signed-in reviewer and a UTC date, and retains earlier decisions. The files and database are writable by workstation users with filesystem access, so the audit is not a tamper-evident ledger.

## Optional MySQL mirror

| Table | Adapter contract |
| --- | --- |
| `exam_sessions` | Auto-increment PK `session_id`, plus `candidate_name`, `start_time`, `end_time`, `total_warnings`, `phone_observations`, `review_required` |
| `exam_events` | `session_id` joined to `exam_sessions`, plus `event_time`, `event_name`, `category`, `duration`, `confidence`, `source` |

Both tables must be InnoDB. The repository supplies the adapter and schema checks. It does not supply authoritative MySQL DDL or assert an event-table PK or FK constraint that was not inspected live. The [adapter](../database.py) checks the expected schema, inserts the session and observations, updates completion, and commits as one transaction. The local report records `saved`, `failed`, or `local` and can be written when the mirror is unavailable. Dashboard lookups associate a confirmed mirror using the server/schema identity and MySQL ID, keeping ambiguous collisions separate.

Before upgrading an existing workstation, stop Streamlit and the camera monitor, then back up `.proctorlens/`, `reports/`, and `evidence/` together. Phase 12 creates the optional SQLite attempt table on demand and leaves existing records intact. There is no MySQL schema migration. A local claim survives process restarts and prevents submitting the same UUID twice from that workspace. If a connection fails or the outcome is ambiguous, keep the receipt and reconcile the live database before any manual intervention. The application does not automatically resend claimed sessions.

### MySQL validation

Set the endpoint, schema, user, and password in the process environment. For PowerShell, use an interactive credential prompt.

```powershell
$mysqlCredential = Get-Credential -Message 'MySQL application credentials'
$env:PL_DB_USER = $mysqlCredential.UserName
$env:PL_DB_PASSWORD = $mysqlCredential.GetNetworkCredential().Password
.\venv\Scripts\python.exe verify_mysql.py
```

The default check reads schema metadata and verifies that required columns are accessible. Use only a dedicated pre-provisioned schema ending in `_test` for the optional synthetic transaction check.

Run `python verify_mysql.py --audit` with the normal read credentials to inspect the declared session foreign key, orphan count, and aggregate session-to-event mapping without changing data. The workstation adapter uses a UTC MySQL connection. Existing naive values retain their original representation in the dashboard.

```powershell
$env:PL_DB_NAME = 'examguard_test'
.\venv\Scripts\python.exe verify_mysql.py --rollback-check examguard_test
```

The command reads back the synthetic session and observation, rolls back, and verifies that neither remains. The auto-increment counter may still advance. Phase 11's driver tests were simulated. The live server responded with MySQL 1045 when checked without credentials. Authenticated schema access, live writes, and live reads remain unverified.

## Privacy and retention

Use account scope and explicit consent for data access. A **No photos** choice disables automatic evidence writes, and the portal checks stored consent before returning linked images. Evidence viewing restricts paths to the session directory and validates the JPEG. Keep reports, evidence, the SQLite file, backups, and MySQL credentials out of published artifacts.

Set `PL_EVIDENCE_RETENTION_DAYS` in the workstation process to restrict serving JPEGs by file modification time. A positive whole number sets the availability window and `0` disables JPEG access. Unset leaves access under the existing consent and authorization checks. When restoring files, preserve modification times if they govern evidence availability. The dashboard reports expired files as unavailable.

From the repository root, an operator can preview eligible captured files for a particular session with `python evidence_capture.py <session-id> --days 30`. Add `--delete` and type `DELETE` to remove the matching files after reviewing the list. The command handles application-generated evidence names. Set report, legacy image, export and backup retention through the institution’s operating policy. See [institutional database operations](database-operations.md) for restricted hosting and backups.
