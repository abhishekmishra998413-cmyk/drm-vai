import httpx
from fastapi.testclient import TestClient
from app import config
from app.auth import require_user
from app.main import app


def _override_user():
    return {"id": "user-123", "email": "student@example.com"}


def _make_fake_client(handler):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            return handler(url, headers or {}, json)

    return FakeClient


def test_models_endpoint_returns_only_configured_providers(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "openai", "")
    monkeypatch.setitem(config.PROVIDER_KEYS, "gemini", "secret-gemini-key")
    monkeypatch.setitem(config.PROVIDER_KEYS, "anthropic", "")
    app.dependency_overrides[require_user] = _override_user
    try:
        response = TestClient(app).get("/api/models")
        assert response.status_code == 200
        models = response.json()["models"]
        assert len(models) > 0
        assert all(m["provider"] == "gemini" for m in models)
        assert any(m["value"] == "gemini:gemini-4-hydrogen" for m in models)
    finally:
        app.dependency_overrides.clear()


def test_gemini_uses_header_filters_thoughts_and_omits_temperature(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "gemini", "secret-gemini-key")
    captured = {}

    def handler(url, headers, payload):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = payload
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Internal reasoning...", "thought": True},
                                {"text": "42"},
                            ]
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr("app.providers.httpx.AsyncClient", _make_fake_client(handler))
    app.dependency_overrides[require_user] = _override_user
    try:
        response = TestClient(app).post(
            "/api/chat",
            json={
                "model": "gemini:gemini-4-hydrogen",
                "messages": [{"role": "user", "content": "What is 6 * 7?"}],
            },
        )
        assert response.status_code == 200
        assert response.json()["answer"] == "42"
        assert "key=" not in captured["url"]
        assert "secret-gemini-key" not in captured["url"]
        assert captured["headers"].get("x-goog-api-key") == "secret-gemini-key"
        assert "generationConfig" not in captured["payload"]
    finally:
        app.dependency_overrides.clear()


def test_gemini_handles_blocked_or_missing_candidates(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "gemini", "secret-gemini-key")
    app.dependency_overrides[require_user] = _override_user
    try:
        monkeypatch.setattr(
            "app.providers.httpx.AsyncClient",
            _make_fake_client(
                lambda u, h, p: httpx.Response(
                    200,
                    json={"promptFeedback": {"blockReason": "SAFETY"}},
                )
            ),
        )
        r_blocked = TestClient(app).post(
            "/api/chat",
            json={
                "model": "gemini:gemini-4-hydrogen",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_blocked.status_code == 502
        assert "SAFETY" in r_blocked.json()["detail"]

        monkeypatch.setattr(
            "app.providers.httpx.AsyncClient",
            _make_fake_client(
                lambda u, h, p: httpx.Response(
                    200,
                    json={"candidates": [{"finishReason": "SAFETY"}]},
                )
            ),
        )
        r_no_parts = TestClient(app).post(
            "/api/chat",
            json={
                "model": "gemini:gemini-4-hydrogen",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_no_parts.status_code == 502
        assert "SAFETY" in r_no_parts.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_openai_gpt6_omits_temperature_and_handles_null_or_non_json(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "openai", "secret-openai-key")
    captured = {}
    app.dependency_overrides[require_user] = _override_user
    try:
        def ok_handler(u, h, p):
            captured["payload"] = p
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]},
            )

        monkeypatch.setattr("app.providers.httpx.AsyncClient", _make_fake_client(ok_handler))
        r_ok = TestClient(app).post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_ok.status_code == 200
        assert "temperature" not in captured["payload"]

        monkeypatch.setattr(
            "app.providers.httpx.AsyncClient",
            _make_fake_client(
                lambda u, h, p: httpx.Response(
                    200,
                    json={"choices": [{"message": {"role": "assistant", "content": None}}]},
                )
            ),
        )
        r_null = TestClient(app).post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_null.status_code == 502
        assert "empty response" in r_null.json()["detail"].lower()

        monkeypatch.setattr(
            "app.providers.httpx.AsyncClient",
            _make_fake_client(
                lambda u, h, p: httpx.Response(502, text="<html>Bad Gateway</html>")
            ),
        )
        r_html = TestClient(app).post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_html.status_code == 502
        assert "non-JSON" in r_html.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_anthropic_omits_temperature_and_handles_upstream_error_and_timeout(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "anthropic", "secret-anthropic-key")
    captured = {}
    app.dependency_overrides[require_user] = _override_user
    try:
        def err_handler(u, h, p):
            captured["payload"] = p
            return httpx.Response(
                400,
                json={"error": {"message": "Invalid model specified."}},
            )

        monkeypatch.setattr("app.providers.httpx.AsyncClient", _make_fake_client(err_handler))
        r_err = TestClient(app).post(
            "/api/chat",
            json={
                "model": "anthropic:claude-haiku-5-5",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_err.status_code == 502
        assert "Invalid model specified." in r_err.json()["detail"]
        assert "temperature" not in captured["payload"]

        def raise_timeout(u, h, p):
            raise httpx.ReadTimeout("timed out")

        monkeypatch.setattr("app.providers.httpx.AsyncClient", _make_fake_client(raise_timeout))
        r_timeout = TestClient(app).post(
            "/api/chat",
            json={
                "model": "anthropic:claude-haiku-5-5",
                "messages": [{"role": "user", "content": "Test"}],
            },
        )
        assert r_timeout.status_code == 504
    finally:
        app.dependency_overrides.clear()
