"""Tests for email-only authentication: login, JWT validation, /me endpoint."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import jwt
import pytest
from fastapi.testclient import TestClient

TEST_JWT_SECRET = "test-secret-key"


@pytest.fixture
def client():
    """Create a TestClient with mocked MongoDB and config."""
    with patch("polymarket_analyzer.db.mongodb.get_db") as mock_db, \
         patch("polymarket_analyzer.config.get_settings") as mock_settings, \
         patch("polymarket_analyzer.api.auth.get_settings") as mock_auth_settings:
        settings_mock = MagicMock(
            tavily_api_key="test",
            openai_api_key="test",
            mongodb_uri="mongodb://localhost:27017",
            mongodb_database="test_db",
            openai_model="gpt-4o-mini",
            jwt_secret=TEST_JWT_SECRET,
            host="0.0.0.0",
            port=8000,
            cors_origins=["http://localhost:5173"],
            max_articles=15,
            max_deep_sources=15,
            tavily_timeout=60.0,
            min_relevance_score=0.5,
        )
        mock_settings.return_value = settings_mock
        mock_auth_settings.return_value = settings_mock

        from polymarket_analyzer.api.app import create_app
        app = create_app()
        yield TestClient(app)


def _make_token(email: str, expired: bool = False) -> str:
    """Create a JWT token for testing."""
    now = datetime.now(timezone.utc)
    if expired:
        payload = {"sub": email, "iat": now - timedelta(days=60), "exp": now - timedelta(days=1)}
    else:
        payload = {"sub": email, "iat": now, "exp": now + timedelta(days=30)}
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


class TestLogin:
    @patch("polymarket_analyzer.api.auth.get_or_create_user")
    def test_login_success(self, mock_user, client):
        mock_user.return_value = {
            "email": "user@example.com",
            "created_at": datetime.now(timezone.utc),
            "last_login": datetime.now(timezone.utc),
        }

        response = client.post("/api/auth/login", json={"email": "user@example.com"})

        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "user@example.com"
        assert "token" in data
        # Verify the token is a valid JWT
        decoded = jwt.decode(data["token"], TEST_JWT_SECRET, algorithms=["HS256"])
        assert decoded["sub"] == "user@example.com"

    @patch("polymarket_analyzer.api.auth.get_or_create_user")
    def test_login_normalizes_email(self, mock_user, client):
        mock_user.return_value = {
            "email": "user@example.com",
            "created_at": datetime.now(timezone.utc),
            "last_login": datetime.now(timezone.utc),
        }

        response = client.post("/api/auth/login", json={"email": "  User@Example.COM  "})

        assert response.status_code == 200
        assert response.json()["email"] == "user@example.com"
        mock_user.assert_called_once_with("user@example.com")

    def test_login_invalid_email(self, client):
        response = client.post("/api/auth/login", json={"email": "not-an-email"})
        assert response.status_code == 422  # Pydantic EmailStr validation

    def test_login_missing_email(self, client):
        response = client.post("/api/auth/login", json={})
        assert response.status_code == 422


class TestMe:
    def test_me_with_valid_token(self, client):
        token = _make_token("user@example.com")

        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 200
        assert response.json()["email"] == "user@example.com"

    def test_me_without_token(self, client):
        response = client.get("/api/auth/me")
        assert response.status_code in (401, 403)

    def test_me_with_expired_token(self, client):
        token = _make_token("user@example.com", expired=True)

        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 401
        assert "expired" in response.json()["detail"].lower()

    def test_me_with_invalid_token(self, client):
        response = client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer invalid.token.here"},
        )

        assert response.status_code == 401

    def test_me_with_wrong_secret_token(self, client):
        """Token signed with different secret should be rejected."""
        payload = {
            "sub": "user@example.com",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(days=30),
        }
        token = jwt.encode(payload, "wrong-secret", algorithm="HS256")

        response = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == 401


class TestProtectedRoutes:
    """Verify that protected routes reject unauthenticated requests."""

    def test_analyze_requires_auth(self, client):
        response = client.post(
            "/api/analyze",
            json={"url": "https://polymarket.com/event/test"},
        )
        assert response.status_code in (401, 403)

    def test_analyses_requires_auth(self, client):
        response = client.get("/api/analyses")
        assert response.status_code in (401, 403)

    def test_event_markets_requires_auth(self, client):
        response = client.get("/api/event/markets?url=https://polymarket.com/event/test")
        assert response.status_code in (401, 403)

    @patch("polymarket_analyzer.api.routes.get_analysis")
    def test_analysis_detail_requires_auth(self, mock_get, client):
        response = client.get("/api/analysis/abc123")
        assert response.status_code in (401, 403)

    def test_analysis_logs_requires_auth(self, client):
        response = client.get("/api/analysis/abc123/logs")
        assert response.status_code in (401, 403)

    def test_compare_requires_auth(self, client):
        response = client.post("/api/analysis/abc123/compare")
        assert response.status_code in (401, 403)
