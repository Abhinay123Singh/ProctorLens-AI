# ProctorLens AI

Intelligent Vision. Smarter Proctoring.

[Landing page](home.png) · [Desktop overview](overview.png) · [Mobile overview](mobile.png)

These screenshots show synthetic data. They contain no real candidate information.

## Start from Git Bash

Use the existing project environment. The dashboard dependencies supplement the installed monitoring stack.

```bash
cd /c/Users/singh/ExamGuard-AI/ExamGuard-AI
source venv/Scripts/activate
python -m pip install -r requirements-dashboard.txt
PL_LOCAL=0 python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501 and choose **Explore Demo**. All sessions are synthetic. Practice reviews last until you leave the workspace. Sign In explains the current access restrictions. No external account service is connected.

## Private workstation

Stop the server with Ctrl+C before switching modes. Only use the following command on a private single-user workstation.

```bash
PL_LOCAL=1 python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501 and choose **Local workspace**. Do not use a tunnel, reverse proxy, shared computer or public hosting. Any user of this workstation who can reach the local server may access the records. Reviewer names are self-reported. Reviewer decisions are separate records and never determine misconduct automatically.

The dashboard reads existing reports locally. MySQL is optional. To use the configured exam database, set the following in the same Git Bash terminal before starting local mode.

```bash
read -rp "MySQL user: " PL_DB_USER
read -rsp "MySQL password: " PL_DB_PASSWORD
echo
export PL_DB_USER PL_DB_PASSWORD
```

Optional variables are PL_DB_HOST, PL_DB_PORT and PL_DB_NAME. The dashboard reads exam_sessions and exam_events. The monitor still writes through the existing database class. No MySQL migration is needed. Use `unset PL_DB_USER PL_DB_PASSWORD` after stopping the server to return to local reports only.

The first local workspace visit creates .proctorlens/workspace.sqlite3. It stores candidate profiles, exam snapshots and review decisions locally. Restrict the Windows account and backups because files are not encrypted by the dashboard. Original reports and images remain untouched by reviews. Do not commit credentials or private data.

## Local examination

1. Register or edit a profile in Candidates. Select it in Examination.
2. Close other webcam programs. Choose evidence capture only with explicit consent.
3. Select Start examination once. The existing monitor opens an OpenCV window on the workstation. Streamlit does not acquire the camera. The duration is planning information.
4. Press C to calibrate. Press Q in the camera window to finish and flush reports. Use Refresh status and open Session history.
5. Select a row, open its details, review available evidence and record remarks. Reports offers PDF, CSV and JSON downloads. A dash or Unavailable indicates missing data.

Terminal monitoring remains available with `python test_combined_phone.py`. Do not run a separate camera test alongside the monitor.

## Offline checks

```bash
python -m unittest -v test_personal_calibration test_phone_v3 test_review_engine test_session_analytics test_phone_v4 test_phase7 test_dashboard
```

The dashboard does not modify YOLO thresholds, calibration, the review engine or evidence retention. Full identity verification, per-institution authorization and candidate access are future work.
