import re
from datetime import datetime
from typing import Optional, Dict, Any


def normalize_date(date_str: Optional[str]) -> Optional[str]:
    """Standardizes heterogeneous date formats (DD/MM/YYYY, DD-MM-YYYY, DD-Mon-YYYY, ISO) into YYYY-MM-DD."""
    if not date_str:
        return None
    date_str = str(date_str).strip()
    if not date_str or date_str.lower() in ("none", "null", "nan", "n/a", "nat", ""):
        return None

    # Strip time component like "24-Nov-2026 18:30" when matching date
    date_formats = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d-%b-%Y",
        "%d/%b/%Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d/%B/%Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%d-%b-%Y %H:%M",
        "%d/%m/%Y %H:%M",
    ]

    for fmt in date_formats:
        try:
            parsed = datetime.strptime(date_str, fmt)
            return parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Try DD-Mon-YYYY embedded in longer timestamp string
    mon_match = re.search(r'(\d{1,2})[-/\s]([A-Za-z]{3,9})[-/\s](\d{4})', date_str)
    if mon_match:
        d, mon, y = mon_match.groups()
        for mfmt in ("%d-%b-%Y", "%d-%B-%Y"):
            try:
                parsed = datetime.strptime(f"{int(d):02d}-{mon}-{y}", mfmt)
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                continue

    # Try regex extraction for YYYY-MM-DD
    match = re.search(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', date_str)
    if match:
        y, m, d = match.groups()
        if 1 <= int(m) <= 12 and 1 <= int(d) <= 31:
            return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"

    # Try regex extraction for DD/MM/YYYY or DD-MM-YYYY
    match_dmy = re.search(r'(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})', date_str)
    if match_dmy:
        p1, p2, y = match_dmy.groups()
        # Prefer DD/MM/YYYY if valid, fallback to MM/DD/YYYY if p2 > 12
        if int(p2) <= 12 and int(p1) <= 31:
            return f"{int(y):04d}-{int(p2):02d}-{int(p1):02d}"
        if int(p1) <= 12 and int(p2) <= 31:
            return f"{int(y):04d}-{int(p1):02d}-{int(p2):02d}"

    return date_str


def normalize_phone(phone_str: Optional[str]) -> Optional[str]:
    """Standardizes phone numbers by stripping formatting."""
    if not phone_str:
        return None
    raw = str(phone_str).strip()
    if not raw or raw.lower() in ("none", "null", "nan", "n/a"):
        return None
    phone_clean = re.sub(r'[^\d+]', '', raw)
    if len(phone_clean) == 10 and not phone_clean.startswith("+"):
        return f"+91-{phone_clean[:5]}-{phone_clean[5:]}"
    return phone_clean if phone_clean else raw


def normalize_gender(gender_str: Optional[str]) -> str:
    """Normalizes gender values to Male, Female, Other, or Unknown."""
    if not gender_str:
        return "Unknown"
    g = str(gender_str).strip().lower()
    if g in ("m", "male", "man", "1", "boy"):
        return "Male"
    elif g in ("f", "female", "woman", "2", "girl"):
        return "Female"
    elif g in ("o", "other", "non-binary", "transgender", "3"):
        return "Other"
    return "Unknown"


FIELD_SYNONYMS = {
    "patient_id": ["patient_id", "patientid", "pat_id", "pid", "mrn", "uhid", "reg_id", "registration_id", "op_no", "id", "patient id", "patient_no", "hospital_id"],
    "first_name": ["first_name", "firstname", "fname", "given_name"],
    "last_name": ["last_name", "lastname", "lname", "surname", "family_name"],
    "full_name": ["full_name", "fullname", "patient_name", "name", "pt_name", "patient"],
    "dob": ["dob", "date_of_birth", "birth_date", "birthdate", "born", "date of birth"],
    "age": ["age", "patient_age", "yrs", "years"],
    "gender": ["gender", "sex"],
    "contact_phone": ["contact_phone", "phone", "phone_number", "contact_number", "mobile", "telephone", "cell", "contact"],
    "email": ["email", "e-mail", "email_address"],
    "address": ["address", "residence", "residential_address", "home_address", "city"],
    "blood_group": ["blood_group", "bloodgroup", "blood_type", "abo_rh", "blood"],
    "allergies": ["allergies", "allergy", "known_allergies", "drug_allergies"],
    "chronic_conditions": ["chronic_conditions", "diagnosis", "conditions", "primary_diagnosis", "comorbidities", "clinical_notes"],
    "test_name": ["test_name", "lab_test", "test", "investigation", "parameter"],
    "result_value": ["result_value", "result", "value", "reading", "outcome"],
    "unit": ["unit", "units", "uom"],
    "reference_range": ["reference_range", "ref_range", "normal_range"],
    "report_date": ["report_date", "test_date", "study_date", "date", "visit_date"],
    "medicine_name": ["medicine_name", "medication", "drug_name", "drug", "medicine", "rx"],
    "strength": ["strength", "concentration", "power"],
    "dosage": ["dosage", "dose"],
    "frequency": ["frequency", "schedule", "sig"],
    "duration": ["duration", "days"],
    "route": ["route", "administration_route"],
    "imaging_type": ["imaging_type", "modality", "scan_type", "procedure", "study"],
    "body_part": ["body_part", "region", "anatomy"],
    "report_findings": ["report_findings", "findings", "radiology_findings", "observation", "observations"],
    "impression": ["impression", "conclusion", "summary"],
    "vital_bp": ["vital_bp", "bp", "blood_pressure", "b.p", "b_p", "blood pressure"],
    "vital_pulse": ["vital_pulse", "pulse", "heart_rate", "hr", "pulse_rate", "pr"],
    "vital_temp": ["vital_temp", "temperature", "temp", "body_temp"],
    "vital_resp_rate": ["vital_resp_rate", "resp_rate", "respiratory_rate", "rr"],
    "vital_spo2": ["vital_spo2", "spo2", "oxygen_saturation", "o2_sat"],
    "nurse_notes": ["nurse_notes", "nursing_notes", "triage_notes", "notes", "clinical_note"],
    "amount": ["amount", "charge", "fee", "cost", "total_amount"],
    "payment_status": ["payment_status", "bill_status"]
}

# Columns representing quantitative lab panels directly inside wide CSV/Excel tables
LAB_METRIC_COLUMN_MAP = {
    "hb": ("Haemoglobin", "g/dL", "11.5 - 16.0 (F) / 14.0 - 17.5 (M)", lambda v: v < 11.5 or v > 18.0),
    "hemoglobin": ("Haemoglobin", "g/dL", "11.5 - 16.0 (F) / 14.0 - 17.5 (M)", lambda v: v < 11.5 or v > 18.0),
    "haemoglobin": ("Haemoglobin", "g/dL", "11.5 - 16.0 (F) / 14.0 - 17.5 (M)", lambda v: v < 11.5 or v > 18.0),
    "hba1c": ("HbA1c", "%", "4.0 - 5.6", lambda v: v >= 6.5),
    "wbc": ("Total WBC Count", "/cumm", "4,000 - 11,000", lambda v: v < 4000 or v > 11000),
    "platelets": ("Platelet Count", "Lakhs/cumm", "1.50 - 4.50", lambda v: v < 1.5 if v < 50 else v < 150000),
    "rbc": ("Total RBC Count", "Millions/cumm", "4.0 - 5.5", lambda v: v < 3.8 or v > 6.0),
    "fbs": ("Fasting Blood Glucose", "mg/dL", "70 - 100", lambda v: v < 65 or v > 125),
    "glucose": ("Blood Glucose", "mg/dL", "70 - 140", lambda v: v > 140),
    "creatinine": ("Serum Creatinine", "mg/dL", "0.6 - 1.3", lambda v: v > 1.3),
    "esr": ("ESR (Erythrocyte Sedimentation Rate)", "mm 1st hour", "0 - 20", lambda v: v > 20),
    "crp": ("C-Reactive Protein (CRP)", "mg/L", "Up to 10 mg/L", lambda v: v > 10),
    "cholesterol": ("Total Cholesterol", "mg/dL", "< 200", lambda v: v > 200),
}


def normalize_record_dict(raw_data: Dict[str, Any]) -> Dict[str, Any]:
    """Maps varied raw dictionary keys (e.g. dob/date_of_birth, bp/blood_pressure, hb/hemoglobin) to canonical keys."""
    normalized: Dict[str, Any] = {}
    lower_map: Dict[str, Any] = {}
    for k, v in raw_data.items():
        if v is None:
            continue
        clean_k = str(k).strip().lower()
        clean_underscore = re.sub(r'[\s\-]+', '_', clean_k)
        lower_map[clean_k] = v
        lower_map[clean_underscore] = v

    for canonical, synonyms in FIELD_SYNONYMS.items():
        for syn in synonyms:
            syn_u = syn.replace(" ", "_")
            val = lower_map.get(syn) if syn in lower_map else lower_map.get(syn_u)
            if val is not None and str(val).strip() != "":
                normalized[canonical] = val
                break

    # Retain non-mapped fields under their original cleaned keys
    for k, v in raw_data.items():
        if v is None:
            continue
        clean_k = re.sub(r'[\s\-]+', '_', str(k).strip().lower())
        if clean_k not in normalized:
            normalized[clean_k] = v

    # Extract embedded lab metric columns (e.g., csv with columns patient_name, hb, glucose)
    inline_labs = []
    for col_key, (canonical_test, unit, ref_range, abn_fn) in LAB_METRIC_COLUMN_MAP.items():
        if col_key in lower_map and lower_map[col_key] is not None and str(lower_map[col_key]).strip() != "":
            raw_val = str(lower_map[col_key]).strip()
            num_m = re.search(r'([0-9]+(?:\.[0-9]+)?)', raw_val.replace(",", ""))
            is_abn = False
            if num_m:
                try:
                    is_abn = bool(abn_fn(float(num_m.group(1))))
                except Exception:
                    is_abn = False
            inline_labs.append({
                "test_name": canonical_test,
                "result_value": raw_val,
                "unit": unit,
                "reference_range": ref_range,
                "is_abnormal": is_abn,
            })
    if inline_labs:
        normalized["_inline_labs"] = inline_labs

    # Compose full_name from first_name + last_name if missing
    if not normalized.get("full_name") and (normalized.get("first_name") or normalized.get("last_name")):
        normalized["full_name"] = f"{normalized.get('first_name') or ''} {normalized.get('last_name') or ''}".strip()

    # Post-process standard types
    if "dob" in normalized and normalized["dob"]:
        normalized["dob"] = normalize_date(str(normalized["dob"]))
    if "gender" in normalized and normalized["gender"]:
        normalized["gender"] = normalize_gender(str(normalized["gender"]))
    if "contact_phone" in normalized and normalized["contact_phone"]:
        normalized["contact_phone"] = normalize_phone(str(normalized["contact_phone"]))
    if "patient_id" in normalized and normalized["patient_id"]:
        normalized["patient_id"] = str(normalized["patient_id"]).strip().upper()
    if "full_name" in normalized and normalized["full_name"]:
        normalized["full_name"] = re.sub(r'\s+', ' ', str(normalized["full_name"])).strip()

    return normalized
