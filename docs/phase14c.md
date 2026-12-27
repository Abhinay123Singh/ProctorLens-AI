# Phase 14C — Open-source release readiness

## Licence and compatibility

The project owner selected GNU AGPL-3.0 for the original ProctorLens AI source. The repository includes the official, unchanged text downloaded from [GNU](https://www.gnu.org/licenses/agpl-3.0.txt). Its SHA-256 is `0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0`. [NOTICE](../NOTICE) identifies original project copyright and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) documents the independent upstream licences.

The installed Python dependency metadata and declared cloud dependencies were reviewed. The principal libraries use permissive or AGPL-compatible licences. Ultralytics' [YOLO11 licence terms](https://docs.ultralytics.com/models/yolo11) and [source publication guidance](https://docs.ultralytics.com/help/contributing) allow the project's chosen open-source route. Some native wheels contain LGPL/GPL media libraries or other separately licensed components; upstream wheel notices remain applicable. This is a source release using upstream dependencies, with no redistributed models or wheel binaries. An exhaustive audit of future Linux binary builds or changed dependencies remains outside this check.

## Corresponding source offer

The cloud application displays a prominent clickable GNU AGPL-3.0 source button. For a clean Git checkout, it resolves the immutable HEAD commit and links to `https://github.com/Abhinay123Singh/ProctorLens-AI/tree/<commit>`. It checks for tracked and untracked changes, and does not claim an exact commit for a dirty checkout. If the hosting platform supplies a source archive without Git metadata, set `PL_SOURCE_REVISION` to the verified 40-character commit SHA for that exact archive. The operator must confirm that the archive was built from the indicated commit.

For Community Cloud, retain the [Phase 14B configuration](phase14b.md) and add the following root-level secret:

```toml
PL_REQUIRE_EXACT_SOURCE = "1"
```

If Git metadata is absent, also set:

```toml
PL_SOURCE_REVISION = "<40-character commit SHA of the deployed source>"
```

The setting makes the hosted camera trial unavailable until an exact revision can be offered. It also prevents any proxy Host-header ambiguity from bypassing the release check. A local dirty checkout may still run for development without this setting, with a clearly identified general repository link. Before turning on public access, open the source button in a signed-out browser and verify the displayed SHA and public access to the committed release. For an archive deployment, update the revision with each deployment; a clean Git checkout obtains it automatically. [AGPL Section 13](https://spdx.org/licenses/AGPL-3.0-only.html) requires a prominent opportunity to obtain corresponding source for the network-accessible modified covered work.

## Privacy and functionality

All three tracked demonstration screenshots were visually inspected. The home screen contains an illustration and generic interface copy. The mobile and desktop overview screens show aggregate synthetic statistics and labels, with no visible real candidate names, identifiers, photographs, contact details, credentials or private reports. None contains PNG text or EXIF chunks, and all match the Git index. The screens remain unchanged.

The release changes do not alter detection, calibration, WebRTC shutdown, institutional account routes, MySQL, or report handling. The cloud entry point remains a synthetic-only trial. Private candidate data, evidence, reports, credentials, database files and model weights remain excluded from Git.

## Verification

```bash
python -B -m unittest test_phase12 test_phase11 test_phase10 test_phase9 test_dashboard test_personal_calibration test_phase7 test_phone_v3 test_phone_v4 test_review_engine test_session_analytics test_browser_webcam test_phase14b test_release_source
python -m pip check
git diff --cached --check
git diff --check
```

The complete suite passed **117/117 tests (113 existing and four source-release tests)** in 38.399 seconds, with no failures or skips. Dependency consistency and all three pinned model hashes passed. Git whitespace checks passed for both the existing staged changes and the Phase 14C edits. A final scan of the 106 tracked or unignored new files found no recognized credential/private-key signatures or private runtime artifact names. The official licence hash matches the download, and the Git attribute preserves its bytes.

## Git Bash commands after approval

Phase 14A and 14B changes were already staged when this release preparation began. The following commands stage the reviewed Phase 14C changes alongside them:

```bash
git status --short --branch
git diff --cached --stat
git diff --stat
git diff --check
git add -- .gitattributes .env.example LICENSE NOTICE THIRD_PARTY_NOTICES.md README.md cloud/app.py release_source.py test_release_source.py docs/phase14b.md docs/phase14c.md
git diff --cached --check
git diff --cached --stat
git diff --cached
git status --short --branch
git commit -m "Prepare AGPL-3.0 open-source browser release"
```

No automatic commit, push, merge or deployment is part of Phase 14C.
