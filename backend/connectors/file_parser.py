import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
from PIL import Image
from pypdf import PdfReader

from backend.services.llm_service import extract_text_from_image_via_llm
from backend.skills.llm_extraction_skill import llm_extract_clinical_records

try:
    import pdfplumber
    pdfplumber_available = True
except Exception:
    pdfplumber_available = False

try:
    import pytesseract
    pytesseract_available = shutil.which("tesseract") is not None
except Exception:
    pytesseract_available = False


_WIN_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$b64 = [Console]::In.ReadToEnd().Trim()
if (-not $b64) { exit 0 }
$bytes = [Convert]::FromBase64String($b64)
$stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$writer = New-Object Windows.Storage.Streams.DataWriter($stream.GetOutputStreamAt(0))
$writer.WriteBytes($bytes)
$null = $asTaskGeneric.MakeGenericMethod([uint32]).Invoke($null, @($writer.StoreAsync())).Wait(-1)
$stream.Seek(0)

$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) {
    $lang = New-Object Windows.Globalization.Language("en-US")
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
}
if (-not $engine) { exit 0 }
$ocrResult = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
if ($ocrResult -and $ocrResult.Lines) {
    $ocrResult.Lines | ForEach-Object { $_.Text }
} elseif ($ocrResult) {
    Write-Output $ocrResult.Text
}
"""


def _windows_native_ocr(img: Image.Image) -> str:
    """Runs built-in Windows 10/11 WinRT OCR line-by-line when Tesseract binary is absent."""
    if sys.platform != "win32":
        return ""
    try:
        rgb_img = img.convert("RGB")
        buf = BytesIO()
        rgb_img.save(buf, format="PNG")
        b64_payload = base64.b64encode(buf.getvalue()).decode("ascii")
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", _WIN_OCR_SCRIPT],
            input=b64_payload,
            text=True,
            capture_output=True,
            timeout=15,
        )
        if proc.returncode == 0 and proc.stdout and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def _ocr_pil_image(img: Image.Image) -> str:
    """Runs multi-tier OCR on PIL Image: Tesseract -> Windows Native WinRT OCR -> Multimodal LLM Vision."""
    # Tier 1: Tesseract OCR if installed
    if pytesseract_available:
        try:
            txt = pytesseract.image_to_string(img)
            if txt and txt.strip():
                return txt.strip()
        except Exception:
            pass

    # Tier 2: Built-in Windows WinRT OCR (no external binary required on Windows)
    win_txt = _windows_native_ocr(img)
    if win_txt:
        return win_txt

    # Tier 3: Multimodal Vision LLM fallback (Ollama Vision / Gemini / OpenAI if configured)
    try:
        buf = BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        vis_txt = extract_text_from_image_via_llm(buf.getvalue(), mime_type="image/png")
        if vis_txt:
            return vis_txt
    except Exception:
        pass

    return ""


def read_csv_file(file_path: str) -> List[Dict[str, Any]]:
    """Reads CSV file using pandas, cleaning BOM/whitespace headers and returning dicts."""
    df = pd.read_csv(file_path)
    df.columns = [str(c).replace("\ufeff", "").strip() for c in df.columns]
    df = df.where(pd.notnull(df), None)
    return df.to_dict(orient="records")


def _flatten_json_payload(data: Any) -> List[Dict[str, Any]]:
    """Flattens structured, nested, or clinical-text JSON objects into ingestible record dicts."""
    if isinstance(data, list):
        out: List[Dict[str, Any]] = []
        for item in data:
            if isinstance(item, dict):
                out.extend(_flatten_json_payload(item))
        return out

    if not isinstance(data, dict):
        return []

    for list_key in ["records", "patients", "results", "data", "items"]:
        if list_key in data and isinstance(data[list_key], list):
            return _flatten_json_payload(data[list_key])

    # Handle nested patient EHR JSON bundle: {"patient": {...}, "labs": [...], "vitals": [...], ...}
    nested_patient = data.get("patient") if isinstance(data.get("patient"), dict) else {}
    base_meta = {
        k: v for k, v in (nested_patient or data).items()
        if k not in ("labs", "laboratory", "laboratory_records", "vitals", "nursing", "nursing_records",
                     "medications", "pharmacy", "pharmacy_records", "radiology", "radiology_records",
                     "encounters", "appointments", "clinical_notes", "text", "report_text")
        and not isinstance(v, (list, dict))
    }

    flattened: List[Dict[str, Any]] = []
    dept_bucket_map = [
        ("Laboratory", ["labs", "laboratory", "laboratory_records"]),
        ("Nursing", ["vitals", "nursing", "nursing_records"]),
        ("Pharmacy", ["medications", "pharmacy", "pharmacy_records", "prescriptions"]),
        ("Radiology", ["radiology", "radiology_records", "imaging"]),
        ("Appointments", ["encounters", "appointments", "appointment_records"]),
        ("Inpatient", ["inpatient", "inpatient_records", "admissions"]),
    ]

    found_nested = False
    for dept_name, keys in dept_bucket_map:
        for k in keys:
            items = data.get(k)
            if isinstance(items, list) and items:
                found_nested = True
                for item in items:
                    if isinstance(item, dict):
                        flattened.append({**base_meta, "department": item.get("department") or dept_name, **item})

    # If JSON includes unstructured clinical text fields, parse them with LLM/rule extractor too
    text_blob_parts = []
    for tkey in ("clinical_notes", "text", "report_text", "summary", "notes"):
        if isinstance(data.get(tkey), str) and data[tkey].strip():
            text_blob_parts.append(data[tkey].strip())

    if text_blob_parts:
        parsed_text_recs = parse_unstructured_text(
            normalize_document_text("\n".join(text_blob_parts)),
            department=data.get("department"),
        )
        for tr in parsed_text_recs:
            flattened.append({**base_meta, **{k: v for k, v in tr.items() if v is not None}})
        found_nested = found_nested or bool(parsed_text_recs)

    if found_nested:
        return flattened

    return [data]


def read_json_file(file_path: str) -> List[Dict[str, Any]]:
    """Reads JSON file (flat arrays or nested clinical JSON) and normalizes structure."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        data = json.load(f)
    return _flatten_json_payload(data)


