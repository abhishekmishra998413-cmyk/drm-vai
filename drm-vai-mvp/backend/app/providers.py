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

    system_prompt = _select_system_prompt(messages)

    async with httpx.AsyncClient(timeout=90) as client:
        try:
            if provider == "openai":
                openai_payload: dict = {
                    "model": model,
                    "messages": [{"role": "system", "content": system_prompt}, *messages],
                }
                # GPT-5 reasoning-tier models reject legacy sampling params like temperature.
                if model.startswith("gpt-4"):
                    openai_payload["temperature"] = 0.4

                r = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {key}"},
                    json=openai_payload,
                )
                data = _parse_json_response(r, "openai")
                if r.status_code >= 400:
                    raise HTTPException(
                        status_code=502,
                        detail=_extract_error_message(data, "OpenAI request failed."),
                    )
                choices = data.get("choices")
                if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                    raise HTTPException(
                        status_code=502,
                        detail="OpenAI returned no completion choices.",
                    )
                message = choices[0].get("message")
                if not isinstance(message, dict):
                    raise HTTPException(
                        status_code=502,
                        detail="OpenAI returned an invalid message object.",
                    )
                content = message.get("content")
                if not isinstance(content, str) or not content.strip():
                    raise HTTPException(
                        status_code=502,
                        detail="OpenAI returned an empty response.",
                    )
                return content

            if provider == "gemini":
                contents = [
                    {
                        "role": "user" if m["role"] == "user" else "model",
                        "parts": [{"text": m["content"]}],
                    }
                    for m in messages
                ]
                gemini_payload: dict = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                }
                # Gemini 4 deprecates/rejects custom temperature in generationConfig.
                if not model.startswith("gemini-4"):
                    gemini_payload["generationConfig"] = {"temperature": 0.4}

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
                candidates = data.get("candidates")
                if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
                    prompt_feedback = data.get("promptFeedback")
                    block_reason = (
                        prompt_feedback.get("blockReason")
                        if isinstance(prompt_feedback, dict)
                        else None
                    )
                    if block_reason:
                        raise HTTPException(
                            status_code=502,
                            detail=f"Gemini blocked the prompt ({block_reason}).",
                        )
                    raise HTTPException(status_code=502, detail="Gemini returned no response candidate.")

                candidate = candidates[0]
                content = candidate.get("content")
                parts = content.get("parts") if isinstance(content, dict) else None
                if not isinstance(parts, list) or not parts:
                    finish_reason = candidate.get("finishReason")
                    if finish_reason:
                        raise HTTPException(
                            status_code=502,
                            detail=f"Gemini did not return text content ({finish_reason}).",
                        )
                    raise HTTPException(status_code=502, detail="Gemini returned an empty response.")

                # Exclude internal reasoning blocks (marked with thought=True) from user-visible output.
                text = "".join(
                    p.get("text", "")
                    for p in parts
                    if isinstance(p, dict)
                    and not p.get("thought")
                    and isinstance(p.get("text"), str)
                )
                if not text.strip():
                    raise HTTPException(status_code=502, detail="Gemini returned an empty response.")
                return text

            # Claude 5.5 rejects temperature/top_p in Messages API.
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
                    "messages": messages,
                },
            )
            data = _parse_json_response(r, "anthropic")
            if r.status_code >= 400:
                raise HTTPException(
                    status_code=502,
                    detail=_extract_error_message(data, "Anthropic request failed."),
                )
            blocks = data.get("content")
            if not isinstance(blocks, list):
                raise HTTPException(
                    status_code=502,
                    detail="Anthropic returned an unexpected response.",
                )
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
