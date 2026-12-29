# Phase 19 · Dashboard, authentication and camera reliability

The dashboard walkthrough uses fictional records in the browser session. The standalone webcam trial offers its own JSON report. On the restricted institutional host, signing in as a candidate opens that candidate’s assignments. The first decoded WebRTC frame claims the selected assignment, and the saved report is available to its examiner and to administrators.

## Changes

| Area | Previous behavior | Phase 19 |
| --- | --- | --- |
| Sign-in and recovery | The workstation used sign-in and registration tabs. Password change and administrator-assisted recovery were available in the institutional workspace. | The workstation has a separate candidate sign-up page with password confirmation. Both workspaces support password change and administrator-assisted recovery. Sign-in returns one generic failure message, including when throttled. |
| Administrator and examiner workflows | Staff used common labels, and active examinations were managed under scheduling. | The institutional sidebar has labels for each role and a Monitoring sessions page for authorized end requests. Account disablement and password reset require confirmation. |
| Candidates | Assignment selection and history appeared on one screen. | Candidates can open their upcoming assignments, system check and history separately. The institutional system check shows browser camera permission status when available. Institutional monitoring shows elapsed time and requires confirmation to submit. |
| Reports and metrics | Session search and status filtering were primarily in history. | Institutional history, review queue, reports and analytics use search, review status and report-local date filters. The overview shows database-backed examination, candidate, examiner and session counts. Report search, filters and analytics apply to the selected page when reports are paginated. |
| Camera playback | The webcam branch could restart playback when decoded video stalled. The institutional branch lacked that correction. | Both branches use the same bounded playback recovery and expose a manual **Resume preview** action if playback remains paused. |
| Camera connection | An institutional disconnect could immediately finalize a valid examination. | Institutional monitoring keeps the existing assignment and timer through a short frame interruption. A controlled Turnix retry uses a fresh lease and a smaller maximum capture size. |

## Camera lifecycle

The camera is requested after consent through the WebRTC control. Audio stays disabled. The first decoded frame starts the timer. Calibration pauses the examination countdown, and an interrupted calibration ends when camera frames stop. A local playback stall is handled on the existing media element and peer. If the peer itself disconnects, a candidate may reconnect before the deadline. The first-frame timeout is 45 seconds, the ordinary frame-stall limit is 10 seconds, and a disconnected peer can recover within 20 seconds of the last frame. One controlled Turnix replacement allows up to 25 seconds from the retry request, subject to the exam deadline. A replacement peer starts only after the old one releases its tracks. The initial capture target is 640 × 480, and the retry requests up to 480 × 360 while keeping the detector pipeline and audio policy. The same server-side assignment produces one report.

## Security review