def read_excel_file(file_path: str) -> List[Dict[str, Any]]:
    """Reads Excel file (.xlsx, .xls) across sheets using pandas + openpyxl and returns dict rows."""
    sheets = pd.read_excel(file_path, sheet_name=None)
    all_rows: List[Dict[str, Any]] = []
    for _, df in sheets.items():
        if df is None or df.empty:
            continue
        df.columns = [str(c).replace("\ufeff", "").strip() for c in df.columns]
        df = df.where(pd.notnull(df), None)
        all_rows.extend(df.to_dict(orient="records"))
    return all_rows


def extract_txt_text(file_path: str) -> str:
    """Reads plain text file."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def normalize_document_text(text: str) -> str:
    """Normalizes raw text extracted from PDFs, scanned documents, and text files."""
    if not text:
        return ""

    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r'[\u2018\u2019\u201A\u201B]', "'", t)
    t = re.sub(r'[\u201C\u201D\u201E\u201F]', '"', t)
    t = re.sub(r'[\u2013\u2014]', '-', t)
    t = re.sub(r'\u2022|\u25CF|\u25CB|\u25AA', '- ', t)

    t = re.sub(r'(?m)^\s*#{1,6}\s*', '', t)
    t = t.replace('***', '').replace('**', '')
    t = re.sub(r'(?i)page\s+\d+\s+of\s+\d+', '', t)
    t = re.sub(r'(?i)---\s*page\s+\d+\s*---', '', t)
    t = re.sub(r'(?i)scanned with .*', '', t)
    t = re.sub(r'(?i)confidential\s+medical\s+record', '', t)

    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in t.split('\n')]
    normalized_lines = []
    blank_counter = 0
    for line in lines:
        if not line:
            blank_counter += 1
            if blank_counter <= 1:
                normalized_lines.append("")
        else:
            blank_counter = 0
            normalized_lines.append(line)

    return "\n".join(normalized_lines).strip()


def extract_pdf_text(file_path: str) -> str:
    """Extracts text from PDF via pypdf + pdfplumber fallback + OCR/Vision fallback for image pages."""
    text_parts: List[str] = []
    scanned_page_info: List[str] = []

    reader = PdfReader(file_path)
    plumber_pdf = pdfplumber.open(file_path) if pdfplumber_available else None

    try:
        for page_idx, page in enumerate(reader.pages):
            txt = page.extract_text() or ""
            if not txt.strip() and plumber_pdf and page_idx < len(plumber_pdf.pages):
                try:
                    txt = plumber_pdf.pages[page_idx].extract_text() or ""
                except Exception:
                    txt = ""

            if txt and txt.strip():
                text_parts.append(txt.strip())
                continue

            # Scanned PDF page without text layer: extract embedded images and run OCR / Vision
            img_ocr_texts: List[str] = []
            try:
                images = getattr(page, "images", [])
                for img_obj in images:
                    try:
                        pil_img = Image.open(BytesIO(img_obj.data))
                        ocr_txt = _ocr_pil_image(pil_img)
                        if ocr_txt:
                            img_ocr_texts.append(ocr_txt)
                    except Exception:
                        continue
            except Exception:
                pass

            if img_ocr_texts:
                text_parts.append("\n".join(img_ocr_texts))
            else:
                scanned_page_info.append(f"Page {page_idx + 1} (image-only scan)")
    finally:
        if plumber_pdf:
            try:
                plumber_pdf.close()
            except Exception:
                pass

    if text_parts:
        return normalize_document_text("\n\n".join(text_parts))

    fname = Path(file_path).name
    return (
        f"[Scanned Image PDF Detected: {fname} | {len(reader.pages)} page(s)]\n"
        f"Pages inspected: {'; '.join(scanned_page_info) or 'Image-based PDF'}.\n"
        f"Filename Reference: {fname}"
    )


def extract_image_text(file_path: str) -> str:
    """Performs OCR / Vision text extraction on image formats (JPG, PNG, TIFF, WEBP)."""
    try:
        img = Image.open(file_path)
        extracted = _ocr_pil_image(img)
        if extracted:
            return normalize_document_text(extracted)

        return (
            f"[Medical Image File: {Path(file_path).name}]\n"
            f"Dimensions: {img.size[0]}x{img.size[1]} | Mode: {img.mode}\n"
            f"Filename Reference: {Path(file_path).name}"
        )
    except Exception as e:
        return f"[Image Processing Error: {str(e)}]"


LAB_PATTERNS: List[Tuple[str, str, str, str, Any]] = [
    ("Haemoglobin", r'(?i)\b(?:Ha?emoglobin|HGB|Hb)\b(?:\s*[:\-]\s*|\s+)([0-9]+(?:\.[0-9]+)?)\s*(gm%|g/dL|g/dl)?', "gm%", "11.5 - 16.0 (F) / 14.0 - 17.5 (M)", lambda v, g: (v < 13.5 if g == "Male" else v < 11.5) or v > 18.0),
    ("Total RBC Count", r'(?i)\b(?:Total\s+Erythrocyte\s+count\s*\(?RBC\)?|RBC\s+count|Total\s+RBC|RBC)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(Millions/cumm|mill/cumm|M/uL)?', "Millions/cumm", "4.0 - 5.5", lambda v, g: v < 3.8 or v > 6.0),
    ("Total WBC Count", r'(?i)\b(?:Total\s+Leukocyte\s+count\s*\(?WBC\)?|Total\s+WBC\s+count|WBC\s+count|WBC)\b[:\s-]*([0-9,]+(?:\.[0-9]+)?)\s*(/cumm|cumm|cells/cumm|10\^3/uL)?', "/cumm", "4,000 - 11,000", lambda v, g: v < 4000 or v > 11000),
    ("Platelet Count", r'(?i)\b(?:Platelet\s+Count|Platelets)\b[:\s-]*([0-9,]+(?:\.[0-9]+)?)\s*(Lakhs/cumm|LAKHS/CUMM|10\^3/uL|/cumm)?', "Lakhs/cumm", "1.50 - 4.50", lambda v, g: (v < 1.50 or v > 4.50) if v < 50 else (v < 150000 or v > 450000)),
    ("HCT / Hematocrit", r'(?i)\b(?:HCT|Hematocrit|PCV)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "35 - 50", lambda v, g: v < 35 or v > 52),
    ("MCV", r'(?i)\bMCV\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(?:fL|FL)?', "fL", "80 - 100", lambda v, g: v < 80 or v > 100),
    ("MCH", r'(?i)\bMCH\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(?:pg|Pg)?', "Pg", "27 - 32", lambda v, g: v < 27 or v > 33),
    ("MCHC", r'(?i)\bMCHC\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(?:gms?\s*%|g/dL)?', "gms %", "31 - 35", lambda v, g: v < 31 or v > 36),
    ("Neutrophils", r'(?i)\bNeutrophils\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "40 - 75", lambda v, g: v < 35 or v > 78),
    ("Lymphocytes", r'(?i)\bLymphocytes\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "20 - 45", lambda v, g: v < 18 or v > 48),
    ("Monocytes", r'(?i)\bMonocytes\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "1 - 10", lambda v, g: v > 12),
    ("Eosinophils", r'(?i)\bEosinophils\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "1 - 6", lambda v, g: v > 10),
    ("Basophils", r'(?i)\bBasophils\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "0 - 1", lambda v, g: v > 2),
    ("ESR (Erythrocyte Sedimentation Rate)", r'(?i)\b(?:ESR(?:\s*\(Erythrocyte\s*Sedimentation\s*Rate\))?|Erythrocyte\s+Sedimentation\s+Rate)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(?:mm\s*1st\s*hour|mm/hr)?', "mm 1st hour", "0 - 20", lambda v, g: v > 20),
    ("C-Reactive Protein (CRP)", r'(?i)\b(?:C\s*-?\s*Reactive\s+Protein\s*\(?CRP\)?|CRP)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mg/L|mg/dL)?', "mg/L", "Up to 10 mg/L", lambda v, g: v > 10),
    ("Fasting Glucose", r'(?i)\b(?:Fasting\s+(?:Blood\s+)?Glucose|FBS|RBS|Blood\s+Glucose|Glucose)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mg/dL)?', "mg/dL", "70 - 100", lambda v, g: v < 65 or v > 125),
    ("HbA1c", r'(?i)\bHbA1c\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*%?', "%", "4.0 - 5.6", lambda v, g: v >= 6.5),
    ("Serum Creatinine", r'(?i)\b(?:Serum\s+)?Creatinine\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mg/dL)?', "mg/dL", "0.6 - 1.3", lambda v, g: v > 1.3),
    ("Serum Calcium", r'(?i)\b(?:Serum\s+)?Calcium\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mg/dL)?', "mg/dL", "8.5 - 10.5", lambda v, g: v < 8.4 or v > 10.5),
    ("Total Cholesterol", r'(?i)\b(?:Total\s+)?Cholesterol\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mg/dL)?', "mg/dL", "< 200", lambda v, g: v > 200),
    ("Potassium", r'(?i)\bPotassium\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mEq/L|mmol/L)?', "mEq/L", "3.5 - 5.1", lambda v, g: v < 3.5 or v > 5.2),
    ("Sodium", r'(?i)\bSodium\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(mEq/L|mmol/L)?', "mEq/L", "135 - 145", lambda v, g: v < 135 or v > 146),
    ("TSH", r'(?i)\bTSH\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(uIU/mL|mIU/L)?', "uIU/mL", "0.4 - 4.5", lambda v, g: v < 0.4 or v > 4.5),
    ("SGPT (ALT)", r'(?i)\b(?:SGPT|ALT)\b[:\s-]*([0-9]+(?:\.[0-9]+)?)\s*(U/L)?', "U/L", "7 - 56", lambda v, g: v > 56),
]


def _infer_metadata_from_filename(filename: str) -> Dict[str, Optional[str]]:
    """Extracts Patient ID, UHID, or legible Patient Name hints from a report filename."""
    stem = Path(filename).stem
    # Remove timestamp/hash prefixes like "20261130_abcdef_", "media_123456_deadbeef", or UUIDs
    clean = re.sub(r'^(?:\d{8}_\d{6}|media_\d+)_[a-f0-9]+_?', '', stem, flags=re.IGNORECASE)
    clean = re.sub(r'^\d{10,}-[a-f0-9-]+', '', clean)
    clean = re.sub(r'\(\d+\)$', '', clean).strip(" _-.")

    pid_m = re.search(r'\b(P\d{3})\b', clean.upper())
    num_id_m = re.search(r'\b(\d{5,12})\b', clean)
    inferred_id = pid_m.group(1) if pid_m else (num_id_m.group(1) if num_id_m else None)

    clean_words = re.sub(r'[_.\-]+', ' ', clean).strip()
    clean_words = re.sub(r'\b(P\d{3}|\d+|[a-f0-9]{8,})\b', '', clean_words, flags=re.IGNORECASE).strip()
    clean_words = re.sub(
        r'(?i)\b(report|lab|xray|x-ray|scan|mri|pdf|img|image|verify|document|copy|media|test|file|upload|uhid|only|id|mrn|op|rad|radiology|pharmacy|nursing|clinical|triage|ems|bundle|knee|chest|skull|spine|hand|pns|sample|patient|unknown|notes|dx|ct|usg|cbp|cbc|whatsapp|at|am|pm|photo|pic|screenshot)\b',
        '',
        clean_words,
    ).strip()
    clean_words = re.sub(r'\s+', ' ', clean_words).strip()

    inferred_name = clean_words if len(clean_words) >= 3 and sum(c.isalpha() for c in clean_words) >= 3 else None
    return {"patient_id": inferred_id, "full_name": inferred_name}


def _extract_patient_header_info(text: str, filename_hint: Optional[str] = None) -> Dict[str, Any]:
    """Extracts Patient ID/UHID/OP No, Name, Age, Gender, Referring Doctor, and Dates."""
    info: Dict[str, Any] = {
        "patient_id": None,
        "external_ids": [],
        "full_name": None,
        "age": None,
        "gender": None,
        "consultant": None,
        "report_date": None,
        "department": None,
        "dob": None
    }

    p_code = re.search(r'\b(P\d{3})\b', text)
    if p_code:
        info["patient_id"] = p_code.group(1).upper()

    id_patterns = [
        r'(?i)\bPatient\s*(?:Id|ID|No)\s*[:\-]\s*([A-Z0-9-]{3,20})',
        r'(?i)\bUHID(?:\s*(?:No|Number))?\.?\s*[:\-]\s*([A-Z0-9-]{4,20})',
        r'(?i)\bOP\s*Reg\s*No\s*[:\-]\s*([A-Z0-9-]{4,20})',
        r'(?i)\bPat(?:ient)?\.?\s*No\.?\s*[:\-]\s*([A-Z0-9-]{4,20})',
        r'(?i)\bRegistration\s*ID\s*[:\-]\s*([A-Z0-9-]{4,20})',
        r'(?i)\b(?:PID|MRN|Accn\s*No)\s*\.?\s*[:\-]\s*([A-Z0-9-]{3,20})',
        r'\b(OP\d{7,14})\b',
    ]
    for pat in id_patterns:
        m = re.search(pat, text)
        if m:
            candidate = m.group(1).strip().upper()
            if candidate not in info["external_ids"]:
                info["external_ids"].append(candidate)
            if not info["patient_id"]:
                info["patient_id"] = candidate

    # Standalone 7-14 digit Hospital Patient/Reg IDs (captures stacked OCR columns like 9624735 / 260060032641)
    for num_tok in re.findall(r'(?<!\+)\b(\d{7,14})\b', text):
        if not num_tok.startswith(("91", "19", "202")) or len(num_tok) >= 11:
            if num_tok not in info["external_ids"]:
                info["external_ids"].append(num_tok)
            if not info["patient_id"]:
                info["patient_id"] = num_tok

    name_m = re.search(
        r'(?im)(?:Patient\s*Name|Pt\.?\s*Name|(?<!\w)Name)\s*[:\-]\s*([A-Za-z.\s]{3,55}?)(?=\s+(?:Age|DOB|Gender|Sex|UHID|Pat\.|Reg|Patient|Bill|Sample|$)|\r|\n|,)',
        text
    )
    if name_m:
        raw_name = re.sub(r'\s+', ' ', name_m.group(1)).strip(" .:-")
        if raw_name and raw_name.lower() not in ("not documented", "unknown", "none", "self"):
            info["full_name"] = raw_name
    else:
        # Handle two-column OCR where honorific line precedes name (e.g. "ML HARISH KANNA" / "MR. ...")
        hon_m = re.search(r'(?im)^\s*[-•]?\s*(?:MR|MRS|MS|DR)\.?\s+([A-Z][A-Z.\s]{2,45})$', text)
        if hon_m and "hospital" not in hon_m.group(1).lower() and "laboratory" not in hon_m.group(1).lower():
            info["full_name"] = re.sub(r'\s+', ' ', hon_m.group(0)).strip(" -•.:")

    text_had_id = bool(info["patient_id"] or info["external_ids"])

    # Fall back to filename hint if text didn't carry ID or Name (e.g. image-only scan)
    if filename_hint:
        fn_meta = _infer_metadata_from_filename(filename_hint)
        if not info["patient_id"] and fn_meta.get("patient_id"):
            info["patient_id"] = fn_meta["patient_id"]
            if fn_meta["patient_id"] not in info["external_ids"]:
                info["external_ids"].append(fn_meta["patient_id"])
        if not info["full_name"] and not text_had_id and fn_meta.get("full_name"):
            info["full_name"] = fn_meta["full_name"]

    # Fall back to "Unknown Patient (<ID>)" whenever Patient Name is missing but ID/UHID is present
    if not info["full_name"] and (info["patient_id"] or info["external_ids"]):
        id_ref = info["patient_id"] or info["external_ids"][0]
        info["full_name"] = f"Unknown Patient ({id_ref})"

    age_gen = re.search(r'(?i)(?:Age\s*/?\s*(?:Gender|Sex)|Age|Sex)\s*[:\-]?\s*0?(\d{1,3})\s*(?:Y|Years?|Yrs?)?\s*/\s*(Male|Female|M|F|Other)\b', text)
    if age_gen:
        info["age"] = int(age_gen.group(1))
        g_raw = age_gen.group(2).strip().upper()
        info["gender"] = "Male" if g_raw in ("M", "MALE") else ("Female" if g_raw in ("F", "FEMALE") else "Other")
        approx_year = datetime.utcnow().year - info["age"]
        info["dob"] = f"{approx_year}-01-01"
    else:
        g_only = re.search(r'(?i)\b(Gender|Sex)\s*[:\-]\s*(Male|Female|M|F|Other)\b', text)
        if g_only:
            gr = g_only.group(2).strip().upper()
            info["gender"] = "Male" if gr in ("M", "MALE") else ("Female" if gr in ("F", "FEMALE") else "Other")

    dob_m = re.search(r'(?i)\b(?:DOB|Date\s+of\s+Birth)\s*[:\-]\s*(\d{1,2}[-/][A-Za-z]{3,9}[-/]\d{4}|\d{2,4}[-/]\d{1,2}[-/]\d{2,4})', text)
    if dob_m:
        info["dob"] = dob_m.group(1)

    doc_m = re.search(r'(?im)(?:Consultant|Doctor/Hospital|Doctor|Ref\.?\s*By)\s*[:\-]\s*([^\r\n]+)', text)
    if doc_m:
        info["consultant"] = doc_m.group(1).strip()

    date_m = re.search(
        r'(?i)(?:Report(?:ed)?\s*(?:Date(?:\s*Time)?|On)|Study\s*Date|Printed\s*On|Date)\s*[:\-]?\s*(\d{1,2}[-/][A-Za-z]{3}[-/]\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{4}[-/]\d{1,2}[-/]\d{1,2})',
        text
    )
    if date_m:
        info["report_date"] = date_m.group(1)
    else:
        any_d = re.search(r'(\d{1,2}[-/][A-Za-z]{3}[-/]\d{4}|\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})', text)
        info["report_date"] = any_d.group(1) if any_d else datetime.utcnow().strftime("%Y-%m-%d")

    return info


def parse_unstructured_text(
    text: str,
    department: Optional[str] = None,
    filename_hint: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Extracts structured multi-department clinical fields via Hybrid LLM + Regex pipeline."""
    records: List[Dict[str, Any]] = []
    if not text or not text.strip():
        return records

    header = _extract_patient_header_info(text, filename_hint=filename_hint)
    pat_id = header["patient_id"]
    pat_name = header["full_name"]
    date_val = header["report_date"] or datetime.utcnow().strftime("%Y-%m-%d")

    base_patient_meta = {
        "patient_id": pat_id,
        "external_ids": header["external_ids"],
        "full_name": pat_name,
        "age": header["age"],
        "gender": header["gender"],
        "dob": header["dob"],
        "consultant": header["consultant"],
    }

    # Optional LLM structured extraction pass (fast-returns [] when LLM is offline)
    llm_records = llm_extract_clinical_records(text, department=department)
    seen_keys = set()
    for lrec in llm_records:
        merged = {**base_patient_meta, **{k: v for k, v in lrec.items() if v is not None}}
        if not merged.get("full_name") and merged.get("patient_id"):
            merged["full_name"] = f"Unknown Patient ({merged['patient_id']})"
        records.append(merged)
        sig = f"{merged.get('department')}|{merged.get('test_name') or merged.get('medicine_name') or merged.get('imaging_type') or ''}".lower()
        seen_keys.add(sig)

    # 1. Deterministic Laboratory Results
    for canonical_name, pattern, unit_default, ref_default, abn_fn in LAB_PATTERNS:
        m = re.search(pattern, text)
        if m:
            raw_num = m.group(1).replace(",", "")
            unit_matched = (m.group(2) if len(m.groups()) >= 2 and m.group(2) else None) or unit_default
            try:
                num_val = float(raw_num)
                is_abn = bool(abn_fn(num_val, header["gender"]))
            except Exception:
                is_abn = False

            sig = f"laboratory|{canonical_name}".lower()
            if sig not in seen_keys:
                seen_keys.add(sig)
                records.append({
                    **base_patient_meta,
                    "department": "Laboratory",
                    "test_name": canonical_name,
                    "result_value": m.group(1),
                    "unit": unit_matched,
                    "reference_range": ref_default,
                    "is_abnormal": is_abn,
                    "report_date": date_val,
                    "ordering_physician": header["consultant"],
                    "source_type": "DIGITALIZED_REPORT"
                })

    # Qualitative Serology / Microbiology
    qual_patterns = [
        ("Malaria Ag P.f/p.v", r'(?i)Malaria\s*(?:Ag\s*P\.?f/p\.?v)?\s*[:\s-]+\s*(NEGATIVE|POSITIVE)', "Method: Slide / Rapid Kit"),
        ("Dengue NS1 Antigen", r'(?i)Dengue\s*NS1\s*Antigen\s*[:\s-]+\s*(NON\s*REACTIVE|REACTIVE|POSITIVE|NEGATIVE)', "Non Reactive"),
        ("Dengue IgM", r'(?i)Dengue\s*(?:II\s*)?IgM\s*[:\s-]+\s*(NON\s*REACTIVE|REACTIVE|POSITIVE|NEGATIVE)', "Non Reactive"),
        ("Dengue IgG", r'(?i)Dengue\s*(?:I\s*)?IgG\s*[:\s-]+\s*(NON\s*REACTIVE|REACTIVE|POSITIVE|NEGATIVE)', "Non Reactive"),
        ("Widal S. Typhi O", r'(?i)S\.?\s*TYPHI\s*["\']?O["\']?\s*[:\s-]+\s*(1:\d+\s*(?:Dilutions)?)', "< 1:80"),
        ("Widal S. Typhi H", r'(?i)S\.?\s*TYPHI\s*["\']?H["\']?\s*[:\s-]+\s*(1:\d+\s*(?:Dilutions)?)', "< 1:80"),
        ("Blood Group", r'(?i)Blood\s*Group\s*[:\s-]+\s*(O\+|O-|A\+|A-|B\+|B-|AB\+|AB-)', "ABO/Rh Typing"),
    ]
    for tname, qpat, ref_str in qual_patterns:
        qm = re.search(qpat, text)
        if qm:
            res_str = qm.group(1).strip()
            is_abn = any(k in res_str.upper() for k in ("REACTIVE", "POSITIVE", "1:160", "1:320")) and "NON REACTIVE" not in res_str.upper()
            sig = f"laboratory|{tname}".lower()
            if sig not in seen_keys:
                seen_keys.add(sig)
                records.append({
                    **base_patient_meta,
                    "department": "Laboratory",
                    "test_name": tname,
                    "result_value": res_str,
                    "unit": "",
                    "reference_range": ref_str,
                    "is_abnormal": is_abn,
                    "report_date": date_val,
                    "ordering_physician": header["consultant"],
                    "source_type": "DIGITALIZED_REPORT"
                })

    # 2. Radiology / Imaging Reports
    rad_header = re.search(
        r'(?im)^\s*((?:MRI|X-RAY|X RAY|CT\s*SCAN|CT|ULTRASOUND|USG|ECHO)\b[^\r\n]{3,85})',
        text
    )
    findings_m = re.search(
        r'(?is)(?:Findings|Observations)\s*:\s*(.*?)(?=\b(?:Impression|Conclusion|Suggested clinical|Radiologist|Dr\.|END OF|$))',
        text
    )
    impression_m = re.search(
        r'(?is)Impressio[n]?\s*[:\-]?\s*(.*?)(?=(?:Suggested clinical|Accuracy of|For clinical|For further|\bDR\.|Sign|$))',
        text
    )

    if rad_header or findings_m or impression_m:
        title_str = rad_header.group(1).strip() if rad_header else "Diagnostic Radiology Examination"
        upper_title = title_str.upper()
        modality = "MRI" if "MRI" in upper_title else ("CT Scan" if "CT" in upper_title else ("Ultrasound" if "ULTRASOUND" in upper_title or "USG" in upper_title else "X-Ray"))

        body_part = "General"
        for bp in ["Cervical Spine", "Whole Spine", "Lumbar Spine", "Paranasal Sinuses", "PNS", "Right Hand", "Left Hand", "Skull", "Chest", "Abdomen", "Knee", "Brain"]:
            if bp.lower() in upper_title.lower() or bp.lower() in text.lower():
                body_part = bp
                break

        findings_txt = re.sub(r'\s+', ' ', findings_m.group(1)).strip() if findings_m else title_str
        impression_txt = re.sub(r'\s+', ' ', impression_m.group(1)).strip(" -•\n\r") if impression_m else "See radiology findings for clinical correlation."

        rad_doc_m = re.search(r'(?m)\b(Dr\.?\s+[A-Z][A-Za-z.\s]{2,35}(?:DNB|MD|FRCR|DMRD)?)', text)
        radiologist_name = rad_doc_m.group(1).strip() if rad_doc_m else (header["consultant"] or "Consultant Radiologist")

        if not any(r.get("department") == "Radiology" for r in records):
            records.append({
                **base_patient_meta,
                "department": "Radiology",
                "imaging_type": f"{modality} - {title_str}"[:100],
                "body_part": body_part,
                "report_findings": findings_txt[:1500],
                "impression": impression_txt[:800],
                "report_date": date_val,
                "radiologist_name": radiologist_name[:100],
                "source_type": "DIGITALIZED_REPORT"
            })

    # 3. Medications / Pharmacy (named + Tab./Cap./Inj./Rx lines)
    med_matches = re.findall(
        r'(?i)\b(Metformin|Lisinopril|Atorvastatin|Amlodipine|Amoxicillin|Levothyroxine|Omeprazole|Losartan|Albuterol|Gabapentin|Pregabalin|Etoricoxib|Methylcobalamin|Paracetamol|Diclofenac|Fluticasone|Levocetirizine|Montelukast|Hydrochlorothiazide|Ciprofloxacin|Cephalexin|Insulin|Azithromycin|Pantoprazole|Aspirin|Clopidogrel|Telmisartan|Rosuvastatin)[:\s-]*([0-9]+\s*(?:mg|mcg|ml|%)?)?\s*(?:[-–,]?\s*(Once\s*daily|Twice\s*daily|BID|TID|QID|OD|Daily|PRN|[0-9]+\s*times?\s*daily))?',
        text
    )
    for med_name, strength, freq in med_matches:
        sig = f"pharmacy|{med_name.lower()}"
        if sig not in seen_keys:
            seen_keys.add(sig)
            records.append({
                **base_patient_meta,
                "department": "Pharmacy",
                "medicine_name": med_name.title(),
                "strength": strength.strip() if strength else "Standard",
                "dosage": "1 dose / tablet",
                "frequency": freq.strip() if freq else "Daily",
                "route": "Oral",
                "prescription_date": date_val,
                "prescribing_doctor": header["consultant"] or "Attending Physician",
                "source_type": "DIGITALIZED_REPORT"
            })

    # Generic Tab./Cap./Inj. prescription lines if not caught above
    rx_lines = re.findall(r'(?im)^(?:Tab|Cap|Inj|Syrup|Syp)\.?\s+([A-Za-z][A-Za-z0-9\-\s]{2,35}?)(?:\s+([0-9]+\s*(?:mg|mcg|ml|g)))?(?:\s+(OD|BD|BID|TID|QID|HS|Daily|Once daily|Twice daily))?\s*$', text)
    for rx_name, rx_str, rx_freq in rx_lines:
        sig = f"pharmacy|{rx_name.strip().lower()}"
        if sig not in seen_keys:
            seen_keys.add(sig)
            records.append({
                **base_patient_meta,
                "department": "Pharmacy",
                "medicine_name": rx_name.strip().title(),
                "strength": rx_str.strip() if rx_str else "Standard",
                "dosage": "1 unit",
                "frequency": rx_freq.strip() if rx_freq else "Daily",
                "route": "Oral",
                "prescription_date": date_val,
                "prescribing_doctor": header["consultant"] or "Attending Physician",
                "source_type": "DIGITALIZED_REPORT"
            })

    # 4. Vitals / Nursing
    bp_match = re.search(r'(?i)\b(?:B\.?P\.?|Blood\s*Pressure)[:\s-]*([0-9]{2,3}/[0-9]{2,3})\b', text)
    pulse_match = re.search(r'(?i)\b(?:Pulse|Heart\s*Rate|HR|PR)[:\s-]*([0-9]{2,3})\s*(?:bpm)?\b', text)
    temp_match = re.search(r'(?i)\b(?:Temp|Temperature)[:\s-]*([0-9]{2,3}(?:\.[0-9])?)\s*(?:°?[FC])?\b', text)
    spo2_match = re.search(r'(?i)\b(?:SpO2|Oxygen\s*Sat(?:uration)?)[:\s-]*([0-9]{2,3})\s*%?\b', text)

    if (bp_match or pulse_match or temp_match or spo2_match) and not any(r.get("department") == "Nursing" for r in records):
        records.append({
            **base_patient_meta,
            "department": "Nursing",
            "vital_bp": bp_match.group(1) if bp_match else "120/80",
            "vital_pulse": int(pulse_match.group(1)) if pulse_match else 76,
            "vital_temp": float(temp_match.group(1)) if temp_match else 98.6,
            "vital_spo2": int(spo2_match.group(1)) if spo2_match else 98,
            "recorded_at": date_val,
            "nurse_notes": f"Vitals normalized from digitalized report. Patient: {pat_name or 'Identified'}",
            "source_type": "DIGITALIZED_REPORT"
        })

    # 4b. Stacked-column OCR Lab Table Alignment (e.g. "Test Name\n...\nResult\n12.1\n4,500\n4.50\n1.25")
    if "result" in text.lower() and not any(r.get("department") == "Laboratory" for r in records):
        lines_list = [ln.strip() for ln in text.splitlines() if ln.strip()]
        try:
            test_hdr_idx = next(i for i, l in enumerate(lines_list) if re.match(r'(?i)^test\s*name$', l))
            res_hdr_idx = next(i for i, l in enumerate(lines_list) if re.match(r'(?i)^results?$', l) and i > test_hdr_idx)
            label_candidates = [l for l in lines_list[test_hdr_idx + 1:res_hdr_idx] if not re.match(r'(?i)^(ml|op|self|\d{2}-\d{2}-|age|lab|req|printed|complete\s+blood)', l) and any(c.isalpha() for c in l)]
            val_candidates = []
            for l in lines_list[res_hdr_idx + 1:]:
                if re.match(r'^(units?|reference\s+range|male|female)$', l, re.IGNORECASE):
                    break
                if re.match(r'^[0-9,]+(?:\.[0-9]+)?$', l):
                    val_candidates.append(l)
            known_tests_map = [
                ("henu", ("Haemoglobin", "gm%", "14.0 - 17.5", lambda v: v < 12.5 or v > 18.0)),
                ("hemog", ("Haemoglobin", "gm%", "14.0 - 17.5", lambda v: v < 12.5 or v > 18.0)),
                ("haemog", ("Haemoglobin", "gm%", "14.0 - 17.5", lambda v: v < 12.5 or v > 18.0)),
                ("wbc", ("Total WBC Count", "/cumm", "4,000 - 11,000", lambda v: v < 4000 or v > 11000)),
                ("rbc", ("RBC Count", "Millions/cumm", "4.0 - 6.0", lambda v: v < 3.8 or v > 6.2)),
                ("platelet", ("Platelet Count", "Lakhs/cumm", "1.50 - 4.50", lambda v: v < 1.50 if v < 50 else v < 150000)),
                ("hct", ("HCT / Hematocrit", "%", "35 - 50", lambda v: v < 35 or v > 52)),
                ("mcv", ("MCV", "fL", "80 - 100", lambda v: v < 80 or v > 100)),
                ("mchc", ("MCHC", "gms%", "31 - 35", lambda v: v < 31 or v > 36)),
                ("mch", ("MCH", "Pg", "27 - 32", lambda v: v < 27 or v > 33)),
            ]
            # Filter label_candidates down to lines up to common test rows matching count of val_candidates
            test_labels = [l for l in label_candidates if any(k in l.lower() for k in ("henu", "hemog", "haemog", "wbc", "rbc", "platelet", "hct", "mcv", "mch", "mchc", "esr", "neutro", "lymph", "mono", "eosin"))]
            if len(test_labels) >= 2 and len(val_candidates) >= 2:
                for lbl, val_str in zip(test_labels, val_candidates):
                    low_lbl = lbl.lower()
                    matched_spec = next((spec for k, spec in known_tests_map if k in low_lbl), None)
                    if matched_spec:
                        cname, udef, rdef, abn = matched_spec
                        try:
                            is_ab = bool(abn(float(val_str.replace(",", ""))))
                        except Exception:
                            is_ab = False
                        sig = f"laboratory|{cname.lower()}"
                        if sig not in seen_keys:
                            seen_keys.add(sig)
                            records.append({
                                **base_patient_meta,
                                "department": "Laboratory",
                                "test_name": cname,
                                "result_value": val_str,
                                "unit": udef,
                                "reference_range": rdef,
                                "is_abnormal": is_ab,
                                "report_date": date_val,
                                "ordering_physician": header["consultant"],
                                "source_type": "DIGITALIZED_REPORT"
                            })
        except StopIteration:
            pass

    # 5. Clinical / Diagnosis / Scanned Fallback Guarantee (never silently drop valid clinical files to 0 records)
    diag_m = re.search(r'(?im)(?:Diagnosis|Chief\s*Complaint|Clinical\s*Notes?|History)\s*[:\-]\s*([^\r\n]+)', text)
    if diag_m:
        base_patient_meta["chronic_conditions"] = diag_m.group(1).strip()[:200]

    is_image_or_scanned = "[Scanned Image PDF Detected:" in text or "[Medical Image File:" in text
    if is_image_or_scanned and not records:
        auto_ref = pat_id or (header["external_ids"][0] if header["external_ids"] else f"SCAN-{abs(hash(filename_hint or text)) % 10000:04d}")
        fallback_name = pat_name or f"Unknown Patient ({auto_ref})"
        records.append({
            **base_patient_meta,
            "patient_id": pat_id,
            "full_name": fallback_name,
            "department": department if department and department != "General" else "Radiology",
            "imaging_type": f"Uploaded Scanned Report ({Path(filename_hint).name if filename_hint else 'Scan'})",
            "body_part": "Diagnostic Attachment",
            "report_findings": text.strip()[:1200],
            "impression": "Scanned image/PDF archived; add or review clinical impression if OCR text was sparse.",
            "report_date": date_val,
            "source_type": "SCANNED_DOCUMENT"
        })
    elif (pat_name or pat_id or header["external_ids"] or diag_m or len(text.strip()) > 20) and not records:
        auto_ref = pat_id or (header["external_ids"][0] if header["external_ids"] else f"DOC-{abs(hash(filename_hint or text)) % 10000:04d}")
        fallback_name = pat_name or f"Unknown Patient ({auto_ref})"
        low_t = text.lower()
        inferred_dept = department or (
            "Laboratory" if any(k in low_t for k in ("laboratory report", "complete blood", "serology", "haematology")) else
            "Radiology" if any(k in low_t for k in ("radiology", "x-ray", "mri", "ultrasound")) else
            "Registration"
        )
        records.append({
            **base_patient_meta,
            "full_name": fallback_name,
            "department": inferred_dept,
            "test_name": f"Laboratory Panel ({Path(filename_hint).name if filename_hint else 'OCR Report'})" if inferred_dept == "Laboratory" else None,
            "result_value": text.strip()[:200] if inferred_dept == "Laboratory" else None,
            "nurse_notes": (diag_m.group(1).strip() if diag_m else text.strip()[:600]),
            "registration_date": date_val,
            "department_registered": inferred_dept,
            "source_type": "DIGITALIZED_REPORT"
        })

    return records


