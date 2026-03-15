"""Email-only authentication: routes and dependency."""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr

from polymarket_analyzer.config import get_settings
from polymarket_analyzer.db.mongodb import get_or_create_user

logger = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
_bearer = HTTPBearer()

TOKEN_EXPIRY_DAYS = 30


# --- Models ---


class LoginRequest(BaseModel):
    email: EmailStr


class LoginResponse(BaseModel):
    token: str
    email: str


class UserResponse(BaseModel):
    email: str


# --- Helpers ---


def _create_token(email: str) -> str:
    settings = get_settings()
    payload = {
        "sub": email,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(days=TOKEN_EXPIRY_DAYS),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def _decode_token(token: str) -> str:
    """Decode JWT and return email. Raises HTTPException on failure."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        email: str | None = payload.get("sub")
        if not email:
            raise HTTPException(status_code=401, detail="Invalid token")
        return email
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


# --- Dependency ---


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> str:
    """FastAPI dependency: extract and validate the current user's email from JWT."""
    return _decode_token(credentials.credentials)


# --- Routes ---


@auth_router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """Login or register with email only. Returns a JWT token."""
    email = request.email.lower().strip()
    get_or_create_user(email)
    token = _create_token(email)
    return LoginResponse(token=token, email=email)


@auth_router.get("/me", response_model=UserResponse)
async def get_me(email: str = Depends(get_current_user)):
    """Get the current authenticated user."""
    return UserResponse(email=email)
