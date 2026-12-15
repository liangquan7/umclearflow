# UM-ClearFlow

UM-ClearFlow is an Android app for reporting and tracking campus hazards at Universiti Malaya (UM). It covers flash flooding, blocked drains, fallen trees, and slope hazards at locations including Pantai Gate, FCSIT and the Central Library, KK8, and KK12.

The project was developed for **WIA2007 Mobile Application Development**, Semester 1, 2026/2027. It addresses **SDG 13, Target 13.1** by helping campus users report hazards, check conditions, and plan a route around recorded hazards.

## Functional requirements

| Module | Requirements |
| --- | --- |
| **1. Profile and administration** | **FR 1.1** Check the `@siswa.um.edu.my` email format and domain locally and save the selected residential college.<br>**FR 1.2** Save an emergency contact and mobility preference.<br>**FR 1.3** Provide PIN-based administrator access for ticket updates and a device-local announcement. |
| **2. Hazard reporting and tracking** | **FR 2.1** Create a report using GPS or a campus landmark and optionally attach a photo. The server merges unresolved reports of the same type within 50 m.<br>**FR 2.2** Allow an upvote and a clear vote per installation. Three clear votes resolve ordinary hazards. Outside demo mode, a Critical hazard stays active until a server-authorized administrator confirms closure.<br>**FR 2.3** Show the report timeline and provide a My Reports filter. |
| **3. Photo triage, weather, and safety chat** | **FR 3.1** Suggest a hazard type and severity from a photo with Claude Vision when configured. Provide rule-based fallbacks and let users review category disagreements.<br>**FR 3.2** Use Open-Meteo rainfall forecasts and preset campus zone weights to estimate relative risk.<br>**FR 3.3** Give safety guidance in English, Bahasa Melayu, and Chinese through the backend. When the backend is unreachable, the app can give basic on-device guidance. |
| **4. Campus map, routing, and SOS** | **FR 4.1** Display hazard markers, severity areas, and preset shelter or assembly points on OpenStreetMap.<br>**FR 4.2** Suggest road routes that avoid recorded hazards. Retain warnings at the start or destination on direct, detour, and offline estimate results.<br>**FR 4.3** Find the user's location with GPS, open the dialer for emergency contacts, and share SOS coordinates when available. |
| **5. Statistics, export, and alerts** | **FR 5.1** Rank campus hotspots from reports held in the local database.<br>**FR 5.2** Let administrators export a CSV with spreadsheet formula escaping.<br>**FR 5.3** Show weather guidance and schedule background checks for rain, wind, and heat with WorkManager. The requested interval is 15 minutes. Android may delay checks. |

## Data flow and non-functional requirements

The Android app uses Java, MVVM, SQLite, osmdroid, and WorkManager. The FastAPI backend stores shared reports, votes, and merged submission IDs in SQLite. It stores uploaded photos separately.

- **Offline reliability and response time.** The app saves reports locally and queues them for upload. It attempts to sync while the app is active, including a 30-second polling interval. When the backend merges a submission, it records the original submission ID and returns the same target on a retry, even if that target has since been resolved. The [cloud photo benchmark](backend/evaluation/eval_results/triage_report.md) measured 1.9 s at the 95th percentile on 24 test photos without category hints. The Android client has a 3 s connection timeout and a separate 15 s read timeout.
- **Privacy and access control.** The Claude API credential stays on the server. The backend re-encodes stored report photos to JPEG at up to 1,280 pixels on the longest edge and strips embedded metadata. It masks reporter emails for other installations and accepts an attachment only when the supplied device ID matches the report's creating installation. Device IDs are installation identifiers. Report and photo reads are available without login to clients that can reach the backend.

The map, preset shelters, weather thresholds, route estimates, and AI replies provide demonstration guidance. Always use current conditions and official UM guidance for emergency decisions. The app keeps sample reports local. Use demo data when recording or testing on a shared network.

## Run locally

### Backend

Use Python 3.11 or newer. The following example uses Windows PowerShell from the repository root and keeps the virtual environment outside the repository.

