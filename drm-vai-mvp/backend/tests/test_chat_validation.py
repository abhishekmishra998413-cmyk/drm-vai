from fastapi.testclient import TestClient
from app import config
from app.auth import require_user
from app.main import app


def _override_user():
    return {"id": "user-123", "email": "student@example.com"}


def test_chat_validation_rejects_empty_or_blank_messages():
    app.dependency_overrides[require_user] = _override_user
    try:
        client = TestClient(app)

        r_empty = client.post(
            "/api/chat",
            json={"model": "openai:gpt-6-luna", "messages": []},
        )
        assert r_empty.status_code == 422

        r_blank = client.post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [{"role": "user", "content": "   "}],
            },
        )
        assert r_blank.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_chat_validation_requires_latest_message_from_user():
    app.dependency_overrides[require_user] = _override_user
    try:
        response = TestClient(app).post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi there"},
                ],
            },
        )
        assert response.status_code == 400
        assert "latest message" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_chat_validation_rejects_oversized_context():
    app.dependency_overrides[require_user] = _override_user
    try:
        messages = [
            {"role": "user", "content": "a" * 18000},
            {"role": "assistant", "content": "b" * 18000},
            {"role": "user", "content": "c" * 15000},
        ]
        response = TestClient(app).post(
            "/api/chat",
            json={"model": "openai:gpt-6-luna", "messages": messages},
        )
        assert response.status_code == 413
    finally:
        app.dependency_overrides.clear()


def test_chat_validation_rejects_bad_model_format_and_disallowed_model():
    app.dependency_overrides[require_user] = _override_user
    try:
        client = TestClient(app)

        r_no_colon = client.post(
            "/api/chat",
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
        assert r_no_colon.status_code == 400

        r_empty_part = client.post(
            "/api/chat",
            json={
                "model": "openai:",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
        assert r_empty_part.status_code == 400

        r_disallowed = client.post(
            "/api/chat",
            json={
                "model": "openai:non-existent-model",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        )
        assert r_disallowed.status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_chat_returns_503_when_provider_key_missing(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_KEYS, "openai", "")
    app.dependency_overrides[require_user] = _override_user
    try:
        response = TestClient(app).post(
            "/api/chat",
            json={
                "model": "openai:gpt-6-luna",
                "messages": [{"role": "user", "content": "Explain Ohm's law"}],
            },
        )
        assert response.status_code == 503
        assert "not configured" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()
