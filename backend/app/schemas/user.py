"""Pydantic schemas for user registration, login, verification, and profiles."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr


class UserRegister(BaseModel):
    """Payload accepted when registering a new local account."""

    model_config = ConfigDict(extra="forbid")

    username: str
    email: EmailStr
    password: str


class UserLogin(BaseModel):
    """Payload accepted for email and password authentication."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str


class UserResponse(BaseModel):
    """Public profile and RBAC role details returned for an authenticated user."""

    id: str
    username: str
    email: EmailStr
    role: Literal["USER", "ADMIN"] = "USER"
    is_demo: bool = False
    createdAt: datetime
    photoUrl: str = ""


class UpdateProfileRequest(BaseModel):
    """Payload accepted when updating a user's avatar photo URL."""

    model_config = ConfigDict(extra="forbid")

    photoUrl: str = ""


class GoogleAuthRequest(BaseModel):
    """Payload containing a Google Sign-In ID token."""

    model_config = ConfigDict(extra="forbid")

    idToken: str


class VerifyEmailRequest(BaseModel):
    """Payload for verifying a registration OTP code."""

    model_config = ConfigDict(extra="forbid")

    email: str
    otp: str


class ResendOTPRequest(BaseModel):
    """Payload for requesting a fresh email verification OTP."""

    model_config = ConfigDict(extra="forbid")

    email: str


class ForgotPasswordRequest(BaseModel):
    """Payload for initiating a password-reset OTP email."""

    model_config = ConfigDict(extra="forbid")

    email: str


class ResetPasswordRequest(BaseModel):
    """Payload for resetting an account password with an OTP."""

    model_config = ConfigDict(extra="forbid")

    email: str
    otp: str
    newPassword: str
