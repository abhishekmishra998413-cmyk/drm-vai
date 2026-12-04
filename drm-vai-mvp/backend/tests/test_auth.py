import httpx
from fastapi.testclient import TestClient
from app import config
from app.main import app


def _valid_chat_payload():
    return {
        "model": "openai:gpt-6-luna",
        "messages": [{"role": "user", "content": "Explain Kirchhoff's current law."}],
    }


def test_chat_requires_backend_supabase_config(monkeypatch):
    monkeypatch.setattr(config, "SUPABASE_URL", "")
    monkeypatch.setattr(config, "SUPABASE_ANON_KEY", "")

    response = TestClient(app).post("/api/chat", json=_valid_chat_payload())
    assert response.status_code == 503
    assert "Supabase configuration is missing" in response.json()["detail"]


def test_chat_rejects_missing_or_malformed_bearer_token(monkeypatch):
    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_ANON_KEY", "anon-key")
    client = TestClient(app)

    r_missing = client.post("/api/chat", json=_valid_chat_payload())
    assert r_missing.status_code == 401

    r_basic = client.post(
        "/api/chat",
        headers={"Authorization": "Basic abc"},
        json=_valid_chat_payload(),
    )
    assert r_basic.status_code == 401

    r_empty = client.post(
        "/api/chat",
        headers={"Authorization": "Bearer   "},
        json=_valid_chat_payload(),
    )
    assert r_empty.status_code == 401


def test_chat_rejects_invalid_supabase_session(monkeypatch):
    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_ANON_KEY", "anon-key")

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            return httpx.Response(401, json={"error": "invalid token"})

    monkeypatch.setattr("app.auth.httpx.AsyncClient", FakeClient)

    response = TestClient(app).post(
        "/api/chat",
        headers={"Authorization": "Bearer bad-token"},
        json=_valid_chat_payload(),
    )
    assert response.status_code == 401
    assert "invalid or expired" in response.json()["detail"]


def test_chat_handles_supabase_network_and_non_json_errors(monkeypatch):
    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_ANON_KEY", "anon-key")

    class NetworkErrorClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            raise httpx.ConnectError("connection failed")

    monkeypatch.setattr("app.auth.httpx.AsyncClient", NetworkErrorClient)
    r_net = TestClient(app).post(
        "/api/chat",
        headers={"Authorization": "Bearer some-token"},
        json=_valid_chat_payload(),
    )
    assert r_net.status_code == 502

    class NonJsonAuthClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            return httpx.Response(200, text="<html>not json</html>")

    monkeypatch.setattr("app.auth.httpx.AsyncClient", NonJsonAuthClient)
    r_json = TestClient(app).post(
        "/api/chat",
        headers={"Authorization": "Bearer some-token"},
        json=_valid_chat_payload(),
    )
    assert r_json.status_code == 502
