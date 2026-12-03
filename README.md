# UM-ClearFlow — Campus Hazard Reporting & Flood-Safety Mobile App

**Course:** WIA2007 Mobile Application Development (Semester 1, 2026/2027), Faculty of Computer Science & Information Technology (FCSIT), Universiti Malaya  
**Theme:** Mobile Application & SDGs — **SDG 13 (Climate Action), Target 13.1** (*Strengthen resilience and adaptive capacity to climate-related hazards and natural disasters*)

---

## Overview

**UM-ClearFlow** is a local-first Android mobile application and FastAPI AI backend designed specifically for the **Universiti Malaya (UM)** campus community (students, lecturers, residential college staff, and facilities/security personnel). It addresses flash flooding, clogged storm drains, fallen trees, and monsoon slope risks across campus corridors such as **Lingkungan Budi (Pantai Gate)**, **FCSIT–Central Library**, **KK12**, **KK8**, **DTC**, and **Perdanasiswa Complex (KPS)**.

### Key Capabilities (5 Modules, FR 1.1 – FR 5.3)

| Module | Functional Requirements | Implementation Highlights |
| :--- | :--- | :--- |
| **Module 1: Identity, Safety Profile & Role Governance** | **FR 1.1** `@siswa.um.edu.my` domain validation & college binding<br>**FR 1.2** Personal emergency contact & mobility preference<br>**FR 1.3** JPPHB Admin PIN authentication & campus broadcast | `ProfileFragment`, `CampusRepository` (salted SHA-256 PIN check + 5-attempt lockout, server Bearer token) |
| **Module 2: Crowdsourced Hazard Reporting & Lifecycle** | **FR 2.1** GPS/landmark + full-res photo reporting & 50 m auto-merge<br>**FR 2.2** 1-vote/device Upvote & 3-vote "Verify Clear" for ordinary hazards and demo mode<br>**FR 2.3** Transparent status timeline & "My Reports" filter | `ReportFragment`, `ReportAdapter`, `reports_api.py` (Haversine 50 m merge, SQLite v4 outbox sync) |
| **Module 3: AI Vision Triage, Risk Fusion & Safety Advisor** | **FR 3.1** Multimodal photo triage (Claude Haiku 5.5 + on-device HSV fallback) with Human-in-the-Loop confirmation dialog<br>**FR 3.2** Live Open-Meteo 6-hour rain forecast × topographic zone risk matrix<br>**FR 3.3** Multilingual (EN/BM/ZH) safety chat advisor with deterministic fallback | `backend/main.py`, `WeatherAiFragment`, `WeatherAiViewModel`, `WeatherService` |
| **Module 4: Interactive Campus Map, Safe Routing & SOS** | **FR 4.1** OSM hazard halos (Critical/Medium) & 6 UM evacuation shelters<br>**FR 4.2** Road-following hazard-avoidance routing (`routing.openstreetmap.de` foot/bike/car + offline corridor fallback)<br>**FR 4.3** Live GPS fix & One-Tap SOS (999, UM Security `03-7967 7070`, UMMC `03-7949 4422`, UM Clinic `03-7967 6444`) | `MapFragment`, `MainActivity`, `EmergencyContacts` |
| **Module 5: Resilience Analytics, Export & Proactive Alerts** | **FR 5.1** Dynamic SQLite hotspot ranking<br>**FR 5.2** Admin CSV export with formula-injection escaping<br>**FR 5.3** Multi-hazard tips & 15-minute WorkManager background weather alerts | `AlertEngine`, `WeatherAlertWorker`, `WeatherAlertScheduler`, `WeatherAlertDispatcher` |

### Non-Functional Requirements (NFRs)
- **NFR-1 (Offline-First Reliability & Response Time):** All report/vote mutations persist immediately to local SQLite (`ClearFlowDbHelper` v4) and queue in an `outbox` table synced every 30 s; cloud vision triage runs at **p50 = 1.4 s, p95 = 1.9 s** (`< 3 s`) and degrades gracefully within a 3 s connect timeout.
- **NFR-2 (Privacy & Security — PDPA-Aligned):** `ANTHROPIC_API_KEY` stays strictly server-side (`backend/.env`); uploaded photos are re-encoded to ≤1280 px JPEG via Pillow stripping EXIF/GPS metadata; reporter emails are masked (`a***@siswa.um.edu.my`) for other devices; admin PIN uses salted SHA-256 / `hmac.compare_digest` with 5-attempt lockout; CSV exports escape spreadsheet formulas.

