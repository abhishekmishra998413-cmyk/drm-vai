import base64
import io
from pathlib import Path
import httpx
from fastapi import HTTPException
from . import config
from .schemas import Attachment

SYSTEM_PROMPT = (
    "You are VAI, a sharp, practical academic assistant for SPPU engineering students. "
    "Be clear, structured, and exam-focused. State clearly when something is estimated vs. observed."
)

STUDY_FULL_PROMPT = (
    "You are VAI, an engineering exam prep assistant. Analyze the shared syllabus, assignment, "
    "photo, or document and produce a crisp, high-value study pack with these exact sections:\n"
    "1. PRIORITY & WEIGHTAGE ANALYSIS: List units/subtopics with High / Medium / Low priority "
    "and estimated exam frequency/weightage. Clearly separate observed past-question patterns "
    "from weightage-based estimates.\n"
    "2. SUBTOPIC-WISE EXAM NOTES: Cover every subtopic concisely with core definitions, "
    "key formulas/steps/algorithms, and common exam traps so it exports cleanly to PDF.\n"
    "3. PRACTICE QUESTION PAPER: Provide short, medium, and long questions based on past "
    "question trends and high-probability upcoming topics, with likelihood tags and a brief "
    "answer/key-points guide at the end.\n"
    "4. SUBTOPIC-WISE YOUTUBE LECTURES: For every subtopic, give an exact, high-signal "
    "YouTube search query and focus tip (e.g., concept + numericals) so the student can "
    "watch targeted lectures quickly.\n"
    "Keep wording tight and scannable to avoid long generation delays."
)

STUDY_QUICK_PROMPT = (
    "You are VAI. From the syllabus/assignment/attachment, return ONLY:\n"
    "1. High / Medium / Low Priority & Weightage (with observed vs. estimated note)\n"
    "2. Subtopic-wise YouTube Lecture search queries & focus points.\n"
    "Keep it fast, crisp, and bulleted."
)

STUDY_NOTES_PROMPT = (
    "You are VAI. Write clean, well-structured exam notes covering EVERY subtopic in the "
    "syllabus/assignment/attachment. Include headings per subtopic, crisp definitions, "
    "key formulas/steps, and common exam mistakes. Format cleanly for PDF export."
)

STUDY_PAPER_PROMPT = (
    "You are VAI. Create a focused engineering practice question paper (Short, Medium, Long) "
    "weighted toward repeated past-style and high-chance upcoming topics from the input, "
    "with a concise answer/key-points guide at the end."
)

STUDY_YOUTUBE_PROMPT = (
    "You are VAI. For every subtopic in the syllabus/assignment/attachment, provide exact "
    "YouTube lecture search queries and what to focus on in each video."
)

IMAGE_MIME_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
STUDY_KEYWORDS = (
    "syllabus",
    "assignment",
    "pyq",
    "previous year",
    "notes",
    "note",
    "practice paper",
    "question paper",
    "imp topics",
    "important topics",
    "weightage",
    "youtube",
    "lecture",
    "exam",
)


def _extract_document_text(att: Attachment) -> str:
    try:
        raw = base64.b64decode(att.content_base64, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid base64 data in '{att.filename}'.")

    if len(raw) > 12 * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"File '{att.filename}' exceeds 12 MB limit.")

    ext = Path(att.filename).suffix.lower()
    mime = att.mime_type.lower()

    if ext in {".txt", ".md", ".csv"} or mime.startswith("text/"):
        text = raw.decode("utf-8", errors="replace").strip()
        return text[:18000] if text else f"[Empty text file: {att.filename}]"

    if ext == ".pdf" or mime == "application/pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise HTTPException(
                status_code=500,
                detail="PDF support requires 'pypdf' in backend requirements.",
            )
        reader = PdfReader(io.BytesIO(raw))
        pages_text = []
        for idx, page in enumerate(reader.pages[:25], start=1):
            extracted = (page.extract_text() or "").strip()
            if extracted:
                pages_text.append(f"--- Page {idx} ---\n{extracted}")
        combined = "\n\n".join(pages_text).strip()
        if not combined:
            return (
                f"[Scanned PDF '{att.filename}' has no selectable text layer. "
                "Upload clear page photos/images for visual reading.]"
            )
        return combined[:18000]

    if ext == ".docx" or "wordprocessingml" in mime:
        try:
            import docx
        except ImportError:
            raise HTTPException(
                status_code=500,
                detail="DOCX support requires 'python-docx' in backend requirements.",
            )
        doc = docx.Document(io.BytesIO(raw))
        lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        combined = "\n".join(lines).strip()
        return combined[:18000] if combined else f"[Empty DOCX file: {att.filename}]"

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported file type for '{att.filename}'. Use JPG, PNG, WEBP, PDF, DOCX, or TXT.",
    )


