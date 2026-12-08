# FitTrack AI

**Python final project · IIT3241 · Assignment 09**

FitTrack is a Flask app for pose analysis, estimated weight and BMI, workout and meal planning,
and fitness coaching.

> The demo model uses synthetic data and has not been validated against real measurements.
> Use its results for demonstration purposes only.

## Quick start

### Electron desktop edition

Build on Windows x64 after creating the compact backend EXE using
`scripts/build_windows.py --runtime tmp/python-3.12.10-embed-amd64.zip --out FitTrack_Backend_AISettings.exe --single-exe --compact`.
In `electron/`, run `npm ci` and then `npm run dist`. The portable output is
`dist-electron-ai-settings/FitTrack_Electron_Portable.exe`. On first start the EXE extracts
Electron and the bundled Python application; no Python installation is needed.
The app opens in its own window. Closing the window stops the local server.
The Electron edition keeps its local data in its own user data directory and does
not import existing browser-edition accounts automatically. Online AI requires
internet and a separate user-supplied test key in AI Coach → AI Settings.
The package is unsigned unless a trusted code-signing workflow is configured;
Windows security tools may block it even after an antivirus scan.

### Windows x64 portable edition

The newer `FitTrack_Portable_Folder.zip` removes the custom self-extracting EXE.
Extract all contents and open `Start_FitTrack.cmd`. Python, dependencies and models
are included; no library installation or administrator access is needed. Online AI
still requires internet and your own key under AI Coach → AI Settings.
Keep the console open while using the app. This edition contains no private data or key.

**Windows Smart App Control:** a message saying the publisher cannot be verified is
a trust/signature block, not a malware scan result. Changing archive names or rebuilding
does not establish publisher trust. This folder edition is an alternative packaging
format, not a guaranteed fix: Windows can also block scripts and native dependencies.
Do not disable protection or remove security markings to run blocked files. A proper
desktop release needs trusted code signing for applicable components and testing on
a machine with Smart App Control enabled. A hosted HTTPS web app avoids distributing
local executable code; the current loopback-only app needs deployment/security work
before public hosting.

For the EXE signing workflow and its prerequisites, see
[Windows release signing](docs/WINDOWS_SIGNING.md). The builder supports a trusted
certificate from the Windows certificate store and RFC3161 timestamping, verifying
the inner launcher and final EXE before release.

