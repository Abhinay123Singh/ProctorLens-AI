# Phase 16 institutional release record

The institutional branch starts at the verified webcam commit `64468ccdb017535dbb86a072650ced6637e22030`. The designated public demo remains on its own deployment. See the [architecture](architecture.md), [database operations](database-operations.md), [test instructions](testing.md) and [deployment runbook](deployment.md).

## Platform decisions

- A dedicated `institution/app.py` uses the existing user, roster, examination and review workflows. A separate on/off setting and database credentials keep it outside the synthetic entry point. Operators deploy one institution per schema and deployment.
- Streamlit Community Cloud can host the application behind restricted sharing while MySQL persists records outside the app instance. A separate non-root Dockerfile supports a private CPU host when the application's share restrictions or network policies require one.
- A candidate receives one started run per assignment. Candidates can retry declined or timed-out camera setup because admission is recorded on the first valid frame. Examiners can cancel an assignment or schedule another examination. If a host fails after admission and before finalization, the unfinished run remains identifiable for staff follow-up. No report is fabricated for a lost process.
- Scheduled browser exams support up to 120 minutes in UTC. One active or initializing exam can load models per app process. Assignment uniqueness holds across processes. Process loss may interrupt media and unsaved summaries. The UI offers a retry after a bounded persistence retry when the connection survives.
- Hosted evidence storage and audio remain disabled. Authorized reviewers can export summaries and decisions over their authenticated session. The workspace does not store raw video or webcam stills. Local evidence controls remain available.

## Release gates

Only authorized operators can provide hosted database access, deploy the institutional app, approve sharing, and arrange physical-device acceptance. Keep institutional hosting restricted through the final security and persistence checks. The dependency gate remains strict, including the Pillow availability advisory if the fixed distribution is still unavailable. No hosted database, institutional URL or physical-camera acceptance is implied by local verification.