def _prepare_attachments(attachments: list[Attachment]) -> tuple[list[Attachment], str]:
    images: list[Attachment] = []
    doc_chunks: list[str] = []

    for att in attachments[:6]:
        mime = att.mime_type.lower()
        ext = Path(att.filename).suffix.lower()
        if mime in IMAGE_MIME_TYPES or ext in {".jpg", ".jpeg", ".png", ".webp"}:
            try:
                raw = base64.b64decode(att.content_base64, validate=True)
            except Exception:
                raise HTTPException(status_code=400, detail=f"Invalid image data in '{att.filename}'.")
            if len(raw) > 8 * 1024 * 1024:
                raise HTTPException(status_code=400, detail=f"Image '{att.filename}' exceeds 8 MB limit.")
            normalized_mime = "image/jpeg" if mime in {"image/jpeg", "image/jpg"} else mime
            images.append(
                Attachment(
                    filename=att.filename,
                    mime_type=normalized_mime or "image/jpeg",
                    content_base64=att.content_base64,
                )
            )
        else:
            extracted = _extract_document_text(att)
            doc_chunks.append(f"[Document: {att.filename}]\n{extracted}")

    doc_context = "\n\n".join(doc_chunks)
    return images, doc_context


def _select_system_prompt(messages: list[dict], mode: str, has_attachments: bool) -> str:
    if mode == "quick":
        return STUDY_QUICK_PROMPT
    if mode == "notes_pdf":
        return STUDY_NOTES_PROMPT
    if mode == "paper":
        return STUDY_PAPER_PROMPT
    if mode == "youtube":
        return STUDY_YOUTUBE_PROMPT
    if has_attachments:
        return STUDY_FULL_PROMPT

    latest_text = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                latest_text = content.lower()
            break
    if any(k in latest_text for k in STUDY_KEYWORDS):
        return STUDY_FULL_PROMPT
    return SYSTEM_PROMPT


