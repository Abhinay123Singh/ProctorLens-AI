# Phase 11 verification and storage inventory

Phase 11 keeps the existing Streamlit, SQLite and OpenCV workflow. The pre-edit source backup is under `backups/phase11_20261227_114704/`. The private `storage_inventory.csv` in that directory records individual file paths and byte sizes from the read-only inventory.

## Verification

- The original selected suite passed 74 tests before the changes. The updated selection passed 82 tests with zero failures or skips. It adds simulated No photos coverage, MySQL transaction and failure checks, a report and timestamp regression, and a phone tracking boundary test. The automated suites use temporary workspaces.
- The installed Python is 3.14.7 and Streamlit is 1.69.0. `python -m pip check` reported no broken requirements. Headless Chrome exercised the native Light, Dark and System selections and rendered the synthetic overview with its Plotly chart.
- The Windows MySQL84 service was running. A TCP connection to `127.0.0.1:3306` received MySQL error 1045 because the local account used for the connection check supplied no password. The application’s `PL_DB_USER` and `PL_DB_PASSWORD` were absent. Authentication, live schema access, writes and retrieval remain unverified. The transaction suite uses a simulated driver. Run the authenticated read-only check and the optional dedicated-schema rollback check in [the README](../README.md).
- The work used the previously reported hardware results as context. This phase simulated capture, camera failure and automatic timeout. One short local exam can cover physical camera readiness, C calibration, consent, and the OpenCV window controls. Use **No photos** unless image capture is specifically being checked with consent.
- The phone tracking review found a timing issue at the track-expiry boundary. The inference result now extends an existing observation using its frame time. The matching and confidence thresholds were left at their prior values. The review does not establish model accuracy.
- A read-only check of the recorded five-minute run found 300.00 s planned, 300.05 s active, 10.02 s in calibration and 310.07 s total elapsed.

## Changed files

| Files | Change |
| --- | --- |
| `database.py`, `verify_mysql.py` | Optional transactional MySQL mirror and read-only or rollback-only checks. |
| `test_combined_phone.py`, `phone_detection.py`, `session_analytics.py` | Camera cleanup and finalization, session UUIDs, frame-based phone timing and canonical timeline output. |
| `services/data_service.py`, `services/portal.py`, `services/report_service.py`, `services/report_time.py` | MySQL record isolation, evidence-consent enforcement, review audit projection, four duration measurements and explicit timestamps. |
| `.streamlit/config.toml`, `dashboard_ui/theme.py`, `dashboard_ui/workspace.py` | Restore the native appearance control and follow its live browser palette. |
| `dashboard_ui/sessions.py`, `dashboard_ui/overview.py`, `dashboard_ui/accounts.py` | Present review remarks, timing, monitor exit state and MySQL status in the existing workflow. |
| `test_phase7.py`, `test_phase9.py`, `test_phase11.py` | Exercise temporary report storage, consent, MySQL behavior, timestamp ordering and inference timing. |
| `.gitignore`, `.env.example`, `README.md`, `docs/phase11.md` | Document setup, deployment modes, private storage and verification. |

## Generated storage

| Category | Files | Bytes |
| --- | ---: | ---: |
| Exam reports, CSV | 26 | 8,949 |
| Phone observations, CSV | 11 | 13,593 |
| Review summaries, JSON | 11 | 139,578 |
| Review timelines, CSV | 11 | 30,417 |
| Unified timelines, CSV | 18 | 22,452 |
| Unified timeline, XLSX | 1 | 10,562 |
| Weak phone diagnostics, CSV | 11 | 17,931 |
| **Reports total** | **89** | **243,482** |
| Evidence JPEGs | 39 | 1,961,199 |
| Workspace SQLite database and empty camera lock | 2 | 98,304 |
| Prior backups | 52 | 289,479 |
| Phase 11 source backup before the inventory CSV | 19 | 153,479 |
| Model assets, MediaPipe and YOLO | 4 | 36,505,197 |

No PDFs, temporary partial files or logs were found in the inspected generated directories. Downloaded files outside the workspace are outside this inventory. The empty camera lock is used for process coordination.

Keep the raw review JSON and timeline, the workspace database, and any referenced evidence together. If space is needed, first review which old exam, phone and unified exports duplicate a retained review summary. Weak-phone CSVs can be archived separately after their evaluation work is complete. Validate any backup with a restore before retiring older copies. Dashboard sessions now write the canonical review JSON and timeline CSV, with a limited diagnostic CSV only when weak candidates were logged. The standalone monitor still produces its legacy exports. No existing files were deleted.

## GitHub readiness

The Phase 11 verification took place before Git metadata was available in that workspace. That work verified representative ignore rules in a temporary Git repository. In the current checkout, the active MySQL adapter and `.env.example` are tracked. Private databases, evidence, reports, local backups, secrets, virtual environments and downloadable models are ignored.

In a real checkout, use `git ls-files -ci --exclude-standard` to locate tracked files now covered by the ignore rules. Review history separately for past credential or data exposure. If credentials were published, revoke or rotate them and coordinate any history cleanup with the repository owner. Keep originals in the private workspace. Phase 11 did not publish the repository or deploy any data.
