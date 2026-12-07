# Agentic Hospital Management System (HOSPIQ)
### Multi-Agent AI Integration, Documentation & Validation Platform

**Tagline:** Connected Departments. Better Hospital Services.  
*For step-by-step plain-English instructions with connected flowcharts, see [HOSPIQ_USER_MANUAL.md](./HOSPIQ_USER_MANUAL.md).*
website link : https://hospiq-9f59.onrender.com/

---

## 1. Executive Summary

Hospitals manage patient records across fragmented departmental sources (Registration, Laboratory, Pharmacy, Radiology, Ward Nursing, Appointments, Inpatient, and Billing). Fragmentation causes duplicate profiles, conflicting measurements, missing fields, and clinical safety risks.

**HOSPIQ** unifies all departmental data into a persistent **SQLite database (`32` seeded patients across `20` ORM tables)**, detects discrepancies in real time, runs grounded multi-agent document generation with **7 deterministic validation checks (`CHK-01` to `CHK-07`)**, and enforces strict **7-role RBAC governance** with immutable audit logging.

---

## 2. Multi-Layered Application Architecture

```text
[Layer 1: Security & Identity Gateway]
   ├── Two-Step Verification (2FA / 6-Digit Challenge + Auto-Fill Demo Code)
   └── Session Entry & Exit Audit Logging (LOGIN_ENTRY, LOGOUT_EXIT, Duration)
           │
[Layer 2: Role-Adaptive Interface & RBAC]
   ├── 7 Hospital Roles (Doctor, Admin, Paramedic, Nurse, Pharmacist, Radiologist, Patient)
   └── Guarded 3-Step EMS Break-Glass Protocol + Physician Co-Sign Loop
           │
[Layer 3: Agentic Clinical Core]
   ├── Searchable AI Workflow Hub (ID, UHID, or Name -> Instant Patient Preview)
   ├── 6 Grounded Report Types + Multilingual Patient Education (EN/TE/HI/TA/KN)
   └── 7-Point Validation Agent + Mandatory Physician Attestation & FHIR JSON Export
           │
[Layer 4: Multi-Format Data Ingestion & Live SQLite Sync]
   ├── CSV, XLSX/XLS, JSON, TXT, PDF, Recursive ZIP & Images (3-Tier OCR)
   └── Fuzzy Patient Matching, Unknown Patient Fallback & Side-by-Side Uploader Preview
           │
[Layer 5: Provenance, Alerts & Governance]
   ├── Cross-Department Conflict Detection -> Clinical Alerts -> Human Review Sign-Off
   └── Append-Only Audit Trail & Live Dashboard Metrics
```

---

## 3. Core Capabilities

1. **Multi-Format Upload & Live DB Sync (`Uploads & DB Sync`):** Supports `.csv`, `.xlsx`, `.xls`, `.json`, `.txt`, `.pdf`, `.zip`, `.jpg`, `.jpeg`, `.png`, `.tiff`, `.tif`, and `.webp` with flexible header mapping, 3-tier OCR (`pytesseract` -> Windows OCR -> vision fallback), fuzzy name/DOB matching, conflict flagging, and instant right-side **Matched Patient & Uploader Details** preview.
2. **Searchable AI Workflow Hub (`AI Workflow Hub`):** Search any patient by ID, Hospital UHID, or Name, inspect live completeness and department records before running agents, generate 6 clinical report types, inspect the 7-point safety scorecard, and export FHIR JSON.
3. **Guarded Paramedic Break-Glass & Live EMS Logs:** Paramedics are scoped to acute handover drafts (`Clinical Summary`, `Patient Visit Summary`, `Patient Timeline`) staged for Doctor Review; locked `Approved` and Physician-only documents cannot be overwritten. Life-critical Break-Glass overrides require a 3-step verification (`Condition` + `15+ char justification` + `Patient ID` + `EMS PIN 9110` + attestation), immediately log to `Audit Trail` and `Paramedic Dashboard`, and raise a Critical Alert for Physician Co-Sign.
4. **Alerts & Human Review (`Clinical Alerts` & `Human Review`):** Conflicting values across departments create structured alerts that clinicians can investigate and route through Doctor/Admin correction sign-off.
5. **7-Role RBAC & Immutable Audit Trail (`Audit Trail`):** Role checks are enforced both on screen and in FastAPI routes (`403 Forbidden` for unauthorized actions, `Patient` strictly read-only on `P001`).

---

## 4. Demo Login Accounts (2-Step Verification Enabled)

| Role | Username | Password | Scope |
| :--- | :--- | :--- | :--- |
| **Doctor** | `doctor.smith` | `DoctorPass123!` | Full uploads, AI generation, Approve/Reject, Co-Sign Break-Glass overrides |
| **Hospital Administrator** | `admin.hospiq` | `AdminPass123!` | Full uploads, batch DB sync, Human Review sign-off, Master Audit Trail |
| **Paramedic** | `paramedic.alex` | `ParamedicPass123!` | Triage notes, acute handovers, 3-step Break-Glass (PIN `9110`) |
| **Nurse** | `nurse.clara` | `NursePass123!` | Nursing vitals (`CSV`/`XLSX`) & notes, Alerts, personal Audit Trail |
| **Pharmacist** | `pharm.david` | `PharmPass123!` | Pharmacy medication uploads (`JSON`/`CSV`/`XLSX`), Rx & alerts |
| **Radiologist** | `rad.elena` | `RadPass123!` | Radiology report uploads (`PDF`/`TXT`/`JPG`/`PNG`), imaging & alerts |
| **Patient** | `patient.ravi` | `PatientPass123!` | Read-only personal `My Health Record` (`P001`) & approved `My Documents` |

---

## 5. Run Locally

```bash
pip install -r requirements.txt
npm --prefix frontend install
npm --prefix frontend run build
python run.py
```

- **Web App:** `http://127.0.0.1:8000`
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

---

## 6. Cloud Deployment (GitHub + Render)

HOSPIQ includes production-ready [`Dockerfile`](./Dockerfile), [`render.yaml`](./render.yaml), and [`Procfile`](./Procfile) configurations:

1. Push updates to GitHub (`main` branch).
2. Connect the repository on **[Render](https://dashboard.render.com)** using **Docker** runtime (or Blueprint via `render.yaml`) with Health Check Path `/api/health`.
3. Optionally add `GEMINI_API_KEY` or `OPENAI_API_KEY` under Render **Environment** for cloud LLM enhancement.
4. Run automated checks anytime with `pytest`.
