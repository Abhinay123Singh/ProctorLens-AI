# Phase 12 release checks

## Fixes

| Area | Verified issue and change |
| --- | --- |
| Observations | A nested interval could subtract time from the measured union. Coverage now ignores already-covered time, while raw event IDs and the grouped episode count remain distinct. |
| Monitor | A late C key could start calibration after the active time expired. Expiry now takes priority. Closing the camera window finalizes the session. Camera and window resources close before pending inference work finishes. |
| Reviews | A submission could refer to a missing episode. The portal now verifies the session and observation before writing under the signed-in actor. Reviewers can reopen an episode, with both decisions retained. |
| Streamlit | Selection state now follows the chosen session across pages. Preview opt-in is scoped to the session. Audit timestamps use the display timezone and long text can wrap. |
| Exports | JSON was exposing the internal mirror mapping. The authorized report projection omits those fields and filters evidence references. PDF and workbook summaries report raw events and review episodes separately. CSV adds the same counters to each timeline row. Workbook text is sanitized before cells are constructed. |
| MySQL | A repeated mirror call could create a second remote session. The workstation now claims the local UUID in SQLite before sending its transaction. A prior or uncertain attempt is never automatically retried. |

## Controlled run

A read-only load matched the supplied reference without exposing candidate details.

| Measure | Observed |
| --- | ---: |
| Planned, active, calibration, and elapsed time | 180.000 s, 180.004 s, 10.037 s, 190.041 s |
| Raw events, unique episodes, merged records | 16, 15, 1 |
| Calibration, available evidence | Success, 12 |
| Raw event breakdown | 12 Phone Detected, 3 Frequent Finger Changes, 1 Head Deviation |
| MySQL mapping recorded by the local report | Session 13 |

The supplied MySQL observations were 13 sessions, 80 events, zero orphans, and 16 raw events for the latest session. The report-side mapping matched. This run could not independently authenticate to MySQL. The service was reachable and returned error 1045 to the read-only probe without credentials. The declared foreign key, live row counts and persisted live mapping remain unverified in this run. [MySQL validation and backup instructions](database.md#mysql-validation)

## Verification and release scope

- The [automated suite](testing.md#automated-suites) passed **89 tests, with zero failures or skips**. It uses temporary SQLite workspaces, camera mocks, and MySQL driver fixtures. It covers authorization, audit persistence after a new sign-in, repeat and interrupted calibration, timeout, cleanup, mirror rollback and duplicate suppression, missing evidence, and all four report formats. PDF tests verify pagination and consent-gated thumbnail embedding. Python syntax, dependency compatibility, and Git whitespace checks passed.
- Headless Chrome on loopback rendered the synthetic overview charts, review dropdown and form, Light and Dark themes, and the report preview. Existing hardware results are historical. No new physical camera or hosted deployment check was run.
- The audit checked the tracked tree and filenames across Git history for private database dumps, environment credentials, local runtime databases, generated reports, and evidence. The tracked image set consists of the existing synthetic screenshots. No private files matching those categories were identified. Phase 12 adds common compressed SQL and dump patterns to the ignore rules.
- Use the [Windows workstation commands](../README.md#windows-workstation) for the local portfolio release. Back up the private SQLite workspace, raw reports, and evidence as a set before upgrading. The [Linux synthetic demo](../README.md#linux-synthetic-demo) uses only dashboard dependencies. A hosted demonstration can use the same demo mode with HTTPS, a clean checkout, and no private data. Its external deployment remains unverified.
- For remote monitoring, the smallest next step is a browser camera capture component using the browser's permission prompt and an authenticated media path. Feed decoded frames to the existing analysis pipeline and keep consent, assignment scope, timing, interruption handling, and storage policies at the existing service boundary. Validate that path separately before a remote deployment.