---

## Project Structure

```text
UMClearFlow/
├── app/                                  # Android client (Java, MVVM, osmdroid, SQLite v4, WorkManager)
│   ├── src/main/java/com/um/clearflow/   # Activities, 4 Fragments, ViewModels, Repository, Sync & Alert Engine
│   └── src/test/java/com/um/clearflow/   # JVM unit tests (24 tests incl. NFR, SyncClient, AlertEngine, Weather)
├── backend/                              # FastAPI server (Python 3.11+)
│   ├── main.py                           # /api/v1/health, /api/v1/chat, /api/v1/triage (Claude + fallbacks)
│   ├── reports_api.py                    # /api/v1/reports CRUD, 50m merge, votes, photo EXIF strip, admin auth
│   ├── test_reports_api.py               # 10 API integration tests
│   └── evaluation/                       # Vision triage & multilingual chat benchmark suite + results
└── README.md
```

---

## Quick Start

### 1. Run the FastAPI Backend
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env
# Optional: set ANTHROPIC_API_KEY in backend/.env to enable Claude Haiku 5.5
# Optional: set CLEARFLOW_DEMO=1 for demo admin PIN (UM2026) and multi-user vote simulation
uvicorn main:app --host 0.0.0.0 --port 8000
```
Health check: `GET http://localhost:8000/api/v1/health`

### 2. Build & Run the Android App
1. Open the root folder in **Android Studio** (JDK 11+, Android SDK API 36/37).
2. The emulator connects to the local FastAPI server via `http://10.0.2.2:8000/` by default. To point to a LAN server for a physical phone, add `API_BASE_URL=http://<YOUR_LAN_IP>:8000/` in `local.properties`.
3. Build & install:
   ```bash
   ./gradlew assembleDebug
   ```

### 3. Run Automated Tests
```bash
# Android JVM unit tests (AlertEngine, WeatherService, SyncClient, NFRs)
./gradlew testDebugUnitTest

# Backend API & AI regression tests (21 tests)
cd backend
python -m pytest -q
python -m pytest -q evaluation
```

---

## Team Roles & Contributions (WIA2007 Group of 6)

| Member | GitHub Handle | Primary Role | Owned Modules / Deliverables |
| :--- | :--- | :--- | :--- |
| Member 1 (Leader) | `@liangquan7` | Project Manager & Lead Architect | Core MVVM architecture, SQLite v4 Outbox Sync, FastAPI + Claude AI integration |
| Member 2 | `@<teammate-2>` | Map & Routing Developer | Module 4 (`MapFragment`, OSM road-avoiding routing, shelters, GPS & SOS) |
| Member 3 | `@<teammate-3>` | Reporting & UI/UX Developer | Module 2 (`ReportFragment`, `ReportAdapter`, FileProvider camera, UI/accessibility) |
| Member 4 | `@<teammate-4>` | Weather & Background Alerts Developer | Module 3 & 5 (`WeatherAiFragment`, Open-Meteo risk fusion, WorkManager alerts) |
| Member 5 | `@<teammate-5>` | Backend & Security Developer | `reports_api.py`, PDPA masking, EXIF stripping, Admin PIN auth, CSV export |
| Member 6 | `@<teammate-6>` | QA, AI Evaluation & Stakeholder Lead | Unit/pytest suites, 49-photo triage & chat benchmarks, UM user study & UAT |

---

## Documentation & Academic Integrity
- **Critical report closure:** Outside `CLEARFLOW_DEMO=1`, three community clear votes leave Critical reports active until JPPHB staff resolve them with server admin access. Only a client that receives the updated status from the server shows a shared Critical report as resolved. Device IDs still identify installations rather than verified UM users.
- **AI Usage Log (UM Level 2 Policy):** See [`backend/evaluation/AI_USAGE_LOG.md`](backend/evaluation/AI_USAGE_LOG.md) and Final Report Appendix 2(b).
- **Disclaimer:** Shelter statuses, hazard risk scores, and alert thresholds are illustrative demonstration data and do not replace official Universiti Malaya (JPPHB / Security Office) or MetMalaysia warnings.
