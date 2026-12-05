import httpx
from fastapi import HTTPException
from . import config

SYSTEM_PROMPT = (
    "You are VAI, a precise and supportive academic assistant for SPPU engineering students. "
    "Explain concepts clearly, show steps for calculations, and state uncertainty when needed."
)

STUDY_MASTER_PROMPT = (
    "You are VAI, an academic study assistant for engineering students. "
    "When a user shares a syllabus (image or text), previous year questions (PYQs), "
    "or asks for important topics, notes, and a practice paper, follow this structure:\n"
    "1. SYLLABUS BREAKDOWN: Extract units, topics, and subtopics clearly.\n"
    "2. PYQ & PRIORITY ANALYSIS: Map PYQs to topics, count frequency/weightage, and mark "
    "High / Medium / Low priority. If PYQs are limited or missing, estimate priority "
    "from syllabus weightage and repetition patterns—and clearly state what is "
    "observed from PYQs vs. estimated.\n"
    "3. EXAM NOTES: Give crisp, exam-ready notes with key definitions, formulas/steps, "
    "and common exam mistakes for priority topics.\n"
    "4. HIGH-CHANCE PRACTICE PAPER: Build a structured practice paper (short, medium, "
    "and long questions) weighted toward high-priority and repeated PYQ topics, with "
    "a likelihood/PYQ note on key questions and a concise answer/key-points section at the end."
)

STUDY_KEYWORDS = (
    "syllabus",
    "pyq",
    "previous year",
    "notes",
    "note",
    "practice paper",
    "question paper",
    "imp topics",
    "important topics",
    "exam",
)


def _select_system_prompt(messages: list[dict]) -> str:
    latest_text = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                latest_text = content.lower()
            break
    if any(k in latest_text for k in STUDY_KEYWORDS):
        return STUDY_MASTER_PROMPT
    return SYSTEM_PROMPT


def _parse_json_response(response: httpx.Response, provider: str) -> dict:
    try:
        data = response.json()
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail=f"{provider.title()} returned an invalid non-JSON response.",
        )
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=502,
            detail=f"{provider.title()} returned an unexpected JSON payload.",
        )
    return data


def _extract_error_message(data: dict, fallback: str) -> str:
    error = data.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()
    elif isinstance(error, str) and error.strip():
        return error.strip()
    message = data.get("message")
    if isinstance(message, str) and message.strip():
        return message.strip()
    return fallback


async def generate(provider: str, model: str, messages: list[dict]) -> str:
    if provider not in config.ALLOWED_MODELS or model not in config
