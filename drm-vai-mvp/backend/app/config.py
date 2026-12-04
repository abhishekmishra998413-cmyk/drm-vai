import os
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
CORS_ORIGINS = [
    x.strip().rstrip("/")
    for x in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
    if x.strip()
]
PROVIDER_KEYS = {
    "openai": os.getenv("OPENAI_API_KEY", "").strip(),
    "gemini": os.getenv("GEMINI_API_KEY", "").strip(),
    "anthropic": os.getenv("ANTHROPIC_API_KEY", "").strip(),
}

MODEL_CATALOG = [
    {
        "value": "openai:gpt-6-luna",
        "provider": "openai",
        "model": "gpt-6-luna",
        "label": "OpenAI · GPT-6 Luna",
    },
    {
        "value": "openai:gpt-6.2-sol",
        "provider": "openai",
        "model": "gpt-6.2-sol",
        "label": "OpenAI · GPT-6.2 Sol",
    },
    {
        "value": "openai:gpt-4o-mini",
        "provider": "openai",
        "model": "gpt-4o-mini",
        "label": "OpenAI · GPT-4o mini",
    },
    {
        "value": "openai:gpt-4o",
        "provider": "openai",
        "model": "gpt-4o",
        "label": "OpenAI · GPT-4o",
    },
    {
        "value": "gemini:gemini-4-hydrogen",
        "provider": "gemini",
        "model": "gemini-4-hydrogen",
        "label": "Gemini · 4 Hydrogen",
    },
    {
        "value": "gemini:gemini-4-neon",
        "provider": "gemini",
        "model": "gemini-4-neon",
        "label": "Gemini · 4 Neon",
    },
    {
        "value": "gemini:gemini-3.5-flash-lite",
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
        "label": "Gemini · 3.5 Flash-Lite",
    },
    {
        "value": "anthropic:claude-haiku-5-5",
        "provider": "anthropic",
        "model": "claude-haiku-5-5",
        "label": "Anthropic · Claude Haiku 5.5",
    },
    {
        "value": "anthropic:claude-sonnet-5-5",
        "provider": "anthropic",
        "model": "claude-sonnet-5-5",
        "label": "Anthropic · Claude Sonnet 5.5",
    },
]

ALLOWED_MODELS = {
    provider: {entry["model"] for entry in MODEL_CATALOG if entry["provider"] == provider}
    for provider in ("openai", "gemini", "anthropic")
}


def get_configured_models() -> list[dict]:
    return [
        entry
        for entry in MODEL_CATALOG
        if PROVIDER_KEYS.get(entry["provider"], "")
        and entry["model"] in ALLOWED_MODELS.get(entry["provider"], set())
    ]
