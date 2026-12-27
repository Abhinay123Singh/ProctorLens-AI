# Phase 15 deployment and security record

## Starting state

The working tree was clean on `feature/cloud-webcam` at `4ec5494b2ff2c1062a84bf3b9a360379b7e65426`, matching the local tracking reference. The starting `main` reference was `e5db200cae1217c3e1661139d2424c94d8b0822a`. The `v1.0.0` tag resolves to `8c6a5af13491658d8422a925740f0cac4513d452`. The Cloud branch already included the validated EGL/GLES fix and the pinned Linux CPU stack. This phase adds no AI model or application dependency version changes.

Both OpenCV wheels provide the `cv2` namespace. The current MediaPipe wheel declares the contrib distribution, and Ultralytics declares the standard distribution. Both are pinned to 5.1.0.95, the pair previously loaded in the Linux smoke. The duplicate ownership remains an upstream packaging constraint. Test imports, actual inference and linkage after changing either wheel. Historical experimental scripts remain outside automated test discovery because some open hardware, write artifacts, or need local data.

## Work completed

| Area | Implementation and findings |
| --- | --- |
| Deployment audit | Verified the Cloud entry point, requirements and Debian package list. Removed the Codespaces flags that disabled CORS and XSRF protection. Codespaces now prepares Python 3.12 and the same Cloud requirements. Hosted settings, repository authorization and build logs are pending owner access. |
| Model provisioning | Restricted sources and redirects to HTTPS, serialized provisioning within the process, and allowed one network retry for single-source files or the existing pinned YOLO mirror. Verified file size and SHA-256 before atomic publication. Kept the private process cache and fail-closed cache verification. The application source checkout can be read-only. |
| Authentication | Retained Argon2id, separate enabled-account scopes, server-side hashed tickets, fresh login tokens, 30-minute idle and 8-hour absolute expiry, and logout revocation. Unknown identities now share a rate-limit bucket and cannot grow the attempt table one row per guessed identity. Login clears expired tickets and stale attempts, and upgrades a valid password hash when the library's preferred parameters change. |
| Database | Enabled SQLite foreign-key enforcement on each connection, with no schema migration or historic data cleanup. Existing relationships and the deferred candidate-email update were checked in an in-memory database. Preserved parameter binding and transactional MySQL mirroring. Added optional certificate- and hostname-verified MySQL TLS through `PL_DB_SSL_CA` on PyMySQL 1.2.4 or newer. A live private mirror check remains pending. |
| Browser privacy and lifecycle | Kept consent, audio-off transport, per-session synthetic reporting, and no automatic evidence. Added a pre-conversion frame size limit of 1920 pixels per edge and 2,073,600 pixels total. Kept the one-trial-per-process limit, frame skipping, one YOLO worker, watchdog and shutdown confirmation. Added a cleanup regression for oversized frames. |
| Reliability and measurement | Added bounded cloud-only YOLO sampling configuration and a two-trial smoke command that measures cold and warm initialization, generated-frame YOLO time and Linux peak RSS. Process health remains distinct from WebRTC and AI acceptance. |
| Fallback and CI | Added the non-root Hugging Face Docker fallback with port 7860, an allowlisted build context and HTTP health check. Added Linux Python regression, native linkage, inference and dependency audit jobs, redacted Git history scanning, and Docker build, read-only inference and HTTP checks. |
| Documentation | Updated the README, added a [deployment runbook](deployment.md) and a [security policy](../SECURITY.md), and kept the AGPL-3.0 source offer, license and notices. |

### Practical security review

| Risk area | Control or verification needed |
| --- | --- |
| Broken access control and authentication | Institutional roles are enforced in workspace and review services. Evidence requires an authorized session and valid references. The cloud launcher exposes the browser demo only. Retest privilege changes, logout, expiry and direct resource access on the final revision. |
| Security misconfiguration and failure handling | CORS and XSRF protections are enabled in both Streamlit configurations. Browser errors omit raw exceptions. Native error logs retain bounded diagnostic identifiers. Browser frame and session limits reduce processing abuse. Hosting memory limits, network ingress and security headers remain provider-dependent. |
| Data protection and cryptographic use | Argon2id authenticates passwords. Expiring sessions retain token digests. HTTPS protects model fetches, and versioned SHA-256 pins validate model content. Use HTTPS and short-lived TURN credentials for browser connections. Keep private MySQL access restricted and verify its server identity when using TLS. |
| Injection and file handling | SQLite and MySQL queries use bound parameters for values. The dashboard escapes its dynamic HTML/PDF inputs and neutralizes spreadsheet formula text. Evidence resolution checks session identifiers, paths, type and size. Use trusted OS accounts and ACLs for the local evidence directory. |
| Design and session isolation | Hosted storage contains synthetic report state while a session is active. Trial consent, review caveats and teardown remain explicit. Institutional enrollment and data retention require local operating policies. |
| Supply chain and integrity | Linux package pins, exact corresponding source, allowlisted Docker context and CI audits are in place. The two CPU PyTorch wheel URLs include integrity hashes. Gitleaks passed. The dependency audit continues to report the Pillow advisory documented below. |
| Logging and alerting | The server logs sanitized provisioning and startup diagnostics. Populate incident contacts and review alerting and retention on the deployment provider before relying on it for operations. |
| Network requests and related abuse | Model URLs come from a fixed manifest rather than request parameters. Public camera intake has bounded frame and session work. Verify TURN quotas, ingress policies and overload behavior in the target environment. |

