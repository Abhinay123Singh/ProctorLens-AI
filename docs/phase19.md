# Phase 19 institutional checkpoint

This checkpoint covers the institutional examination lifecycle on `feature/fullstack-cloud-deployment`. Candidates see the exam title, subject, scheduled UTC date, duration, assigned examiner, and instructions while preparing the camera and during monitoring. The candidate explicitly consents and grants browser permission. The first decoded frame claims the assignment and starts monitoring, and calibration pauses the active countdown.

The candidate can stop the run, the timer can expire, or the assigned examiner or an administrator can request completion. Staff requests are recorded in the audit log. The candidate sees the completion reason, camera shutdown status, and report-save confirmation. The report carries the authoritative candidate, exam, assignment, examiner, and session identity. The assigned examiner and administrators can retrieve the saved report and use existing review and export tools.

## Verification

| Check | Local result |
| --- | --- |
| Python regression suite | 183 tests and 18 subtests passed |
| Disposable MySQL over verified TLS | Fresh schema and v2-to-v3 upgrade passed, along with role isolation, consent, concurrent admission, authorized end requests, persistence and review |
| Chrome with generated camera input | Candidate stop, timer expiry, and staff-requested completion each produced annotated video, exercised calibration pause and resume, and closed the camera tracks and WebRTC peer |
| Report retrieval and export | Assigned examiner and admin retrieved the report from each browser run. JSON, PDF, and Excel generation passed |

## Remaining deployment work

1. On the restricted institutional host, let active examinations finish and back up the existing database. Run the schema v3 migration with the operator identity and verify health with the restricted web identity before permitting new examinations. [Database operations](database-operations.md#prepare-and-bootstrap)
2. Deploy the fullstack checkpoint and verify the source revision, HTTPS, CORS, XSRF protection, and verified TLS MySQL on the target host. The public Streamlit dashboard and standalone webcam use their existing deployment and Turnix settings. [Restricted deployment](deployment.md#restricted-institutional-deployment)
3. Run a consented acceptance trial with a physical webcam on the target host. Confirm the annotated stream and camera shutdown, and have the examiner and admin retrieve the saved report. Signed-out checks of the existing Streamlit URLs returned HTTP 303 to sign-in.

The browser evidence in this checkpoint comes from generated video on loopback. Hosted physical-camera acceptance, the remaining Phase 19 scope, and production sign-off are open. The strict dependency audit remains enabled. The previous fullstack run reported the Pillow 13.0.0 advisory. [Previous audit](https://github.com/Abhinay123Singh/ProctorLens-AI/actions/runs/52304725295)
