"""Hybrid LLM + Deterministic Clinical Text Extraction Skill.

Extracts structured patient demographics, encounters, labs, vitals, medications,
radiology findings, and clinical notes from unstructured .txt, .json, or PDF/OCR text.
"""

import json
import re
from typing import Dict, Any, List, Optional
from backend.services.llm_service import query_llm


EXTRACTION_SYSTEM_PROMPT = (
    "You are a clinical HL7/EHR data extractor. Given raw clinical text or JSON notes, "
    "return ONLY valid JSON with this schema: "
    '{"patient": {"patient_id": null, "full_name": null, "dob": null, "age": null, "gender": null, "contact_phone": null, "blood_group": null, "allergies": null, "chronic_conditions": null}, '
    '"labs": [{"test_name": "", "result_value": "", "unit": "", "reference_range": "", "is_abnormal": false, "report_date": ""}], '
    '"vitals": [{"vital_bp": "", "vital_pulse": null, "vital_temp": null, "vital_spo2": null, "recorded_at": "", "nurse_notes": ""}], '
    '"medications": [{"medicine_name": "", "strength": "", "dosage": "", "frequency": "", "duration": "", "prescription_date": ""}], '
    '"radiology": [{"imaging_type": "", "body_part": "", "report_findings": "", "impression": "", "report_date": ""}], '
    '"encounters": [{"appointment_date": "", "department": "", "doctor": "", "reason_for_visit": ""}], '
    '"clinical_notes": ""}. Do not invent values not present in the source.'
)


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned)
    cleaned = re.sub(r'\s*```$', '', cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r'\{.*\}', cleaned, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def llm_extract_clinical_records(text: str, department: Optional[str] = None) -> List[Dict[str, Any]]:
    """Attempts LLM JSON extraction when an LLM provider is active; returns normalized flat records."""
    if not text or len(text.strip()) < 15:
        return []

    prompt = (
        f"Target Department Context: {department or 'General'}\n"
        f"Extract all patient demographics, labs, vitals, medications, radiology, encounters, and clinical notes as JSON:\n\n"
        f"{text[:4500]}"
    )
    res = query_llm(prompt=prompt, system_prompt=EXTRACTION_SYSTEM_PROMPT, max_tokens=900, timeout=6.0)
    if not res.get("success") or not res.get("response"):
        return []

    parsed = _extract_json_block(res["response"])
    if not parsed:
        return []

    pat = parsed.get("patient") or {}
    base_meta = {
        "patient_id": pat.get("patient_id"),
        "full_name": pat.get("full_name"),
        "dob": pat.get("dob"),
        "age": pat.get("age"),
        "gender": pat.get("gender"),
        "contact_phone": pat.get("contact_phone"),
        "blood_group": pat.get("blood_group"),
        "allergies": pat.get("allergies"),
        "chronic_conditions": pat.get("chronic_conditions"),
    }

    records: List[Dict[str, Any]] = []
    for lab in parsed.get("labs") or []:
        if isinstance(lab, dict) and lab.get("test_name"):
            records.append({**base_meta, "department": "Laboratory", **lab, "source_type": "LLM_EXTRACTION"})

    for vit in parsed.get("vitals") or []:
        if isinstance(vit, dict) and any(vit.get(k) for k in ("vital_bp", "vital_pulse", "vital_temp", "vital_spo2", "nurse_notes")):
            records.append({**base_meta, "department": "Nursing", **vit, "source_type": "LLM_EXTRACTION"})

    for med in parsed.get("medications") or []:
        if isinstance(med, dict) and med.get("medicine_name"):
            records.append({**base_meta, "department": "Pharmacy", **med, "source_type": "LLM_EXTRACTION"})

    for rad in parsed.get("radiology") or []:
        if isinstance(rad, dict) and (rad.get("imaging_type") or rad.get("report_findings") or rad.get("impression")):
            records.append({**base_meta, "department": "Radiology", **rad, "source_type": "LLM_EXTRACTION"})

    for enc in parsed.get("encounters") or []:
        if isinstance(enc, dict) and (enc.get("reason_for_visit") or enc.get("department") or enc.get("doctor")):
            records.append({**base_meta, "department": "Appointments", **enc, "source_type": "LLM_EXTRACTION"})

    if not records and (base_meta.get("full_name") or base_meta.get("patient_id") or parsed.get("clinical_notes")):
        records.append({
            **base_meta,
            "department": department or "General",
            "nurse_notes": parsed.get("clinical_notes") or "",
            "source_type": "LLM_EXTRACTION"
        })

    return records
