# Database and storage design

SQLite is the source of truth for identity, scheduling, assignment scope, consent, and review. Canonical local JSON and CSV hold raw observations and grouped timeline episodes. Session JPEGs remain on disk. MySQL optionally mirrors a completed run and its observations.

The public synthetic trial keeps its downloadable JSON in Streamlit session memory. The restricted institutional application uses a separate TLS MySQL schema for accounts, assignments, reports and reviews.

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
| `assignment_cancellations` | One cancellation per assignment FK, with a UTC timestamp |
| `schedule_requests` | Unique request ID, input signature and schedule FK |
| `mysql_outbox` | One entry per session UUID, with destination, status, retry payload and confirmed receipt |
| `mysql_attempts` | Historical mirror claims and receipts retained for reconciliation |

The connection factory enables SQLite foreign keys. The application uses parameterized SQL and scoped transactions for accounts, assignments and reviews. See the [entity diagram](architecture.md#database-entity-relationships).

### Authentication and session management

The console setup creates the first administrator and schema. Local access is gated by loopback server configuration, request host and origin, and authenticated role. Passwords are hashed with Argon2id. Successful sign-in creates a cryptographically random token and SQLite stores its SHA-256 digest. Tickets expire after eight hours or 30 minutes idle. Authorized requests renew the idle window. Logout expires the ticket. The login path limits failures to five in a 15-minute window per address.

### Scheduling and review

An administrator or examiner schedules an exam and selects active candidates. An examiner operates within roster and assignment scope. Replaying the same request returns the existing schedule. Matching the candidate, title, subject, date and duration requires intentional retake confirmation. Staff can cancel or reschedule one unstarted assignment. At start, the monitor assigns a UUID and stores the exam snapshot and consent.

Raw observations in `reports/review_summary_<session>.json` retain event IDs, timing and any associated evidence. `reports/review_timeline_<session>.csv` stores grouped review episodes. `captures.reference` associates an eligible JPEG path with the run. The report loader projects the latest decision onto each timeline episode from the append-only review entries in application behavior. The log stores the signed-in reviewer and a UTC date, and retains earlier decisions. The files and database are writable by workstation users with filesystem access, so the audit is not a tamper-evident ledger.

## Optional MySQL mirror

| Table | Adapter contract |
| --- | --- |
| `exam_sessions` | Auto-increment PK `session_id`, plus `candidate_name`, `start_time`, `end_time`, `total_warnings`, `phone_observations`, `review_required` |
| `exam_events` | `session_id` joined to `exam_sessions`, plus `event_time`, `event_name`, `category`, `duration`, `confidence`, `source` |
| `proctorlens_mirror_sessions` | Local `session_uuid` primary key, unique numeric `legacy_session_id`, finalized `report` JSON and timestamp |

The tables must be InnoDB. One transaction claims the UUID, inserts the legacy rows, stores the finalized report and links the numeric session ID. A retry after an interrupted commit returns the original receipt. The JSON retains observation IDs, UTC timestamps, calibration, durations and timing metrics. The SQLite review trail supplies the latest review decisions to local exports.

### Install and recover

1. Stop workstation writers and take verified backups of MySQL, `.proctorlens/`, `reports/` and `evidence/`. Use a migration account and run `python verify_mysql.py --install-mirror-schema --confirm-schema examguard_db`. This creates only the UUID table and preserves the existing rows.
2. Set up a dedicated application account with the grants below. Set its password privately. For a remote mirror set `PL_DB_SSL_CA` and use the certificate’s hostname.

   ```sql
   GRANT SELECT, INSERT, UPDATE ON examguard_db.exam_sessions TO 'proctorlens_mirror'@'localhost';
   GRANT SELECT, INSERT ON examguard_db.exam_events TO 'proctorlens_mirror'@'localhost';
   GRANT SELECT, INSERT, UPDATE ON examguard_db.proctorlens_mirror_sessions TO 'proctorlens_mirror'@'localhost';
   ```

3. Set `PL_DB_HOST`, `PL_DB_PORT`, `PL_DB_NAME`, `PL_DB_USER` and `PL_DB_PASSWORD` in the shell that starts the loopback dashboard. The monitor inherits that process environment. The app does not load `.env` automatically. **Settings → Workstation MySQL mirror** or `python verify_mysql.py --retry-pending` retries queued work after connectivity or access is restored.
4. Use `python verify_mysql.py --backfill` for a read-only preview. After operator approval of the historical inserts, run `python verify_mysql.py --backfill --apply --confirm-schema examguard_db`. It accepts canonical UUID reports explicitly saved in local mode, and current-format reports that never reached the queue and match the configured destination. Resolve any unconfirmed legacy attempts independently.

The raw local JSON records the sync state at save time. The dashboard and new exports use the durable receipt. A matching UUID with different report content is a synchronization failure, and a malformed queued payload remains failed while other valid jobs can continue. Pending jobs are bound to their original host, port and schema. If rolling back the application version, keep the additive tables and keep the old mirror writer disabled until the pending UUIDs are reconciled.

### Verify a workstation backup

Set `$backupDirectory` to a new directory on private encrypted storage outside this repository. Close the local dashboard and OpenCV monitor before copying the workspace. Use the installed MySQL 8.4 client and a schema-scoped backup identity. The `-p` flag prompts privately for the password.

```powershell
New-Item -ItemType Directory -Path $backupDirectory
$mysqlDump = 'C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe'
$dumpFile = Join-Path $backupDirectory 'examguard_db.sql'
& $mysqlDump --single-transaction --no-tablespaces -h 127.0.0.1 -P 3306 -u '<backup-user>' -p "--result-file=$dumpFile" examguard_db
if ($LASTEXITCODE -ne 0) { throw 'MySQL backup failed' }
Copy-Item -LiteralPath .proctorlens/workspace.sqlite3 -Destination $backupDirectory
foreach ($privateFolder in @('reports', 'evidence')) {
    if (Test-Path -LiteralPath $privateFolder) {
        Copy-Item -LiteralPath $privateFolder -Destination $backupDirectory -Recurse
    }
}
Get-FileHash -LiteralPath $dumpFile, (Join-Path $backupDirectory 'workspace.sqlite3') -Algorithm SHA256
```

Verify the dump restores to a separate restricted schema and compare table counts. Check the copied SQLite file and confirm that completed reports and consented evidence open in the restored workspace before approving any historical import.

### MySQL validation

Set the endpoint, schema, user, and password in the process environment. For PowerShell, use an interactive credential prompt.

```powershell
$mysqlCredential = Get-Credential -Message 'MySQL application credentials'
$env:PL_DB_HOST = '127.0.0.1'
$env:PL_DB_PORT = '3306'
$env:PL_DB_NAME = 'examguard_db'
$env:PL_DB_USER = $mysqlCredential.UserName
$env:PL_DB_PASSWORD = $mysqlCredential.GetNetworkCredential().Password
.\venv\Scripts\python.exe verify_mysql.py
```

The default check reads schema metadata and verifies that required columns are accessible. Use only a dedicated pre-provisioned schema ending in `_test` for the optional synthetic transaction check.

Run `python verify_mysql.py --audit` with the normal read credentials to inspect the declared session foreign key, orphan count, and aggregate session-to-event mapping without changing data. The workstation adapter uses a UTC MySQL connection. Existing naive values retain their original representation in the dashboard.

```powershell
$env:PL_DB_NAME = 'examguard_test'
.\venv\Scripts\python.exe verify_mysql.py --rollback-check examguard_test
.\venv\Scripts\python.exe verify_mysql.py --sync-check examguard_test
```

The rollback check verifies that neither synthetic row remains. The sync check commits one new synthetic session with two observations to the test schema and verifies the counts after a lost receipt and concurrent retries.

After verification, open the workstation dashboard from the same PowerShell session with the application account for `examguard_db`. If the account used for `examguard_test` is different, repeat the private credential prompt with the workstation application credentials.

```powershell
$env:PL_DB_NAME = 'examguard_db'
$mysqlCredential = Get-Credential -Message 'Workstation MySQL application credentials'
$env:PL_DB_USER = $mysqlCredential.UserName
$env:PL_DB_PASSWORD = $mysqlCredential.GetNetworkCredential().Password
$env:PL_LOCAL = '1'
.\venv\Scripts\python.exe -m streamlit run dashboard.py --server.address 127.0.0.1
```

Complete a synthetic scheduled examination using the calibration control and inspect **Session detail** for its synchronization status. Use the following read-only SQL in MySQL Workbench to verify the matching UUID and observation count.

```sql
SELECT session_id, start_time, end_time FROM exam_sessions ORDER BY session_id DESC LIMIT 10;
SELECT session_id, event_time, event_name FROM exam_events WHERE session_id = 123 ORDER BY event_time;
SELECT (SELECT COUNT(*) FROM exam_sessions) AS sessions,
       (SELECT COUNT(*) FROM exam_events) AS events;
SELECT COUNT(*) AS orphan_events FROM exam_events e
LEFT JOIN exam_sessions s ON s.session_id = e.session_id WHERE s.session_id IS NULL;
SELECT m.session_uuid, m.legacy_session_id,
       JSON_LENGTH(m.report, '$.observations') AS expected_events,
       (SELECT COUNT(*) FROM exam_events e WHERE e.session_id = m.legacy_session_id) AS actual_events
FROM proctorlens_mirror_sessions m ORDER BY m.synced_at DESC LIMIT 10;
```

Replace `123` with a numeric session ID from the first query. [MySQL transaction reference](https://dev.mysql.com/doc/refman/8.4/en/innodb-autocommit-commit-rollback.html)

## Privacy and retention

Use account scope and explicit consent for data access. A **No photos** choice disables automatic evidence writes, and the portal checks stored consent before returning linked images. Evidence viewing restricts paths to the session directory and validates the JPEG. Keep reports, evidence, the SQLite file, backups, and MySQL credentials out of published artifacts.

Set `PL_EVIDENCE_RETENTION_DAYS` in the workstation process to restrict serving JPEGs by file modification time. A positive whole number sets the availability window and `0` disables JPEG access. Unset leaves access under the existing consent and authorization checks. When restoring files, preserve modification times if they govern evidence availability. The dashboard reports expired files as unavailable.

From the repository root, an operator can preview eligible captured files for a particular session with `python evidence_capture.py <session-id> --days 30`. Add `--delete` and type `DELETE` to remove the matching files after reviewing the list. The command handles application-generated evidence names. Set report, legacy image, export and backup retention through the institution’s operating policy. See [institutional database operations](database-operations.md) for restricted hosting and backups.