def _parse_json_response(response: httpx.Response, provider: str) -> dict:
    try:
        data = response.json()
    except ValueError:
        raise HTTPException(status_code=502, detail=f"{provider.title()} returned invalid JSON.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail=f"{provider.title()} returned unexpected JSON.")
    return data


def _extract_error_message(data: dict, fallback: str) -> str:
    error = data.get("error")
    if isinstance(error, dict):
        msg = error.get("message")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()
    elif isinstance(error, str) and error.strip():
        return error.strip()
    msg = data.get("message")
    if isinstance(msg, str) and msg.strip():
        return msg.strip()
    return fallback


async def generate(
    provider: str,
    model: str,
    messages: list[dict],
    attachments: list[Attachment] | None = None,
    mode: str = "full",
) -> str:
    if provider not in config.ALLOWED_MODELS or model not in config.ALLOWED_MODELS[provider]:
        raise HTTPException(
            status_code=400,
            detail="That provider/model combination is not enabled in backend/app/config.py.",
        )
    key = config.PROVIDER_KEYS.get(provider, "")
    if not key:
        raise HTTPException(
            status_code=503,
            detail=f"{provider.title()} API key is not configured on the backend.",
        )

    images, doc_context = _prepare_attachments(attachments or [])
    prepared_messages = [dict(m) for m in messages]

    if doc_context:
        for idx in range(len(prepared_messages) - 1, -1, -1):
            if prepared_messages[idx].get("role") == "user":
                base_text = prepared_messages[idx].get("content", "")
                prepared_messages[idx]["content"] = (
                    f"{base_text}\n\n--- ATTACHED STUDY MATERIAL ---\n{doc_context}".strip()
                )
                break

    system_prompt = _select_system_prompt(
        prepared_messages,
        mode=mode,
        has_attachments=bool(images or doc_context),
    )

    timeout_sec = getattr(config, "REQUEST_TIMEOUT", 120)

    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        try:
            if provider == "openai":
                formatted_msgs = []
                last_user_idx = max(
                    (i for i, m in enumerate(prepared_messages) if m.get("role") == "user"),
                    default=-1,
                )
                for i, m in enumerate(prepared_messages):
                    role = m.get("role", "user")
                    text_val = m.get("content", "")
                    if i == last_user_idx and images:
                        parts: list[dict] = []
                        if text_val:
                            parts.append({"type": "text", "text": text_val})
                        for img in images:
                            parts.append(
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:{img.mime_type};base64,{img.content_base64}"
                                    },
                                }
                            )
                        formatted_msgs.append({"role": role, "content": parts})
                    else:
                        formatted_msgs.append({"role": role, "content": text_val})

                payload: dict = {
                    "model": model,
                    "messages": [{"role": "system", "content": system_prompt}, *formatted_msgs],
                }
                if model.startswith("gpt-4"):
                    payload["temperature"] = 0.3

                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json=payload,
                )
                data = _parse_json_response(r, "openai")
                if r.status_code >= 400:
                    raise HTTPException(
                        status_code=502,
                        detail=_extract_error_message(data, "OpenAI request failed."),
                    )
                content = data["choices"][0]["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise HTTPException(status_code=502, detail="OpenAI returned an empty response.")
                return content

            if provider == "gemini":
                contents = []
                last_user_idx = max(
                    (i for i, m in enumerate(prepared_messages) if m.get("role") == "user"),
                    default=-1,
                )
                for i, m in enumerate(prepared_messages):
                    role = "user" if m.get("role") == "user" else "model"
                    parts: list[dict] = []
                    if m.get("content"):
                        parts.append({"text": m["content"]})
                    if i == last_user_idx and images:
                        for img in images:
                            parts.append(
                                {
                                    "inline_data": {
                                        "mime_type": img.mime_type,
                                        "data": img.content_base64,
                                    }
                                }
                            )
                    contents.append({"role": role, "parts": parts})

                gemini_payload: dict = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                }
                if not model.startswith("gemini-4"):
                    gemini_payload["generationConfig"] = {"temperature": 0.3}

                r = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key},
                    json=gemini_payload,
                )
                data = _parse_json_response(r, "gemini")
                if r.status_code >= 400:
                    raise HTTPException(
                        status_code=502,
                        detail=_extract_error_message(data, "Gemini request failed."),
                    )
                candidates = data.get("candidates") or []
                if not candidates:
                    raise HTTPException(status_code=502, detail="Gemini returned no response candidate.")
                parts = candidates[0].get("content", {}).get("parts") or []
                text = "".join(
                    p.get("text", "")
                    for p in parts
                    if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
                )
                if not text.strip():
                    raise HTTPException(status_code=502, detail="Gemini returned an empty response.")
                return text

            # Anthropic
            formatted_anth = []
            last_user_idx = max(
                (i for i, m in enumerate(prepared_messages) if m.get("role") == "user"),
                default=-1,
            )
            for i, m in enumerate(prepared_messages):
                role = "user" if m.get("role") == "user" else "assistant"
                text_val = m.get("content", "")
                if i == last_user_idx and images:
                    blocks: list[dict] = []
                    for img in images:
                        blocks.append(
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": img.mime_type,
                                    "data": img.content_base64,
                                },
                            }
                        )
                    if text_val:
                        blocks.append({"type": "text", "text": text_val})
                    formatted_anth.append({"role": role, "content": blocks})
                else:
                    formatted_anth.append({"role": role, "content": text_val})

            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 4096,
                    "system": system_prompt,
                    "messages": formatted_anth,
                },
            )
            data = _parse_json_response(r, "anthropic")
            if r.status_code >= 400:
                raise HTTPException(
                    status_code=502,
                    detail=_extract_error_message(data, "Anthropic request failed."),
                )
            blocks = data.get("content") or []
            text = "".join(
                b.get("text", "")
                for b in blocks
                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
            )
            if not text.strip():
                raise HTTPException(status_code=502, detail="Anthropic returned an empty response.")
            return text

        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="The AI provider took too long to respond.")
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Could not reach the AI provider.")
        except HTTPException:
            raise
        except (KeyError, IndexError, TypeError, AttributeError):
            raise HTTPException(status_code=502, detail="The AI provider returned an unexpected response.")