Build the folder edition with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe scripts/build_windows.py --runtime tmp/python-3.12.10-embed-amd64.zip --out FitTrack_Portable_Folder.zip --compact --folder-launcher
.\.venv\Scripts\python.exe scripts/verify_archive.py FitTrack_Portable_Folder.zip --offline
```

Legacy one-file edition:

Extract `FitTrack_Portable_English.zip` and double-click `FitTrack_Portable.exe`.
FitTrack opens in your default browser. The EXE includes Python, its libraries, and pose models.
Keep the launcher window open while using FitTrack. If the browser does not open automatically,
visit the local address printed in that window. Press `Ctrl+C` to stop.

Body analysis, accounts, history, progress summaries, and sample plans work offline. To use
online AI Coach, add your own key to the included `.env` beside the EXE, then open it again.
The distributed configuration includes Gemini settings and an empty key. To test AI without
editing any files, sign in, open **AI Coach → AI Settings**, paste a separate Gemini API
key, and select **Test and use key**. That key takes precedence for the current sign-in session.
FitTrack keeps it in memory for up to four hours and clears it when you remove it, sign out,
or close the app. The test sends only a short message to Gemini.

### Run from source

Open PowerShell at the project root. Use Python 3.12.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000> and select **Sign up**. Usernames contain 3–32 ASCII letters,
numbers, or underscores. New passwords use 6–8 characters with at least one symbol.
Account data is stored in `instance/fittrack_accounts.db`. Data from before accounts were
introduced remains in `instance/fittrack.db`.

## Features

- **Body Analysis** accepts still JPEG and PNG images up to 8 MB and 24 megapixels. Enter a
  measured height of 120–230 cm and a waist measurement of 40–180 cm, if available.
  To estimate height from a reference object, place the object at the same distance from
  the camera as you. Mark its top, its bottom, the top of your head, and your floor
  contact point in that order. The result shows the height source and model version.
- **Camera** can take a photo when you hold your index and middle fingers in a V sign with
  your palm toward the camera. Taking a photo manually also works. Gesture detection frames
  are processed on this device.
- **Unknown waist** uses a separate demo model and reports a range based on the 5th and 95th
  percentiles of its errors on held-out synthetic data. You still need a measured height
  or a reference object. The range has not been validated on real people.
- **AI photo feedback** sends a resized JPEG with metadata removed when you start an
  analysis and online AI is configured. It offers feedback about framing and may mention
  the subject’s pose, outfit, or expression. FitTrack does not store analysis photos.
- **Account Profile** lets you edit your name and add or remove a JPEG or PNG profile photo
  up to 2 MB. Your name and profile photo stay on this device.
- **AI Coach** uses your training profile, latest body metrics, and up to four recent
  exchanges when you send a question. **New conversation** clears the context in your tab.
  **View progress** analyzes your saved results and plans locally. It compares only results
  from the same method, and a saved plan does not count as a completed workout.
- **History, Workouts, and Meals** show up to ten saved records per page. History can be
  filtered by ID and UTC date. Workouts and meals have independent drafts and saved lists.
  Review or edit each day before saving. Sample plans carry a separate label.
- **Workflow** starts with a photo and measurements, then lets you review the estimate,
  save it, and open History. The sidebar supports browser Back and Forward. List errors
  are shown next to the list, while form errors leave your inputs in place. Deleting a
  result or plan opens a confirmation dialog.

| Screen | Typical workflow |
|---|---|
| Body Analysis | Add photo → enter measurements → analyze → review → save → open History |
| History | Apply filters → browse a page → review or remove a result |
| Account Profile / AI Coach | Save profile or verify key → ask a question or view local progress |
| Workouts / Meals | Open a sample or generate with AI → edit draft → save → review or leave feedback |
- **Plan feedback** records a rating by day or for the whole plan. A new AI plan uses the
  most recent rating for that plan type. Feedback notes stay on this device. For a
  workout rated hard, the next AI plan uses light intensity and a lower time limit.
  Review meal ingredients against your own restrictions before using a plan.

## Online AI configuration

In the portable edition, place your private `.env` beside the EXE. For the source edition,
place it beside `app.py` or start from `.env.example`. The Gemini configuration is:

```dotenv
AI_PROVIDER=gemini
AI_API_KEY=
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta
AI_MODEL=gemini-3.5-flash-lite
DEMO_MODE=1
COOKIE_SECURE=0
```

Use your own key, restart FitTrack, and keep the configured file private. Use HTTPS for
remote AI services and leave `COOKIE_SECURE=0` for localhost HTTP. Setting
`DEMO_MODE=0` disables demo models. SQLite data is stored locally without encryption.

## Build and test

Put the Windows x64 embeddable CPython 3.12.10 ZIP at
`tmp/python-3.12.10-embed-amd64.zip`, then build from the project root.

```powershell
.\.venv\Scripts\python.exe scripts/build_windows.py `
    --runtime tmp/python-3.12.10-embed-amd64.zip `
    --single-exe --compact --out tmp/FitTrack_Portable_EN.exe
```

```powershell
# Download the test photo if tmp/pose_sample.jpg is missing.
.\.venv\Scripts\python.exe scripts/fetch_pose_fixture.py
.\.venv\Scripts\python.exe scripts/check_flows.py
.\.venv\Scripts\python.exe scripts/browser_checks.py
.\.venv\Scripts\python.exe scripts/package.py --out FitTrack_Submission.zip
```

The browser checks use Edge and require Playwright. Set `FITTRACK_EDGE` if Edge is installed
elsewhere. Tests use temporary databases. Keep private configuration files, databases, and
analysis photos out of the submission package.

## Project layout

- `app.py` is the Flask entry point. `fittrack/` contains vision, model, AI, and storage code.
- `templates/` and `static/` contain the interface and client-side code.
- `models/` and `data/` contain the demo models and synthetic data.
- `scripts/` contains training, evaluation, test, and packaging scripts.
- `docs/` and `evidence/` retain the original course materials and test evidence.
  See the [project report](docs/FitTrack_Report.pdf), [slides](docs/FitTrack_Slides.pdf),
  and [test cases](docs/TEST_CASES.md).