SUPPORTED_EXTENSIONS = {
    ".csv": "csv",
    ".json": "json",
    ".xlsx": "xlsx",
    ".xls": "xlsx",
    ".txt": "txt",
    ".pdf": "pdf",
    ".zip": "zip",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".tiff": "image",
    ".tif": "image",
    ".webp": "image"
}


def _parse_zip_recursive(
    zip_path: str,
    department: Optional[str],
    depth: int = 0,
    max_depth: int = 4,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Recursively extracts and parses all supported files inside nested .zip archives."""
    records: List[Dict[str, Any]] = []
    sub_texts: List[str] = []
    if depth > max_depth:
        return records, sub_texts

    zip_stem_meta = _infer_metadata_from_filename(Path(zip_path).name)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir).resolve()
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                if member.endswith("/") or "__MACOSX" in member:
                    continue
                target_out = (tmp_root / member).resolve()
                if not str(target_out).startswith(str(tmp_root)):
                    continue
                sub_ext = Path(member).suffix.lower()
                if sub_ext not in SUPPORTED_EXTENSIONS:
                    continue

                extracted_path = zf.extract(member, path=tmpdir)
                if sub_ext == ".zip":
                    nested_recs, nested_txts = _parse_zip_recursive(
                        extracted_path, department=department, depth=depth + 1, max_depth=max_depth
                    )
                    records.extend(nested_recs)
                    sub_texts.extend(nested_txts)
                else:
                    sub_res = parse_any_file(extracted_path, department=department)
                    if sub_res.get("success"):
                        for rec in sub_res.get("records", []):
                            if isinstance(rec, dict):
                                # Propagate zip filename patient name/ID hint to inner scans that lack a header
                                if (not rec.get("full_name") or str(rec.get("full_name")).startswith("Unknown Patient")) and zip_stem_meta.get("full_name"):
                                    rec["full_name"] = zip_stem_meta["full_name"]
                                if not rec.get("patient_id") and zip_stem_meta.get("patient_id"):
                                    rec["patient_id"] = zip_stem_meta["patient_id"]
                            records.append(rec)
                        sub_texts.append(f"--- {Path(member).name} ---\n{sub_res.get('extracted_text', '')}")

    return records, sub_texts


def parse_any_file(file_path: str, department: Optional[str] = None) -> Dict[str, Any]:
    """Universal file parser for CSV, JSON, Excel, PDF, Text, Images, and recursive ZIP report bundles."""
    orig_name = Path(file_path).name
    ext = Path(file_path).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return {
            "success": False,
            "error": f"Unsupported file format '{ext}'. Supported formats: CSV, JSON, XLSX, XLS, TXT, PDF, ZIP, JPG, PNG, TIFF, WEBP.",
            "file_type": ext,
            "records": []
        }

    fmt = SUPPORTED_EXTENSIONS[ext]
    extracted_text = ""
    records: List[Dict[str, Any]] = []

    try:
        if fmt == "csv":
            records = read_csv_file(file_path)
            extracted_text = f"Parsed CSV with {len(records)} row(s)."
        elif fmt == "json":
            records = read_json_file(file_path)
            extracted_text = f"Parsed JSON with {len(records)} record(s)."
        elif fmt == "xlsx":
            records = read_excel_file(file_path)
            extracted_text = f"Parsed Excel workbook with {len(records)} row(s)."
        elif fmt == "txt":
            extracted_text = normalize_document_text(extract_txt_text(file_path))
            records = parse_unstructured_text(extracted_text, department=department, filename_hint=orig_name)
        elif fmt == "pdf":
            extracted_text = extract_pdf_text(file_path)
            records = parse_unstructured_text(extracted_text, department=department, filename_hint=orig_name)
        elif fmt == "image":
            extracted_text = extract_image_text(file_path)
            records = parse_unstructured_text(extracted_text, department=department, filename_hint=orig_name)
        elif fmt == "zip":
            records, sub_texts = _parse_zip_recursive(file_path, department=department)
            extracted_text = "\n\n".join(sub_texts) if sub_texts else f"Archive {orig_name} extracted ({len(records)} record(s))."

        matched_pid = None
        for r in records:
            if isinstance(r, dict):
                for k in ["patient_id", "patientid", "pat_id", "pid", "uhid", "id"]:
                    if k in r and r[k]:
                        matched_pid = str(r[k]).strip().upper()
                        break
            if matched_pid:
                break

        return {
            "success": True,
            "file_type": fmt,
            "records": records,
            "extracted_text": extracted_text,
            "record_count": len(records),
            "matched_patient_id": matched_pid,
            "department": department or "General"
        }
    except Exception as e:
        return {
            "success": False,
            "error": f"Failed to parse file: {str(e)}",
            "file_type": fmt,
            "records": []
        }