```powershell
cd backend
$clearflowVenv = Join-Path $env:TEMP "umclearflow-venv"
python -m venv $clearflowVenv
& "$clearflowVenv\Scripts\python.exe" -m pip install -r requirements.txt
& "$clearflowVenv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Check the backend at [http://127.0.0.1:8000/api/v1/health](http://127.0.0.1:8000/api/v1/health). To use Claude, copy [`backend/.env.example`](backend/.env.example) to `backend/.env` and set `ANTHROPIC_API_KEY`. For a local demo, set `CLEARFLOW_DEMO=1` before starting the server. Demo mode allows simulated clear votes and enables the demo reset endpoint.

### Android app

1. Open the repository root in Android Studio **Rabbit 2** or another version that supports **Android Gradle Plugin 9.4.1**.
2. Install **Android SDK Platform 37** and use **JDK 21** for the Gradle daemon. The wrapper selects **Gradle 9.6.0**. The app targets API 36 and supports API 26 and newer. An Android 16 (API 36) emulator works for local testing.
3. Select the `app` configuration and click **Run** with an emulator selected. The default backend URL is `http://10.0.2.2:8000/`. For a physical device, either run `adb reverse tcp:8000 tcp:8000` and set `API_BASE_URL=http://localhost:8000/` in the root `local.properties`, or configure a reachable HTTPS endpoint as `API_BASE_URL` there. See the [network security configuration](app/src/main/res/xml/network_security_config.xml) for the limited HTTP development exceptions.

## Testing and validation

Run the Android tasks from the repository root:

```powershell
.\gradlew.bat :app:assembleDebug
.\gradlew.bat :app:testDebugUnitTest
```

Run the backend API tests from `backend`. Run the evaluation-tool tests separately.

```powershell
$clearflowVenv = Join-Path $env:TEMP "umclearflow-venv"
& "$clearflowVenv\Scripts\python.exe" -m pip install pytest httpx
& "$clearflowVenv\Scripts\python.exe" -m pytest -q test_reports_api.py
& "$clearflowVenv\Scripts\python.exe" -m pytest -q evaluation
```

- **Android**: 41 JVM unit tests passed. They cover weather rules, sync serialization, repository behavior (including excluding local sample records from real report merging), and safe-route hazard logic.
- **Backend API**: 12 tests passed. They cover merging and retries, shared severity updates, Critical report resolution, photo upload access, and other API behavior.
- **Two-emulator check**: A report submitted on one emulator appeared on the other. After a second report at the same landmark was merged, both emulators showed the original report upgraded to Critical.
- **Route warning change**: Route hazard and endpoint-warning logic now lives in [`RouteHazardAnalyzer`](app/src/main/java/com/um/clearflow/RouteHazardAnalyzer.java). Its 12 unit tests ([`RouteHazardAnalyzerTest`](app/src/test/java/com/um/clearflow/RouteHazardAnalyzerTest.java)) use a fake road router. They confirm that a hazard at the start or destination is reported, not treated as an obstacle, for direct, detour, offline-estimate and blocked routes. On a Pixel 9 emulator (API 37), the warning appeared for a hazard at the start (Pantai Gate), at the destination (KK12), and at both (FCSIT to KK12) on direct road routes, and on the offline straight-line estimate. Detour and blocked routes did not occur with the demo data on the emulator; they are covered by the unit tests.

## AI evaluation

On the 24-photo test set without category hints, Claude classified the hazard type correctly in **79%** of cases and missed **3 of 17** examples labelled Critical. The chat evaluation used **15 scenarios**. The backend rules passed all checks in **15 of 15 scenarios**, while Claude passed all checks in **10 of 45 runs**. These results describe the recorded evaluation, including its sample sizes and checks. [Photo triage results](backend/evaluation/eval_results/triage_report.md) · [Chat results](backend/evaluation/eval_results/chat_report.md)

See the [evaluation instructions](backend/evaluation/README.md) for running the benchmarks and the [AI Usage Log](backend/evaluation/AI_USAGE_LOG.md) for recorded development assistance.

## Project structure

| Path | Contents |
| --- | --- |
| [`app/src/main`](app/src/main) | Android screens, repository, map, sync, and weather alerts |
| [`app/src/test`](app/src/test) | Android JVM unit tests |
| [`backend/main.py`](backend/main.py) | FastAPI health, chat, and photo triage endpoints |
| [`backend/reports_api.py`](backend/reports_api.py) | Shared reports, deduplication, votes, status, and photos |
| [`backend/evaluation`](backend/evaluation) | Photo and chat evaluation scripts and results |
