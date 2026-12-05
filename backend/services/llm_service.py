import base64
import os
import socket
import requests
from typing import Dict, Any, Optional

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "llama3.2-vision")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()


def is_ollama_port_open() -> bool:
    """Fast socket probe (0.1s) to avoid slow retry loops when Ollama is offline."""
    try:
        port = 11434
        host = "127.0.0.1"
        if ":" in OLLAMA_BASE_URL:
            parts = OLLAMA_BASE_URL.replace("http://", "").replace("https://", "").split(":")
            host = parts[0]
            if len(parts) > 1 and parts[1].isdigit():
                port = int(parts[1])

        with socket.create_connection((host, port), timeout=0.1):
            return True
    except (socket.timeout, ConnectionRefusedError, OSError, Exception):
        return False


def check_ollama_status() -> Dict[str, Any]:
    """Inspects the local Ollama daemon and optional cloud LLM keys."""
    if not is_ollama_port_open():
        cloud_configured = bool(OPENAI_API_KEY or GEMINI_API_KEY)
        return {
            "provider": "openai" if OPENAI_API_KEY else ("gemini" if GEMINI_API_KEY else LLM_PROVIDER),
            "base_url": OLLAMA_BASE_URL,
            "configured_model": OLLAMA_MODEL,
            "connected": cloud_configured,
            "available_models": [],
            "model_available": cloud_configured,
            "status_message": (
                "Cloud LLM API configured."
                if cloud_configured
                else f"Ollama daemon is not reachable on {OLLAMA_BASE_URL}. Ensure Ollama is installed and running (`ollama serve`)."
            )
        }

    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            model_found = any(OLLAMA_MODEL.lower() in m.lower() for m in models)
            return {
                "provider": LLM_PROVIDER,
                "base_url": OLLAMA_BASE_URL,
                "configured_model": OLLAMA_MODEL,
                "connected": True,
                "available_models": models,
                "model_available": model_found,
                "status_message": f"Connected to Ollama on {OLLAMA_BASE_URL}." + (
                    f" Model '{OLLAMA_MODEL}' is ready." if model_found else f" Model '{OLLAMA_MODEL}' not found. Available: {models}"
                )
            }
        return {
            "provider": LLM_PROVIDER,
            "base_url": OLLAMA_BASE_URL,
            "configured_model": OLLAMA_MODEL,
            "connected": False,
            "available_models": [],
            "model_available": False,
            "status_message": f"Ollama daemon responded with HTTP {resp.status_code}."
        }
    except Exception as e:
        return {
            "provider": LLM_PROVIDER,
            "base_url": OLLAMA_BASE_URL,
            "configured_model": OLLAMA_MODEL,
            "connected": False,
            "available_models": [],
            "model_available": False,
            "status_message": f"Cannot connect to Ollama at {OLLAMA_BASE_URL}: {str(e)}"
        }


def query_llm(
    prompt: str,
    system_prompt: Optional[str] = None,
    max_tokens: int = 600,
    timeout: float = 4.0,
) -> Dict[str, Any]:
    """Queries Ollama (or configured OpenAI / Gemini key if Ollama is offline); returns structured status."""
    status = check_ollama_status()
    if is_ollama_port_open() and status.get("available_models"):
        try:
            payload = {
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "num_predict": max_tokens,
                    "temperature": 0.1
                }
            }
            if system_prompt:
                payload["system"] = system_prompt

            resp = requests.post(f"{OLLAMA_BASE_URL}/api/generate", json=payload, timeout=timeout)
            if resp.status_code == 200:
                result = resp.json().get("response", "")
                return {
                    "success": True,
                    "llm_used": True,
                    "response": result.strip(),
                    "error": None
                }
        except Exception as err:
            pass

    if OPENAI_API_KEY:
        try:
            msgs = []
            if system_prompt:
                msgs.append({"role": "system", "content": system_prompt})
            msgs.append({"role": "user", "content": prompt})
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "messages": msgs, "temperature": 0.1, "max_tokens": max_tokens},
                timeout=12.0,
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"]
                return {"success": True, "llm_used": True, "response": content.strip(), "error": None}
        except Exception:
            pass

    if GEMINI_API_KEY:
        try:
            full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
            model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}",
                json={"contents": [{"parts": [{"text": full_prompt}]}]},
                timeout=12.0,
            )
            if resp.status_code == 200:
                cands = resp.json().get("candidates") or []
                if cands:
                    txt = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
                    return {"success": True, "llm_used": True, "response": txt.strip(), "error": None}
        except Exception:
            pass

    return {
        "success": False,
        "llm_used": False,
        "response": None,
        "error": status["status_message"],
        "setup_guide": "To enable local LLM: 1) Download Ollama from https://ollama.com. 2) Run `ollama run llama3.2`."
    }


def extract_text_from_image_via_llm(image_bytes: bytes, mime_type: str = "image/png") -> Optional[str]:
    """Multimodal vision OCR fallback using configured Ollama vision model, OpenAI GPT-4o-mini, or Gemini Vision."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    vision_prompt = (
        "Extract ALL text verbatim from this medical report / hospital scan image. "
        "Include Patient Name, Patient ID / UHID, Age, Gender, Test names, numeric values, units, "
        "reference ranges, Radiology Findings, Impression, Medications, Vitals, and Dates on separate lines."
    )

    # 1. Local Ollama Vision model (if Ollama daemon is up and vision model exists)
    if is_ollama_port_open():
        try:
            tags_resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=1.0)
            if tags_resp.status_code == 200:
                models = [m.get("name", "") for m in tags_resp.json().get("models", [])]
                vis_model = next((m for m in models if any(k in m.lower() for k in ("vision", "llava", "minicpm", "qwen2-vl"))), None)
                if vis_model:
                    resp = requests.post(
                        f"{OLLAMA_BASE_URL}/api/generate",
                        json={"model": vis_model, "prompt": vision_prompt, "images": [b64], "stream": False},
                        timeout=25.0,
                    )
                    if resp.status_code == 200 and resp.json().get("response"):
                        return str(resp.json()["response"]).strip()
        except Exception:
            pass

    # 2. Gemini Vision API if key configured
    if GEMINI_API_KEY:
        try:
            model = os.getenv("GEMINI_VISION_MODEL", "gemini-2.0-flash")
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}",
                json={
                    "contents": [{
                        "parts": [
                            {"text": vision_prompt},
                            {"inline_data": {"mime_type": mime_type, "data": b64}}
                        ]
                    }]
                },
                timeout=20.0,
            )
            if resp.status_code == 200:
                cands = resp.json().get("candidates") or []
                if cands:
                    txt = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
                    if txt.strip():
                        return txt.strip()
        except Exception:
            pass

    # 3. OpenAI Vision API if key configured
    if OPENAI_API_KEY:
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": os.getenv("OPENAI_VISION_MODEL", "gpt-4o-mini"),
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "text", "text": vision_prompt},
                            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}}
                        ]
                    }],
                    "max_tokens": 1200
                },
                timeout=20.0,
            )
            if resp.status_code == 200:
                txt = resp.json()["choices"][0]["message"]["content"]
                if txt and txt.strip():
                    return txt.strip()
        except Exception:
            pass

    return None