- **Identity and access.** Candidate self-registration is restricted to the private workstation. In the institutional workspace, authorized staff provision candidates and administrators provision staff. Service queries scope assignment and report access to the signed-in candidate or examiner, and check the assigned examiner’s current role before and during institutional monitoring. Browser reports persist with server-owned metadata and a one-time assignment claim. Administrator setup stays operator-only and repeat runs leave existing credentials intact. Argon2id, a 30-minute idle limit, an eight-hour absolute ticket lifetime and ticket revocation remain in effect. [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
- **Injection and private data.** The reviewed database operations bind user values as parameters. Reports apply CSV formula escaping and force XLSX strings to text. Report text is escaped for PDF output, and the workstation evidence service constrains JPEG paths and checks record access and consent. The institutional workspace stores observations and review decisions. The standalone webcam keeps the summary in memory and discards media after processing.
- **Hosting.** The institutional web process requires verified TLS MySQL, CORS and XSRF protection. The dashboard and webcam trial exchange neither credentials nor assignment IDs. Turnix API tokens are read on the server, and browsers receive the temporary ICE credentials needed to connect. Gitleaks reported zero leaks in the scanned Git history and working changes.
- **Dependency finding.** pip-audit reported Pillow 13.0.0, CVE-2026-137940. The upstream advisory rates it **Low** and lists 13.1.0 as the fixed version. PyPI offered 13.0.0 as the latest release during verification. The reviewed app paths accept webcam frames and authorized JPEG evidence, and they do not invoke the affected TIFF/ImageMath workflow. The strict dependency audit remains enabled. [Pillow advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9) · [PyPI releases](https://pypi.org/project/pillow/#history)
- **Operational limits.** The shared login bucket for unknown identities and per-account cutoff bound password verification work. A sustained stream of failed attempts can still delay legitimate sign-in. Browser monitoring is limited to one active or initializing exam per application process. A workspace administrator should verify real device behavior and host access controls before an institutional rollout.

## Verification

| Check | Result |
| --- | --- |
| Fullstack Python suite | 185 passed and 18 subtests passed. Added coverage for local candidate sign-up, duplicate accounts, generic login failure, logout, navigation, role isolation and time-zone-aware filters. |
| Webcam Python suite | 156 passed and 21 subtests passed. |
| Published webcam CI | Linux regression, generated-camera and model-smoke steps passed. Docker and secret-scan jobs passed. The strict dependency step reported the Pillow advisory above. [GitHub Actions run](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52444073898) |
| Responsive dashboard in headless Chrome | Landing, administrator overview and candidate assignments fit 1440, 768 and 390 CSS-pixel viewports without horizontal overflow. |
| Standalone webcam in Chrome | Generated video, peer replacement, continuous exam timer, report availability and cleanup of both tracks and peers passed on loopback. |
| Fullstack browser trial in Chrome and Edge | Chrome recovered paused and detached preview playback and a temporary frame gap, then passed manual stop and automatic expiry. Edge verified reconnection and shutdown of both peers and tracks. |
| Standalone webcam in Brave | Simulated permission denial and missing camera left no live track or report. A subsequent generated-camera trial started, saved its JSON report and released its camera and peer. |
| Disposable MySQL 8.4 with verified TLS | Fresh and upgraded schema, concurrent admission, authorization, role-scoped reports, audit, cancellation, transaction interruption and read-only SQLite import passed. |
| Institutional flow in Chrome | Generated-camera candidate submission, staff-requested completion and automatic expiry exercised calibration, temporary frame loss and camera cleanup. The assigned examiner and an administrator retrieved the persisted report from each trial. |
| System check | The browser permission display was tested for granted, blocked, prompt, insecure and unsupported states without requesting camera access. |
| Mocked Turnix in Chrome | Fresh temporary credentials and 480 × 360 camera capture verified on retry. One four-second loopback sample measured 219 kbps outbound capture, 421 kbps inbound annotated video and 11.8 decoded annotated FPS. These readings describe the generated loopback fixture. |
| Hosted HTTP checks | Both apps and the corresponding health endpoints returned HTTP 303 to Streamlit sign-in for a signed-out request. |

Firefox and physical mobile-camera behavior remain unverified. Physical camera acceptance, hosted logs and production TURN credentials require operator access.

## Administrator setup

On the private workstation, activate the project environment and run `python setup_admin.py --migrate`, then `python setup_admin.py`. On the restricted institutional host, use the migration identity to run `python -m institution.admin migrate` and `python -m institution.admin bootstrap`, then verify `python -m institution.admin health` with the restricted web identity. Use the hidden console prompt. Manage password rotation under **My profile**. [Database, setup and recovery instructions](database-operations.md#administrator-passwords-and-recovery)

## Deployment and a 10-minute operator check

Use the existing [webcam application](https://proctorlens-ai.streamlit.app/) with `feature/cloud-webcam` and `cloud/app.py`. Use the existing [dashboard application](https://proctorlens-ai-dashboard.streamlit.app/) with `feature/fullstack-cloud-deployment` and `institution/app.py` in demo mode on Community Cloud. For real institutional exams, use the restricted deployment instructions. Open **Manage app** from each Streamlit app to see the build and startup log. In the owner workspace, use the app’s overflow menu to open **Settings**. Keep the existing secrets, verify repository, branch and entry point, then compare the displayed source revision with the GitHub branch tip after rebooting. [Deployment guide](deployment.md) · [Streamlit settings guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings)

For recruiter access to the fictional dashboard, confirm `PL_INSTITUTION_ENABLED` is unset or set to `"0"`. From that app’s **Settings → Sharing**, invite an email address for private access, or select **This app is public and searchable** if you intend an anonymous demo. Keep real institutional hosting restricted. [Streamlit sharing guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)

1. **Minutes 0–2.** Open the hosted apps as a permitted viewer. Check that the dashboard labels the fictional records, then open the administrator, examiner and candidate views. On the restricted institutional host, sign in with a test candidate and confirm that only its assigned examinations appear.
2. **Minutes 2–4.** On a test assignment or standalone trial, deny camera permission once, then allow it in the browser’s site settings. Confirm the first actual frame starts monitoring and the annotated preview is visible.
3. **Minutes 4–6.** Calibrate and verify the countdown pauses and resumes. Briefly interrupt the camera and recover within the displayed window. Confirm the same exam timer continues.
4. **Minutes 6–8.** Submit the examination and confirm the browser camera indicator turns off. In the institutional workspace, open the saved report as the assigned examiner and verify the candidate, examination and session. Check PDF, XLSX, CSV and JSON export.
5. **Minutes 8–10.** Sign out, then check an unrelated examiner cannot retrieve the test report. Repeat camera startup from a second browser or a mobile device with consent. Record the browser, deployed revision and whether the connection used TURN.
