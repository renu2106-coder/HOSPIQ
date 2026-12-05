# HOSPIQ User Guide & Connected System Manual

**Agentic Hospital Management System — Multi-Agent AI Integration, Documentation & Validation**

Welcome to **HOSPIQ**! This manual is written in simple, everyday language for **everyone** — doctors, nurses, pharmacists, radiologists, paramedics, hospital administrators, patients, students, and academic reviewers — even if you have never used hospital software before.

Think of HOSPIQ as a **smart digital assistant for a whole hospital**. Normally, patient information gets scattered across paper slips, PDF lab reports, Excel sheets, X-ray notes, and pharmacy records. HOSPIQ brings all of those pieces into **one single, safe place**, checks for mistakes automatically, lets AI draft clear medical summaries in seconds, and asks a real clinician to approve the final document before anyone relies on it.

---

## Table of Contents

1. [What Problem Does HOSPIQ Solve?](#1-what-problem-does-hospiq-solve)
2. [How Everything Connects (Big-Picture Flowchart)](#2-how-everything-connects-big-picture-flowchart)
3. [Getting Started: Logging In Safely](#3-getting-started-logging-in-safely)
4. [The 7 Hospital Roles (Who Can Do What?)](#4-the-7-hospital-roles-who-can-do-what)
5. [Tour of the Navigation Sidebar](#5-tour-of-the-navigation-sidebar)
6. [How Uploading Any File Updates the Whole System Automatically](#6-how-uploading-any-file-updates-the-whole-system-automatically)
7. [How to Search a Patient and Create an AI Summary (AI Workflow Hub)](#7-how-to-search-a-patient-and-create-an-ai-summary-ai-workflow-hub)
8. [How Conflicting Data Gets Caught and Fixed (Alerts & Human Review)](#8-how-conflicting-data-gets-caught-and-fixed-alerts--human-review)
9. [Viewing Patient Records, Documents, Dashboard & Audit Trail](#9-viewing-patient-records-documents-dashboard--audit-trail)
10. [Practice Patients Already Inside the System (Try These First!)](#10-practice-patients-already-inside-the-system-try-these-first)
11. [Common Questions & Quick Troubleshooting](#11-common-questions--quick-troubleshooting)
12. [Quick Technical & Cloud Deployment Reference](#12-quick-technical--cloud-deployment-reference)

---

## 1. What Problem Does HOSPIQ Solve?

In a busy hospital, one patient often has records in five different departments, and each department types the patient's name slightly differently:
- **Front Desk Registration** writes `"Ravi Kumar"`
- **Laboratory** types `"R. Kumar"` with Hemoglobin `10.2 g/dL`
- **Pharmacy** types `"Ravi K."`
- **Nursing Ward** writes `"RAVI KUMAR"` with blood pressure `140/90`
- **Emergency Desk** records blood pressure `160/100`

Without a connected system, staff spend hours hunting for files, miss dangerous allergies, or accidentally prescribe the wrong medicine.

### How HOSPIQ Connects Scattered Departments Into One Record

```mermaid
flowchart LR
    D1["Registration Desk - Ravi Kumar"] -->|"Smart Name and ID Matching"| M["Unified Patient Engine"]
    D2["Laboratory Sheet - R. Kumar"] -->|"Reads Lab Values"| M
    D3["Pharmacy File - Ravi K."] -->|"Reads Prescriptions"| M
    D4["Nursing Notes - RAVI KUMAR"] -->|"Reads Vitals"| M
    D5["Radiology Scan - PDF or Image"] -->|"3-Tier OCR Text Reading"| M

    M -->|"Merges Safely Into One Chart"| UNI[("Single Patient Profile - P001 Ravi Kumar")]
    M -->|"Spots Mismatched Readings"| FLAG["Flags Conflict in Clinical Alerts"]
```

**In short, HOSPIQ protects patients in four simple ways:**
1. **Unifies scattered records:** Reads PDFs, Excel sheets, CSV tables, text notes, JSON files, scanned images, and ZIP folders, then matches variations of a patient's name and birth date into **one profile**.
2. **Shows live upload feedback:** The moment someone uploads a file, HOSPIQ shows **who uploaded it** and **which patient's record just updated** right next to the upload box.
3. **Guards patient safety:** Before AI prepares any clinical report, a **7-point safety checker** makes sure dates are real, required details exist, conflicting readings are flagged, and the AI never invents medicines that are not in the patient's chart.
4. **Keeps humans in charge:** AI drafts the summary, but **only an authorized clinician (like a Doctor)** approves and signs off on it. Every single action is written down in an **Audit Trail**.

---

## 2. How Everything Connects (Big-Picture Flowchart)

Before clicking anything, look at the master map below. It shows how every screen in HOSPIQ connects to the next step in one continuous safety loop.

```mermaid
flowchart LR
    U(["Hospital Staff or Patient"]) -->|"Step 1: 2-Step Login"| L["Security Gateway and Role Check"]
    L -->|"Hospital Staff"| UP["Uploads and DB Sync"]
    L -->|"Doctor or Clinical Staff"| HUB["AI Workflow Hub"]
    L -->|"Patient Read-Only"| PT["My Health Record and My Documents"]

    UP -->|"Reads PDF, Image, Excel, CSV, Text, ZIP"| DB[("Central Hospital Database - 32 Patients")]
    UP -->|"Instant Right-Side Preview"| WHO["Shows Who Uploaded and Matched Patient"]

    DB -->|"Finds Mismatched Numbers"| AL["Clinical Alerts"]
    AL -->|"Staff Submits Fix"| HR["Human Review - Doctor or Admin Sign-Off"]
    HR -->|"Approved Correction"| DB

    DB -->|"Live Search by ID, UHID, or Name"| HUB
    HUB -->|"Drafts Summary + Runs 7 Safety Checks"| DOC["Doctor Approval or Paramedic Emergency Issue"]
    DOC -->|"Final Approved Report"| CD["Clinical Documents and Patient View"]
    CD -->|"Shared Read Access"| PT

    L -.->|"Logs Login"| AU["Audit Trail"]
    UP -.->|"Logs Uploader and File"| AU
    DOC -.->|"Logs Approval Decision"| AU
    HR -.->|"Logs Record Updates"| AU
```

> **In simple words:** Whatever enters through **`Uploads & DB Sync`** saves directly into the **`Central Hospital Database`**, which immediately refreshes **`Dashboard`**, **`Patient Records`**, **`Clinical Alerts`**, and **`AI Workflow Hub`** — and every step is recorded in the **`Audit Trail`**.

---

## 3. Getting Started: Logging In Safely

HOSPIQ opens at **`http://127.0.0.1:8000`** when running on your computer (or at your cloud web link after deployment).

Just like online banking, HOSPIQ uses **2-Step Verification** so unauthorized people cannot open private medical records. For easy testing and demonstrations, HOSPIQ includes a one-click auto-fill button so you do not have to wait for a text message.

### Login Flowchart

```mermaid
flowchart TD
    A(["Open HOSPIQ in Browser"]) --> B["Pick a Demo Role Card OR Type Username and Password"]
    B --> C["Click Continue to 2-Step Verification"]
    C --> D["6-Digit Security Code Screen Appears"]
    D --> E["Click One-Click Auto-Fill Code"]
    E --> F["Click Verify and Enter HOSPIQ"]
    F --> G{"Which Role Logged In?"}
    G -->|"Patient Account"| H["Opens Read-Only Patient View - My Health Record and My Documents"]
    G -->|"Hospital Staff Role"| I["Opens Staff Workspace Tailored to Your Role"]
```

### Step-by-Step Instructions
1. Open HOSPIQ in your browser.
2. Under the login box, either type a username and password **or click one of the 7 quick-select role cards**.
3. Click **`Continue to 2-Step Verification`**.
4. Click **`⚡ One-Click Auto-Fill Code`** (this automatically types the active 6-digit security code, such as `849204`).
5. Click **`Verify & Enter HOSPIQ`**.
6. To switch users at any time, click **`Logout`** at the top-right corner of the screen.

### Ready-to-Use Demo Accounts

| Role | Username | Password | Best Used To Try... |
| :--- | :--- | :--- | :--- |
| **Doctor** | `doctor.smith` | `DoctorPass123!` | Uploading medical files, running AI summaries, approving reports & corrections |
| **Hospital Administrator** | `admin.hospiq` | `AdminPass123!` | Full database sync, system oversight, Human Review & Audit Trail |
| **Paramedic** | `paramedic.alex` | `ParamedicPass123!` | Drafting acute field handovers & using guarded 3-Step Break-Glass Emergency Override |
| **Nurse** | `nurse.clara` | `NursePass123!` | Uploading vitals spreadsheets (`CSV`/`XLSX`) & clinical notes |
| **Pharmacist** | `pharm.david` | `PharmPass123!` | Uploading prescription & medication files (`JSON`/`CSV`/`XLSX`) |
| **Radiologist** | `rad.elena` | `RadPass123!` | Uploading scan/imaging reports (`PDF`, `TXT`, `JPG`/`PNG`) |
| **Patient (`Ravi Kumar - P001`)** | `patient.ravi` | `PatientPass123!` | Viewing your own personal health summary safely in read-only mode |

---

## 4. The 7 Hospital Roles (Who Can Do What?)

Not everyone in a hospital should be allowed to edit everything. For example, a patient should be able to **read** their discharge instructions, but **never delete or upload fake lab results**. A pharmacist manages medicines, while a radiologist handles imaging scans.

HOSPIQ enforces these rules **both on the screen** (by hiding restricted buttons) **and inside the server** (blocking unauthorized requests with `403 Forbidden`).

```mermaid
flowchart LR
    subgraph StaffRoles["7 Login Accounts"]
        AD["Hospital Administrator"]
        DR["Doctor"]
        NU["Nurse"]
        PM["Paramedic"]
        PH["Pharmacist"]
        RD["Radiologist"]
        PT["Patient - Ravi Kumar P001"]
    end

    subgraph Capabilities["Connected Permissions"]
        ALLUP["Upload All File Types + Full Automated Database Sync"]
        DEPTUP["Upload Allowed Department Files Only"]
        AI["Run AI Workflow Hub Agents"]
        SIGN["Approve Documents and Co-Sign Emergency Overrides"]
        EMER["Guarded 3-Step Break-Glass Override"]
        AUD["View Audit Trail and Live EMS Logs"]
        READP["Read-Only View of Own Chart and Approved Documents"]
    end

    PT -->|"Strictly Scoped to P001"| READP

    AD --> ALLUP
    AD --> SIGN
    AD --> AUD

    DR --> ALLUP
    DR --> AI
    DR --> SIGN
    DR --> AUD

    NU -->|"Vitals CSV, XLSX, Notes"| DEPTUP
    NU --> AUD

    PM -->|"Emergency Triage Notes and Vitals"| DEPTUP
    PM --> EMER
    PM --> AUD

    PH -->|"Pharmacy JSON, CSV, XLSX"| DEPTUP
    RD -->|"Imaging PDF, TXT, JPG, PNG"| DEPTUP
```

### Quick Permission Table in Plain English

| What Can They Do? | Doctor | Admin | Nurse | Paramedic | Pharmacist | Radiologist | Patient (`P001`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **View all patients** | Yes | Yes | Yes | Yes (Emergency focus) | Yes (Rx focus) | Yes (Imaging focus) | Own record only |
| **Upload clinical files** | All types | All types | Vitals & notes | Triage & notes | Medications only | Imaging only | Blocked (`403`) |
| **Run `Full Automated Database Sync`** | Yes | Yes | No | No | No | No | Blocked |
| **Draft/Generate AI documents** | All types | All types | No | Acute handovers only | No | No | Cannot generate |
| **Approve final clinical documents** | Yes | Yes | Cannot approve final discharge | Guarded 3-Step Break-Glass only | No | No | Read approved only |
| **Approve `Human Review` fixes** | Yes | Yes | Submit only | Submit only | Submit only | Submit only | Hidden |
| **View `Audit Trail`** | Yes | Yes | Yes | Yes | Hidden | Hidden | Hidden |

---

## 5. Tour of the Navigation Sidebar

Once you log in, look at the **left navigation bar** under the title **`Agentic Hospital Management System`** (*subtitle: `Multi-Agent AI Integration, Documentation & Validation`*). Clicking any item switches your screen immediately without losing data.

- **`AI Workflow Hub`** — Your smart workspace to search any patient, preview their chart, choose a report type, and generate an AI-drafted summary with safety checks.
- **`Dashboard`** — Live hospital overview showing patient counts, completeness status, alert counts, and database activity.
- **`Patient Records`** *(shown as **`My Health Record`** for Patients)* — Unified patient directory with demographics, allergies, vitals, lab tests, scans, medications, and clinical notes.
- **`Clinical Documents`** *(shown as **`My Documents`** for Patients)* — Library of generated medical reports and approval statuses.
- **`Uploads & DB Sync`** *(hidden for Patients)* — Upload files or paste report text to update the main database automatically and inspect matched patient details side-by-side.
- **`Clinical Alerts`** *(hidden for Patients)* — Warnings created when two hospital departments report conflicting values (such as different blood pressure readings).
- **`Human Review`** *(hidden for Patients)* — Queue where proposed record corrections wait for a **Doctor** or **Hospital Administrator** to sign off.
- **`Audit Trail`** *(visible to Hospital Administrator, Doctor, Nurse, Paramedic)* — Activity log recording who logged in, who uploaded what, and who approved every document.
- **Top Bar **`Tutorial`** button** — Opens a helpful built-in walkthrough right inside the screen whenever you want a quick reminder.

---

## 6. How Uploading Any File Updates the Whole System Automatically

In basic apps, uploading a file only stores an attachment on disk without changing patient charts. In HOSPIQ, uploading a file **reads the medical contents automatically, updates the SQLite database right away, and displays who uploaded it alongside the matched patient**.

### Automated Upload-to-Database Flowchart

```mermaid
flowchart TD
    START(["Open Uploads and DB Sync"]) --> CHOICE{"How Do You Want to Add Data?"}
    CHOICE -->|"Select a File"| FILE["Upload Report File - CSV, XLSX, JSON, TXT, PDF, Image, or ZIP"]
    CHOICE -->|"Copy and Paste"| PASTE["Paste Digitalized Report Text"]

    FILE --> OPT["Choose Department, Optional Target Patient, Keep Auto-Sync Checked"]
    PASTE --> OPT

    OPT --> READ{"Which File Format?"}
    READ -->|"CSV or Excel"| PAR1["Spreadsheet Parser maps headers like name, dob, bp, hb"]
    READ -->|"JSON or Text"| PAR2["AI Text Extractor pulls demographics, labs, vitals, meds"]
    READ -->|"PDF or Image Scan"| PAR3["3-Tier OCR - Tesseract then Windows OCR then AI Vision"]
    READ -->|"ZIP Archive"| PAR4["Unpacks every inner file recursively and processes each"]

    PAR1 --> NORM["Normalize Dates to YYYY-MM-DD and Gender Labels"]
    PAR2 --> NORM
    PAR3 --> NORM
    PAR4 --> NORM

    NORM --> MATCH{"Can HOSPIQ Identify the Patient?"}
    MATCH -->|"Matches ID, UHID, or Fuzzy Name + DOB"| UPD["Updates Unified Patient Profile in SQLite DB"]
    MATCH -->|"ID or UHID Present but Name Missing"| UNK["Links Safely as Unknown Patient ID instead of 0 records"]
    MATCH -->|"No Identifying Clues Found"| MAN["Hold for Manual Selection in Amber Box"]

    UPD --> CONF{"Do New Readings Disagree With Old Chart?"}
    UNK --> CONF
    CONF -->|"Yes - Example BP 140/90 vs 160/100"| ALRT["Creates Alert in Clinical Alerts"]
    CONF -->|"No Conflict"| OK["Updates Department Record Counts"]

    ALRT --> SIDE["Instant Right-Side Panel Updates Live"]
    OK --> SIDE
    MAN --> SIDE

    SIDE --> SHOW1["Left List + Right Banner Show Uploaded By Name and Role"]
    SIDE --> SHOW2["Green Card Shows Matched Patient Details + One-Click Navigation"]
    SHOW2 --> LIVE["Refreshes Dashboard, Patient Records, Alerts, and Audit Trail"]
```

### Step-by-Step: Uploading a File and Seeing the Live Match

1. Log in as a **Doctor**, **Hospital Administrator**, **Nurse**, **Paramedic**, **Pharmacist**, or **Radiologist**.
2. Click **`Uploads & DB Sync`** in the left sidebar.
3. Choose either:
   - **`Upload Report File`** — select a `.csv`, `.xlsx`, `.xls`, `.json`, `.txt`, `.pdf`, `.zip`, `.jpg`, `.jpeg`, `.png`, `.tiff`, `.tif`, or `.webp` file.
   - **`Paste Digitalized Report Text`** — paste copied clinical report text.
4. Keep **`Auto-Sync to Database`** checked. Optionally choose a **`Department`** and **`Target Patient`** (`Auto-Detect / Create New` handles automatic matching).
5. Submit the upload. *(Hospital Administrators and Doctors can also run **`Full Automated Database Sync`** to batch-sync hospital sources.)*
6. **Check both columns immediately:**
   - **Left side (`Ingested Files` table):** Lists every file along with **`By: <Staff Name> (<Role>)`** so everyone sees who added it.
   - **Right side (`Matched Patient & Uploader Details` panel):** Immediately displays:
     - **`Uploaded By` banner:** Staff name, role, and timestamp.
     - **`Extracted Records` and `Matched Patient` counts:** Confirms real records saved (instead of `0 record(s)`).
     - **Green `Matched Patient Details & Main Database Sync` card:** Shows `patient_id`, `full_name`, `dob`, `contact_phone`, `address`, `allergies`, `chronic_conditions`, `completeness_score`, `open_alerts_count`, and per-department counts.
     - **Quick Jump Buttons:** Click **`View in Patient Records`** or **`Open in AI Workflow Hub ->`** to jump straight to that updated patient.
     - **Amber `Link Patient & Sync to Main DB` form:** Appears automatically whenever a nameless/ID-less scan needs human selection — pick the patient and sync in one click.
     - **`Normalized Text View`:** Shows the readable extracted text so you can verify every line visually.

---

## 7. How to Search a Patient and Create an AI Summary (AI Workflow Hub)

In **`AI Workflow Hub`**, you never have to guess which patient `P001` or `P025` is from memory. Search by **Patient ID**, **Hospital UHID**, or **Name**, verify their live medical chart first, and then run the AI summary pipeline.

### AI Workflow Hub Flowchart

```mermaid
flowchart TD
    H1(["Open AI Workflow Hub"]) --> H2["Type Patient ID, Hospital UHID, or Name"]
    H2 --> H3["Click Search - or click Show All to Reset"]
    H3 --> H4["Click Matching Patient Card"]
    H4 --> H5["Live Snapshot Loads: Completeness %, DOB, Allergies, Labs, Meds, Vitals"]
    H5 --> H6["Confirm Selected Patient for Agent Run"]
    H6 --> H7["Choose Task in Dropdown"]

    H7 --> T1["Prepare Clinical Summary"]
    H7 --> T2["Generate Laboratory Summary"]
    H7 --> T3["Prepare Discharge Summary"]
    H7 --> T4["Generate Patient Education Summary + Pick Language"]
    H7 --> T5["Generate Medication Explanation"]
    H7 --> T6["Generate Patient Timeline"]

    T1 --> H8["Click RUN AGENT"]
    T2 --> H8
    T3 --> H8
    T4 --> H8
    T5 --> H8
    T6 --> H8

    H8 --> H9["AI Reads Unified Database Chart and Writes Draft"]
    H9 --> H10["7-Point Safety Validator Checks Draft"]
    H10 --> H11{"Clinician Reviews VALIDATION RESULT"}

    H11 -->|"Accurate"| DEC1["Click Approve"]
    H11 -->|"Life-Critical Paramedic Emergency Only"| DEC2["Open Unlock Break-Glass Protocol - 3-Step Lock"]
    H11 -->|"Needs Edits"| DEC3["Click Modify and Edit Draft"]
    H11 -->|"Unsafe or Wrong"| DEC4["Click Reject and Fix Source Alerts"]

    DEC3 --> H11
    DEC1 --> SAVE["Saved to Clinical Documents, Patient View, and Audit Trail"]
    DEC2 -->|"Updates Paramedic Dashboard, Audit Trail, and Critical Doctor Co-Sign Alert"| SAVE
    SAVE --> FHIR["Optional: Click Export FHIR JSON"]
```

### Step-by-Step Instructions

1. Click **`AI Workflow Hub`** in the left sidebar.
2. In the search bar (**`Patient ID, Hospital UHID, or Name`**), type a query such as `P001`, `Ravi`, `P032`, or a UHID.
3. Click **`Search`** (or **`Show All`** to view every patient again).
4. Click a matching patient card. **Full live details appear automatically** — Completeness %, DOB, Contact, Allergies, Conditions, department counts, and recent labs/radiology/medications/vitals.
5. Verify the patient under **`Selected Patient for Agent Run`**.
6. Pick one of the 6 tasks from **`Task`**:
   - **`Prepare Clinical Summary`** — Overall summary of visits, vitals, diagnoses, and plan.
   - **`Generate Laboratory Summary`** — Focuses on lab panels, blood tests, and abnormal trends.
   - **`Prepare Discharge Summary`** — Clear instructions and summary for hospital discharge.
   - **`Generate Patient Education Summary`** — Easy-to-read patient guide. Choose **`Language`**: **`English`**, **`Telugu`**, **`Hindi`**, **`Tamil`**, or **`Kannada`**.
   - **`Generate Medication Explanation`** — Explains prescriptions, dosages, and warnings clearly.
   - **`Generate Patient Timeline`** — Step-by-step chronological history of care.
7. Click **`RUN AGENT`**.
8. Read the generated report in **`ClinicalReportViewer`** (raw markdown symbols `#` and `*` are removed automatically) and check the **`VALIDATION RESULT`** box.

### What Do the 7 Automatic Safety Checks Inspect?

| Check Code | Plain-English Meaning | What It Protects Against |
| :--- | :--- | :--- |
| **`CHK-01`** | Patient ID Consistency | Ensures the draft never mixes details from another patient ID. |
| **`CHK-02`** | Required Field Completeness | Verifies important demographics and clinical fields are present. |
| **`CHK-03`** | Date Validity | Makes sure report dates are real and properly ordered. |
| **`CHK-04`** | Conflicting Source Information | Highlights when departments disagree (for example, conflicting blood pressure values). |
| **`CHK-05`** | Unsupported Statements Guard | **Anti-Hallucination Check:** Ensures the AI never invents medicines or claims absent from the database. |
| **`CHK-06`** | Source Traceability | Links medical facts back to their source departments. |
| **`CHK-07`** | Document Structure & Required Sections | Checks that expected medical sections are complete. |

9. **Make Your Decision:** Doctors click **`Approve`**, **`Modify`**, **`Reject`**, or **`Co-Sign Emergency Override`**. Need standard medical data format? Click **`Export FHIR JSON`**.

### Safe Paramedic EMS Handover & 3-Step Break-Glass Protocol

To prevent staff from casually bypassing Doctor approval on routine or Physician-controlled records, HOSPIQ wraps emergency issuance inside a calm, easy-to-follow **3-Step Break-Glass Lock**:

```mermaid
flowchart TD
    P1(["Paramedic Views or Edits Draft"]) --> P2{"Is Document Already Approved or Physician-Controlled?"}
    P2 -->|"Yes - e.g. Discharge Summary or Approved Doc"| P3["Locked - Routine Edits and Break-Glass Disabled"]
    P2 -->|"No - Acute Handover: Clinical, Visit, or Timeline"| P4{"Routine Handover or Life-Critical Emergency?"}
    P4 -->|"Routine Case"| P5["Save Edit cleanly into Pending Doctor Review"]
    P4 -->|"Life-Critical Emergency Only"| P6["Click Unlock Break-Glass Emergency Protocol"]
    P6 --> P7["Step 1: Pick Critical Condition Chip"]
    P7 --> P8["Step 2: Type 15+ Char Justification and Field Vitals"]
    P8 --> P9["Step 3: Confirm Patient ID, EMS PIN 9110, and Attestation"]
    P9 --> P10["Issues Document + Logs Audit Trail + Updates Paramedic Dashboard + Alerts Doctor for Co-Sign"]
```

- **Routine edits & drafts stay safe:** Paramedics can only generate or edit acute handover documents (**`Clinical Summary`**, **`Patient Visit Summary`**, **`Patient Timeline`**), and normal saves wait in **`Pending Doctor Review`**. **`Discharge Summary`**, **`Medication Explanation`**, **`Laboratory Summary`**, and already-approved records stay locked.
- **Full Accountability:** Every Break-Glass issuance immediately updates the **Paramedic Dashboard (`Emergency Break-Glass Logs`)**, writes an **`EMERGENCY_DOCUMENT_ISSUED`** record to the **`Audit Trail`**, and raises a **Critical Alert** so an Attending Doctor clicks **`Co-Sign & Verify Override`** afterward.

---

## 8. How Conflicting Data Gets Caught and Fixed (Alerts & Human Review)

Suppose Nursing uploaded Blood Pressure **`140/90`**, and later Emergency entered **`160/100`**. Instead of quietly erasing either measurement, HOSPIQ saves both, raises a safety warning in **`Clinical Alerts`**, and lets clinicians fix the master chart through **`Human Review`**.

### Conflict-to-Sign-Off Flowchart

```mermaid
flowchart LR
    C1["Two Sources Disagree - Example Lab Hb or BP Values"] --> C2["Opens Warning in Clinical Alerts"]
    C2 --> C3["Staff Filters by Status or Priority and Clicks Investigate"]
    C3 --> C4["Pick Status and Click Save Investigation Note"]
    C3 --> C5["OR Click Submit Correction"]
    C5 --> C6["Enter Verified Value and Click Submit for Physician Sign-off"]
    C6 --> C7["Appears in Human Review Queue"]
    C7 --> C8{"Doctor or Admin Clicks Review and Sign"}
    C8 -->|"Approve"| C9["Updates Unified Database Record and Resolves Alert"]
    C8 -->|"Reject"| C10["Keeps Existing Record and Logs Decision in Audit Trail"]
```

### Step-by-Step Instructions
1. Open **`Clinical Alerts`** from the sidebar.
2. Filter alerts using **`All Statuses`** or **`All Priorities`**.
3. Click **`Investigate`** on any alert.
4. Either update the status (**`Open`**, **`Under Investigation`**, **`Resolution Pending`**, **`Resolved`**, **`Dismissed`**) and click **`Save Investigation Note`**, OR click **`Submit Correction`** and **`Submit for Physician Sign-off`**.
5. Logged in as a **Doctor** or **Hospital Administrator**, open **`Human Review`**, click **`Review & Sign`**, and choose **`Approve`** or **`Reject`**.

---

## 9. Viewing Patient Records, Documents, Dashboard & Audit Trail

- **`Dashboard`:** Live totals fetched directly from SQLite (`backend/database/hospiq.db`) — never static mock cards. Every file upload or approval changes Dashboard counts immediately.
- **`Patient Records` (`My Health Record` for Patient):** Unified view of demographics, allergies, chronic conditions, vitals, labs, radiology reports, medications, and clinical notes. `patient.ravi` sees **only `P001` (Ravi Kumar)**.
- **`Clinical Documents` (`My Documents` for Patient):** View generated documents and approval status (`Approved`, pending drafts, etc.). Patients see **only approved documents**.
- **`Audit Trail`:** Security log for **Hospital Administrators**, **Doctors**, **Nurses**, and **Paramedics** recording logins, uploads (including uploader name & role), document approvals, and correction sign-offs.

---

## 10. Practice Patients Already Inside the System (Try These First!)

HOSPIQ includes **32 preloaded synthetic patients** (`P001` through `P032`) stored across **20 SQLite database tables** (`backend/database/hospiq.db`):

- **`P001` to `P015`:** Core multi-department patients — **`P001` (`Ravi Kumar`)** demonstrates cross-department name matching (`Ravi Kumar`, `R. Kumar`, `Ravi K.`, `RAVI KUMAR`) and patient portal access (`patient.ravi`).
- **`P016` to `P020`:** Real-time diagnostic investigation cases.
- **`P021` to `P032`:** Extended multi-specialty cases ending with **`P032` (`Meenakshi Sundaram`)**, great for testing Cardiology, Lab, Nursing, Pharmacy, and Radiology workflows.

### Quick 2-Minute Guided Demonstration
1. Log in as **`Doctor`** (`doctor.smith`).
2. Open **`AI Workflow Hub`**, search **`P001`** or **`P032`**, click the patient card, and review the live medical preview.
3. Choose **`Generate Patient Education Summary`**, pick **`Telugu`** or **`Hindi`**, click **`RUN AGENT`**, inspect the **7 checks**, and click **`Approve`**.
4. Open **`Uploads & DB Sync`**, upload any `.csv`, `.xlsx`, `.json`, `.txt`, `.pdf`, `.jpg`, or `.zip` file, and observe the **right-side panel** instantly showing **who uploaded it** and **which patient's record updated in the main database**.
5. Log out and sign in as **`Patient`** (`patient.ravi`) to demonstrate strict read-only privacy controls.

---

## 11. Common Questions & Quick Troubleshooting

**Q: Why did HOSPIQ name an uploaded patient `Unknown Patient (<ID>)`?**
**A:** When a lab slip or image scan has a `Patient Id` or `UHID` without a printed patient name, HOSPIQ safely creates or links **`Unknown Patient (<ID>)`** instead of losing the data as `0 record(s)`. Staff can update the full name anytime.

**Q: What if an image scan has neither a name nor a patient ID?**
**A:** HOSPIQ saves the scanned text and shows the amber **`Link Patient & Sync to Main DB`** box on the right side of **`Uploads & DB Sync`** so you can attach it to the right patient in one click.

**Q: Why are upload and alert tabs missing when logged in as Ravi Kumar (`patient.ravi`)?**
**A:** That is intentional Role-Based Access Control (RBAC). Patients can only read **`My Health Record`** and **`My Documents`**, and server upload routes return `403 Forbidden`.

**Q: Why can't a Nurse approve final discharge summaries or a Pharmacist upload Radiology scans?**
**A:** Every clinical role is restricted to safe department boundaries so medications cannot be overwritten by imaging files and final physician sign-off remains protected.

**Q: How do I see database updates immediately after uploading?**
**A:** Check the **Matched Patient & Uploader Details** panel on the right side of **`Uploads & DB Sync`**, or click **`View in Patient Records`** / **`Open in AI Workflow Hub ->`**. **`Dashboard`**, **`Clinical Alerts`**, and **`Audit Trail`** also refresh live from SQLite.

---

## 12. Quick Technical & Cloud Deployment Reference

*(For developers, reviewers, and pushing local edits to Render)*

- **Backend & Persistent Database:** FastAPI + SQLite (`backend/database/hospiq.db`, `20` tables, `32` seeded patients, explicit database commits).
- **Frontend:** React + TypeScript + Vite (`frontend/dist/` built and served by FastAPI on `http://127.0.0.1:8000`).
- **OCR Engine:** Automatic 3-tier reader — `pytesseract` -> Windows WinRT OCR -> multimodal vision LLM fallback.
- **Healthcare Standard Export:** **`Export FHIR JSON`** modal in **`AI Workflow Hub`**.
- **Deploying Changes to Render via GitHub:**
  Run these commands in the **`HOSPIQ`** folder to commit your updates and trigger Render auto-deploy:
  ```powershell
  git add .
  git commit -m "Update HOSPIQ live DB sync, RBAC, patient lookup, and connected user manual"
  git -c gc.auto=0 push origin main
  ```
  Then open your Render service dashboard and check the **Events / Logs** tab until the deployment shows **`Live`**.