Gitleaks 8.30.1 found no leaks in the 10 scanned commits or the final source snapshot. The tracked-file check found no models, credential files, institutional databases, reports or evidence.

The dependency audit reported one medium-severity Pillow 13.0.0 availability advisory, [CVE-2026-137940](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9). The public browser trial takes video frames through PyAV and accepts no TIFF uploads. Institutional evidence loading allows JPEG only, and the project does not call the affected Pillow ImageMath operations. PyPI had no fixed distribution when checked. The CI audit remains strict and reports this advisory until a fixed wheel is available and verified.

CI pins pip to 26.3.1 and pytest to 9.2.0 to address advisories on the older test tooling, including [PYSEC-2026-1845](https://osv.dev/vulnerability/PYSEC-2026-1845). It audits the installed package versions. For the two hash-pinned PyTorch CPU wheels, it uses the public release versions in PyPI advisory lookups.

## Verification record

| Check | Phase 15 result |
| --- | --- |
| Model artifacts | PASS. The local face (3,758,596 bytes), hand (7,819,105 bytes) and YOLO11n (5,613,764 bytes) files matched the bytes and SHA-256 values in `cloud_models.py`. |
| SQLite integrity | PASS. Actual SQLite in memory, using the project DDL, rejected an orphan assignment. Updating a candidate account and its linked ticket in a deferred transaction preserved foreign-key integrity and revoked the ticket. |
| Static checks | PASS. `git diff --check`, Node browser-script syntax, development-container JSON, Space metadata, Docker context assertions and actionlint on the CI workflow. |
| Python regressions | PASS. The two repaired dashboard tests passed, then the default unattended pytest run passed **136 tests and 4 subtests** in 44.83 seconds. After making the archived V3 detector import local to the optional paired benchmark, a fresh checkout without the backup repeated the full result in 55.78 seconds. |
| Phone inference | The physical-photo benchmark confirmed class 67 is `cell phone`. A [front-facing iPhone 4](https://commons.wikimedia.org/wiki/File:IPhone_4_-_front.jpg) scored 0.860. A [phone on a desk](https://commons.wikimedia.org/wiki/File:2iphone.jpg) scored 0.202 and stayed below the strong-sample threshold. Both were CC0 photos. These two samples do not establish accuracy. |
| Linux native and CPU inference | PASS. Debian 11.11 x86-64 with Python 3.12.16 resolved EGL and GLES with no unresolved symbols under `ldd -r`. Cold and warm trials ran real MediaPipe and YOLO11n CPU inference and released their resources. The full pinned Linux test run passed all 136 cases. |
| Generated browser integration | PASS. The local `cloud/app.py` health endpoint returned `ok`, and headless Chrome with generated camera input verified calibration, manual stop, timer expiry, repeated trials, camera track and peer closure, report availability, and browser-initiated disconnect. The test allows extra time for cold model initialization before the camera control mounts. |
| Docker | GitHub Actions built the fallback image and passed cold/warm CPU smoke with a read-only container filesystem. Its first HTTP probe hit a connection reset during startup. The workflow now retries transient startup errors before requiring HTTP health and the landing response. |
| Hosted acceptance | The Streamlit URL and health endpoint both returned HTTP 303 to Streamlit sign-in. An authorized owner session is needed to verify sharing, logs, deployment revision and hosted webcam behavior. No physical webcam was used during this verification. |

The prior workstation record reported 13.96 camera FPS and 99.30 ms mean phone inference latency in one run. The Phase 14B browser record reported 8.40 average FPS and 197.83 ms mean phone inference latency for one physical browser trial. A final Debian WSL smoke run measured 16.160 seconds cold startup, 0.711 seconds warm startup and 553.5 MiB peak RSS. Its first generated-frame YOLO calls took 6.30 and 4.63 seconds with other verification jobs running on the same host. These are smoke timings on a shared workstation, so hosted latency, steady-state throughput, and camera FPS still require measurement.

## Acceptance checklist

The local checks apply to the release candidate. See the [hosted procedure](deployment.md#hosted-browser-acceptance) for the final acceptance trial.

| Acceptance item | Status |
| --- | --- |
| Application startup | PASS locally. PENDING on the host. |
| Native Linux linkage | PASS on the Debian verification environment |
| Three models initialize and run on CPU | PASS on both cold and warm Linux trials |
| Public HTTPS and source revision | PENDING |
| Browser camera permission | PENDING on the hosted app |
| Live video and observations from actual input | PENDING on the hosted app |
| Countdown and report finalization | PASS in local generated-browser checks. PENDING on the hosted app. |
| Camera cleanup and repeated trials | PASS in local generated-browser checks. PENDING on the hosted app. |
| Synthetic demo isolation | PASS in local regression and context checks. PENDING on the hosted app. |
| Security regression suite | PASS in the full workstation suite |
| Dependency and secret audits | Gitleaks PASS. The dependency audit reported one medium Pillow advisory with the app exposure reviewed above. |
| Documentation matches implemented configuration | PASS in source review |

## Release handoff

### Phase 15.1 stabilization

- Default collection exposed the physical camera through unguarded module-level code in `test_combined.py`, `test_evidence_capture.py`, `test_hand_tracking.py` and `test_landmarks.py`. Local `test_combined` backup copies also contain import-time camera loops. The restart sequence is explained by pytest moving to the next module after Q. The legacy combined diagnostic has no YOLO path. The active desktop monitor runs a single loop and keeps the workstation lock through cleanup. Scheduled trials retain two-press Q confirmation.
- Manual examples are gated by explicit invocation and excluded from the default pytest suite. CI uses the same default pytest command with fail-fast camera, OpenCV GUI and MySQL guards. The new desktop cases cover import, duplicate admission, Q, repeated attempts and exception cleanup. Existing timeout and camera-disconnect tests still apply.
- The local `yolo11n.pt` checkpoint's serialized class map identifies 67 as `cell phone`. The active desktop path uses the 416-pixel primary view and a 640-pixel fallback, a 0.15 candidate threshold, and a 0.35 strong-sample threshold. No detection thresholds were changed. The pipeline feeds its observations to the live panel and the finalized timeline. See the [headless still-image check](testing.md#phone-benchmark-and-false-positive-evaluation) to compare confidence on positive photos.
- The final dashboard fixes use AppTest's supported keyed session-state access for diagnostics. The local pages fixture now includes the packaged SVG assets it needs after redirecting the project root to temporary storage. Production authentication and navigation rules remain intact.

### Publish after verification

1. Run `python -m pytest -q`, the positive-photo check, and `python -B -m cloud.smoke` on Linux as documented. Wait for the regressions to pass before committing or pushing. Review Linux, Docker and security CI output. Address any audit findings before accepting the deployment.
2. Enable the CI checks as repository protections where available so changes to the stable release can be reviewed against the gates.
3. Rebuild the existing Community Cloud app as its owner. Check the exact source revision and carry out the hosted browser acceptance trial. Use the Docker Space fallback if primary hosting is unsuitable.
4. Approve a stable release separately after hosted acceptance. This phase did not publish or change the main or release references.

```powershell
git switch feature/cloud-webcam
git add -- .devcontainer/devcontainer.json .dockerignore .env.example .github/workflows/phase15.yml .gitignore Dockerfile README.md SECURITY.md benchmark_phone.py cloud/.streamlit/config.toml cloud/smoke.py cloud_models.py conftest.py database.py docs/deployment.md docs/phase15.md docs/testing.md evaluate_phone_v4.py main.py pytest.ini services/portal.py services/registry.py test_ai_webcam.py test_browser_lifecycle.cjs test_browser_webcam.py test_combined.py test_combined_phone.py test_dashboard.py test_event_timeline.py test_evidence_capture.py test_hand_tracking.py test_landmarks.py test_monitor.py test_phase11.py test_phase12.py test_phase14b.py test_phase7.py test_phase9.py test_report.py test_webcam.py video_processor.py
git diff --cached --check
git diff --cached
git commit -m "Harden and verify ProctorLens cloud deployment"
git push origin feature/cloud-webcam
```
