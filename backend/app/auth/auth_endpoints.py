"""Authentication, session cookie, CSRF, RBAC revocation, and profile routes."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from motor.motor_asyncio import AsyncIOMotorCollection
from passlib.context import CryptContext
from pydantic import BaseModel, ConfigDict, Field

from app.auth.verify_token import (
    _resolve_collection,
    get_current_user,
    require_admin,
)
from app.core.config import get_settings
from app.core.security import (
    TokenValidationError,
    UserRole,
    clear_auth_cookies,
    create_access_token,
    decode_access_token,
    increment_user_token_version,
    normalize_role,
    revoke_raw_token,
    revoke_token_claims,
    set_auth_cookies,
    set_csrf_cookie,
)
from app.database.db import get_database, get_mongo_client
from app.database.dependencies import (
    get_revoked_tokens_collection,
    get_users_collection,
)
from app.external_services.mail.mailer import generate_otp, send_otp_email
from app.infrastructure.observability.audit import emit_audit_event
from app.infrastructure.observability.scrubbing import mask_email
from app.infrastructure.outbound_http import SafeHTTPClientError, get_safe_http_client
from app.schemas.user import (
    ForgotPasswordRequest,
    GoogleAuthRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserLogin,
    UserRegister,
    UserResponse,
    VerifyEmailRequest,
)


# Always load backend/.env even when app is started from repository root.
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

router = APIRouter(tags=["auth"])

logger = logging.getLogger(__name__)


class UpdateUsernameRequest(BaseModel):
    """Payload accepted when updating the authenticated user's display username."""

    model_config = ConfigDict(extra="forbid")

    new_username: str = Field(..., min_length=3, max_length=30)


class ChangePasswordRequest(BaseModel):
    """Payload accepted when changing the authenticated user's password."""

    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str = Field(..., min_length=8)


def _normalize_email(email: str) -> str:
    """Normalize an email address by trimming whitespace and lowercasing."""
    return str(email or "").strip().lower()


async def _find_user_by_email(
    users_collection: AsyncIOMotorCollection,
    raw_email: str,
    *,
    projection: dict | None = None,
) -> dict | None:
    """Look up a user by exact lowercase email with a case-insensitive fallback."""
    normalized = _normalize_email(raw_email)
    user = await users_collection.find_one({"email": normalized}, projection=projection)
    if user is not None:
        return user
    return await users_collection.find_one(
        {"email": {"$regex": f"^{re.escape(normalized)}$", "$options": "i"}},
        projection=projection,
    )


def _build_user_payload(user: dict) -> dict:
    """Build the safe, public user object returned in auth JSON payloads."""
    created_at = user.get("createdAt")
    if not isinstance(created_at, datetime):
        created_at = datetime.now(timezone.utc)

    return {
        "id": str(user.get("_id")),
        "username": user.get("username") or user.get("name", ""),
        "email": user.get("email", ""),
        "role": normalize_role(user.get("role")),
        "is_demo": bool(user.get("is_demo", False)),
        "createdAt": created_at,
        "photoUrl": user.get("photoUrl", ""),
    }


def _issue_token_for_user(user: dict) -> str:
    """Mint a short-lived signed JWT carrying jti, role, and tokenVersion claims."""
    token, _, _ = create_access_token(
        str(user.get("_id")),
        role=normalize_role(user.get("role")),
        is_demo=bool(user.get("is_demo", False)),
        token_version=int(user.get("tokenVersion", 0)),
    )
    return token


def _build_auth_response(
    request: Request,
    user: dict,
    *,
    status_code: int = status.HTTP_200_OK,
    extra_fields: dict | None = None,
) -> JSONResponse:
    """Build a JSON auth response with HttpOnly JWT and CSRF cookies set."""
    token = _issue_token_for_user(user)
    payload: dict = {"authenticated": True, "user": _build_user_payload(user)}
    if extra_fields:
        payload.update(extra_fields)

    response = JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(payload),
    )
    set_auth_cookies(response, access_token=token, request=request)
    return response


def _to_user_response(user: dict) -> UserResponse:
    """Convert a MongoDB user document into a validated UserResponse model."""
    created_at = user.get("createdAt")
    if not isinstance(created_at, datetime):
        created_at = datetime.now(timezone.utc)

    return UserResponse(
        id=str(user.get("_id")),
        username=user.get("username") or user.get("name", ""),
        email=user.get("email", ""),
        role=normalize_role(user.get("role")),
        is_demo=bool(user.get("is_demo", False)),
        createdAt=created_at,
        photoUrl=user.get("photoUrl", ""),
    )


def _extract_optional_token(request: Request) -> str | None:
    """Extract a session JWT from cookie or Bearer header if present."""
    settings = get_settings().security
    cookie_token = (request.cookies.get(settings.access_token_cookie_name) or "").strip()
    if cookie_token:
        return cookie_token
    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


@router.get("/csrf")
async def get_csrf_token(request: Request, response: Response) -> dict:
    """Ensure a double-submit CSRF cookie is set and return its token value."""
    settings = get_settings().security
    existing = (request.cookies.get(settings.csrf_cookie_name) or "").strip()
    token = set_csrf_cookie(
        response,
        csrf_token=existing if len(existing) >= 16 else None,
        request=request,
        settings=settings,
    )
    return {"csrfToken": token}


@router.post("/register")
async def register(
    payload: UserRegister,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Register a new unverified USER account and send a verification OTP."""
    email = _normalize_email(payload.email)
    existing_user = await _find_user_by_email(users_collection, email)
    if existing_user is not None and existing_user.get("isVerified"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    now = datetime.now(timezone.utc)
    otp = generate_otp()
    hashed_otp = pwd_context.hash(otp)
    otp_expiry = now + timedelta(minutes=10)

    if existing_user is not None:
        await users_collection.update_one(
            {"_id": existing_user["_id"]},
            {
                "$set": {
                    "email": email,
                    "emailOTP": hashed_otp,
                    "emailOTPExpiry": otp_expiry,
                    "isVerified": False,
                }
            },
        )
        try:
            await send_otp_email(
                email,
                "Verify your PortSense account",
                otp,
                "verify",
            )
        except Exception as exc:
            logger.error("OTP email failed for %s: %r", email, exc, exc_info=True)
        return {
            "message": "Verification OTP resent",
            "requiresVerification": True,
        }

    hashed_password = pwd_context.hash(payload.password)
    await users_collection.insert_one(
        {
            "username": payload.username,
            "email": email,
            "password": hashed_password,
            "role": UserRole.USER.value,
            "tokenVersion": 0,
            "createdAt": now,
            "isVerified": False,
            "authProvider": "local",
            "emailOTP": hashed_otp,
            "emailOTPExpiry": otp_expiry,
        }
    )

    try:
        await send_otp_email(
            email,
            "Verify your PortSense account",
            otp,
            "verify",
        )
    except Exception as exc:
        logger.error("OTP email failed for %s: %r", email, exc, exc_info=True)

    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={
            "message": "Registration successful. Please verify your email.",
            "requiresVerification": True,
        },
    )


@router.post("/login")
async def login(
    request: Request,
    payload: UserLogin,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Authenticate via email and password, audit the attempt, and issue HttpOnly cookies."""
    masked_email = mask_email(payload.email)
    user = await _find_user_by_email(users_collection, payload.email)
    if user is None:
        emit_audit_event(
            "auth.login.failure",
            outcome="failure",
            reason="invalid_credentials",
            request=request,
            metadata={"masked_email": masked_email},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user_id_str = str(user.get("_id"))
    user_role = normalize_role(user.get("role"))

    if not user.get("isVerified"):
        emit_audit_event(
            "auth.login.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            actor_role=user_role,
            reason="email_not_verified",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email first",
        )

    if user.get("authProvider") == "google" and not user.get("password"):
        emit_audit_event(
            "auth.login.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            actor_role=user_role,
            reason="google_only_account",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account uses Google Sign-In. Please login with Google.",
        )

    if not pwd_context.verify(payload.password, user.get("password", "")):
        emit_audit_event(
            "auth.login.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            actor_role=user_role,
            reason="invalid_credentials",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user.get("is_demo"):
        db = get_database()
        holdings_collection = db["holdings"]

        # Import DEMO_HOLDINGS inline to avoid circular imports
        from app.database.seeding_data.seed_demo import DEMO_HOLDINGS

        await holdings_collection.delete_many({"userId": user["_id"]})

        now = datetime.now(timezone.utc)
        documents = []
        for item in DEMO_HOLDINGS:
            doc = {
                "userId": user["_id"],
                "ticker": item["ticker"],
                "buyDate": datetime.strptime(item["buyDate"], "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                ),
                "buyPrice": item["buyPrice"],
                "quantity": item["quantity"],
                "assetType": item.get("assetType", "stock"),
                "createdAt": now,
            }
            if item.get("schemeName"):
                doc["schemeName"] = item["schemeName"]
            if item.get("fdRate"):
                doc["fdRate"] = item["fdRate"]
            if item.get("mfCategory"):
                doc["mfCategory"] = item["mfCategory"]
            documents.append(doc)
        await holdings_collection.insert_many(documents)

    emit_audit_event(
        "auth.login.success",
        outcome="success",
        actor_user_id=user_id_str,
        actor_role=user_role,
        request=request,
        metadata={"is_demo": bool(user.get("is_demo", False))},
    )
    return _build_auth_response(request, user)


@router.post("/logout")
async def logout(request: Request):
    """Revoke the active JWT jti in MongoDB, clear session cookies, and emit audit log."""
    settings = get_settings().security
    token = _extract_optional_token(request)
    actor_user_id: str | None = None
    jti_revoked = False
    if token:
        try:
            claims = decode_access_token(token, settings=settings)
            actor_user_id = str(claims.get("sub") or "").strip() or None
        except (TokenValidationError, HTTPException):
            actor_user_id = None
        try:
            revoked_collection = _resolve_collection(
                request, get_revoked_tokens_collection
            )
            jti_revoked = await revoke_raw_token(
                token,
                revoked_collection,
                reason="logout",
                settings=settings,
            )
        except HTTPException:
            # Allow logout cookie clearing even if the database is temporarily unavailable.
            logger.warning("Unable to persist jti revocation during logout")

    emit_audit_event(
        "auth.logout",
        outcome="success",
        actor_user_id=actor_user_id,
        request=request,
        metadata={"jti_revoked": jti_revoked},
    )
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"message": "Logged out successfully"},
    )
    clear_auth_cookies(response, request=request, settings=settings)
    return response


@router.post("/verify-email")
async def verify_email(
    request: Request,
    payload: VerifyEmailRequest,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Verify a user's registration OTP and start an authenticated cookie session."""
    masked_email = mask_email(payload.email)
    user = await _find_user_by_email(
        users_collection,
        payload.email,
        projection={
            "username": 1,
            "email": 1,
            "role": 1,
            "is_demo": 1,
            "tokenVersion": 1,
            "createdAt": 1,
            "photoUrl": 1,
            "isVerified": 1,
            "emailOTP": 1,
            "emailOTPExpiry": 1,
        },
    )
    if user is None:
        emit_audit_event(
            "auth.verify_email.failure",
            outcome="failure",
            reason="user_not_found",
            request=request,
            metadata={"masked_email": masked_email},
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    user_id_str = str(user.get("_id"))
    if user.get("isVerified"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already verified",
        )

    email_otp = user.get("emailOTP")
    if email_otp is None:
        emit_audit_event(
            "auth.verify_email.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            reason="missing_otp",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No OTP found. Please request a new one.",
        )

    email_otp_expiry = user.get("emailOTPExpiry")
    if not isinstance(email_otp_expiry, datetime):
        emit_audit_event(
            "auth.verify_email.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            reason="expired_otp",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired. Please request a new one.",
        )

    # Normalize DB datetimes to UTC-aware before comparison
    if email_otp_expiry.tzinfo is None or email_otp_expiry.tzinfo.utcoffset(email_otp_expiry) is None:
        email_otp_expiry = email_otp_expiry.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > email_otp_expiry:
        emit_audit_event(
            "auth.verify_email.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            reason="expired_otp",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired. Please request a new one.",
        )

    if not pwd_context.verify(payload.otp, email_otp):
        emit_audit_event(
            "auth.verify_email.failure",
            outcome="failure",
            actor_user_id=user_id_str,
            reason="invalid_otp",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP",
        )

    await users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$set": {"isVerified": True, "emailOTP": None, "emailOTPExpiry": None}
        },
    )

    user["isVerified"] = True
    user["emailOTP"] = None
    user["emailOTPExpiry"] = None
    emit_audit_event(
        "auth.verify_email.success",
        outcome="success",
        actor_user_id=user_id_str,
        actor_role=normalize_role(user.get("role")),
        request=request,
    )
    return _build_auth_response(request, user)


@router.post("/resend-otp")
async def resend_otp(
    payload: ResendOTPRequest,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Regenerate and email a fresh verification OTP for an unverified account."""
    email = _normalize_email(payload.email)
    user = await _find_user_by_email(users_collection, email)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User not found",
        )

    if user.get("isVerified"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already verified",
        )

    otp = generate_otp()
    hashed_otp = pwd_context.hash(otp)
    otp_expiry = datetime.now(timezone.utc) + timedelta(minutes=10)

    await users_collection.update_one(
        {"_id": user["_id"]},
        {"$set": {"emailOTP": hashed_otp, "emailOTPExpiry": otp_expiry}},
    )
    await send_otp_email(email, "Verify your PortSense account", otp, "verify")
    return {"message": "OTP resent"}


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Send a password-reset OTP email when a matching local account exists."""
    email = _normalize_email(payload.email)
    user = await _find_user_by_email(users_collection, email)
    if user is None:
        return {"message": "If an account exists, an OTP has been sent."}

    if user.get("authProvider") == "google" and not user.get("password"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account uses Google Sign-In and has no password.",
        )

    otp = generate_otp()
    hashed_otp = pwd_context.hash(otp)
    otp_expiry = datetime.now(timezone.utc) + timedelta(minutes=10)

    await users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "passwordResetOTP": hashed_otp,
                "passwordResetExpiry": otp_expiry,
            }
        },
    )
    await send_otp_email(email, "Reset your PortSense password", otp, "reset")
    return {"message": "If an account exists, an OTP has been sent."}


@router.post("/reset-password")
async def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Reset the user's password via OTP and revoke all existing JWT sessions."""
    user = await _find_user_by_email(
        users_collection,
        payload.email,
        projection={
            "passwordResetOTP": 1,
            "passwordResetExpiry": 1,
        },
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    password_reset_otp = user.get("passwordResetOTP")
    if password_reset_otp is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No reset request found",
        )

    password_reset_expiry = user.get("passwordResetExpiry")
    if not isinstance(password_reset_expiry, datetime):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired",
        )

    # Normalize DB datetimes to UTC-aware before comparison
    if password_reset_expiry.tzinfo is None or password_reset_expiry.tzinfo.utcoffset(password_reset_expiry) is None:
        password_reset_expiry = password_reset_expiry.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > password_reset_expiry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP expired",
        )

    if not pwd_context.verify(payload.otp, password_reset_otp):
        emit_audit_event(
            "auth.password_reset.failure",
            outcome="failure",
            actor_user_id=str(user["_id"]),
            reason="invalid_otp",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OTP",
        )

    hashed = pwd_context.hash(payload.newPassword)
    await users_collection.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "password": hashed,
                "passwordResetOTP": None,
                "passwordResetExpiry": None,
            },
            "$inc": {"tokenVersion": 1},
        },
    )

    token = _extract_optional_token(request)
    if token:
        try:
            revoked_collection = _resolve_collection(
                request, get_revoked_tokens_collection
            )
            await revoke_raw_token(
                token,
                revoked_collection,
                reason="password_reset",
            )
        except HTTPException:
            logger.warning("Unable to persist jti revocation during password reset")

    emit_audit_event(
        "auth.password_reset",
        outcome="success",
        actor_user_id=str(user["_id"]),
        reason="otp_reset",
        request=request,
    )
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"message": "Password reset successful"},
    )
    clear_auth_cookies(response, request=request)
    return response


@router.post("/google", status_code=status.HTTP_200_OK)
async def google_auth(
    request: Request,
    payload: GoogleAuthRequest,
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Verify a Google Sign-In ID token via SafeHTTPClient and issue HttpOnly JWT + CSRF cookies."""
    try:
        http_client = get_safe_http_client()
        response = await http_client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": payload.idToken},
        )
    except SafeHTTPClientError as exc:
        emit_audit_event(
            "auth.google.failure",
            outcome="failure",
            reason="tokeninfo_request_failed",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token",
        ) from exc

    if response.status_code != 200:
        emit_audit_event(
            "auth.google.failure",
            outcome="failure",
            reason="tokeninfo_rejected",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token",
        )

    google_payload = response.json()
    if google_payload.get("aud") != os.getenv("GOOGLE_CLIENT_ID"):
        emit_audit_event(
            "auth.google.failure",
            outcome="failure",
            reason="audience_mismatch",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google token",
        )

    if str(google_payload.get("email_verified")).lower() != "true":
        emit_audit_event(
            "auth.google.failure",
            outcome="failure",
            reason="google_email_unverified",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google email not verified",
        )

    google_id = google_payload.get("sub")
    email = _normalize_email(google_payload.get("email") or "")
    name = google_payload.get("name")
    picture = google_payload.get("picture", "")

    user = await users_collection.find_one({"googleId": google_id})
    if user is not None:
        update_fields = {}
        if not user.get("photoUrl") and picture:
            update_fields["photoUrl"] = picture

        if update_fields:
            await users_collection.update_one(
                {"_id": user["_id"]},
                {"$set": update_fields},
            )
            user.update(update_fields)

        emit_audit_event(
            "auth.google.success",
            outcome="success",
            actor_user_id=str(user["_id"]),
            actor_role=normalize_role(user.get("role")),
            request=request,
            metadata={"created": False},
        )
        return _build_auth_response(request, user)

    user = await _find_user_by_email(users_collection, email)
    if user is not None:
        update_data = {"googleId": google_id, "isVerified": True}
        if not user.get("photoUrl") and picture:
            update_data["photoUrl"] = picture

        await users_collection.update_one(
            {"_id": user["_id"]},
            {"$set": update_data},
        )
        user.update(update_data)
        response_photo = update_data.get("photoUrl") or user.get("photoUrl", "")
        user["photoUrl"] = response_photo
        emit_audit_event(
            "auth.google.success",
            outcome="success",
            actor_user_id=str(user["_id"]),
            actor_role=normalize_role(user.get("role")),
            request=request,
            metadata={"created": False},
        )
        return _build_auth_response(request, user)

    now = datetime.now(timezone.utc)
    insert_result = await users_collection.insert_one(
        {
            "username": name,
            "email": email,
            "googleId": google_id,
            "photoUrl": picture,
            "authProvider": "google",
            "role": UserRole.USER.value,
            "tokenVersion": 0,
            "isVerified": True,
            "password": None,
            "createdAt": now,
        }
    )

    new_user = await users_collection.find_one({"_id": insert_result.inserted_id})
    if new_user is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create Google account",
        )

    emit_audit_event(
        "auth.google.success",
        outcome="success",
        actor_user_id=str(new_user["_id"]),
        actor_role=normalize_role(new_user.get("role")),
        request=request,
        metadata={"created": True},
    )
    return _build_auth_response(
        request, new_user, status_code=status.HTTP_201_CREATED
    )


@router.get("/me", response_model=UserResponse)
async def me(
    request: Request,
    response: Response,
    current_user: dict = Depends(get_current_user),
):
    """Return the authenticated user's profile and ensure a CSRF cookie is set."""
    settings = get_settings().security
    if not request.cookies.get(settings.csrf_cookie_name):
        set_csrf_cookie(response, request=request, settings=settings)
    return _to_user_response(current_user)


@router.put("/update-username")
async def update_username(
    payload: UpdateUsernameRequest,
    current_user: dict = Depends(get_current_user),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Update the authenticated user's username after checking uniqueness."""
    existing_user = await users_collection.find_one(
        {
            "username": {
                "$regex": f"^{re.escape(payload.new_username)}$",
                "$options": "i",
            },
            "_id": {"$ne": current_user.get("_id")},
        }
    )

    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    await users_collection.update_one(
        {"_id": current_user.get("_id")},
        {"$set": {"username": payload.new_username}},
    )

    return {"message": "Username updated successfully"}


@router.put("/update-profile")
async def update_profile(
    payload: UpdateProfileRequest,
    current_user: dict = Depends(get_current_user),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Update the authenticated user's profile photo URL."""
    updated_photo_url = payload.photoUrl.strip()
    await users_collection.update_one(
        {"_id": current_user.get("_id")},
        {"$set": {"photoUrl": updated_photo_url}},
    )

    return {"message": "Profile updated", "photoUrl": updated_photo_url}


@router.put("/change-password")
async def change_password(
    request: Request,
    payload: ChangePasswordRequest,
    current_user: dict = Depends(get_current_user),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Change the user's password, revoke the prior JWT, and rotate session cookies."""
    user = await users_collection.find_one({"_id": current_user.get("_id")})
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if not pwd_context.verify(payload.current_password, user.get("password", "")):
        emit_audit_event(
            "auth.password_change.failure",
            outcome="failure",
            actor_user_id=str(current_user.get("_id")),
            reason="invalid_current_password",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )

    hashed_password = pwd_context.hash(payload.new_password)
    await users_collection.update_one(
        {"_id": current_user.get("_id")},
        {
            "$set": {"password": hashed_password},
            "$inc": {"tokenVersion": 1},
        },
    )

    jwt_payload = getattr(request.state, "jwt_payload", None)
    if isinstance(jwt_payload, dict):
        try:
            revoked_collection = _resolve_collection(
                request, get_revoked_tokens_collection
            )
            await revoke_token_claims(
                jwt_payload,
                revoked_collection,
                reason="password_change",
            )
        except HTTPException:
            logger.warning("Unable to persist jti revocation during password change")

    emit_audit_event(
        "auth.password_changed",
        outcome="success",
        actor_user_id=str(current_user.get("_id")),
        actor_role=normalize_role(current_user.get("role")),
        request=request,
    )
    updated_user = await users_collection.find_one({"_id": current_user.get("_id")})
    return _build_auth_response(
        request,
        updated_user or user,
        extra_fields={"message": "Password changed successfully"},
    )


@router.post("/revoke-sessions")
async def revoke_my_sessions(
    request: Request,
    current_user: dict = Depends(get_current_user),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Revoke the current JWT and invalidate all active sessions for this user."""
    jwt_payload = getattr(request.state, "jwt_payload", None)
    if isinstance(jwt_payload, dict):
        revoked_collection = _resolve_collection(
            request, get_revoked_tokens_collection
        )
        await revoke_token_claims(
            jwt_payload,
            revoked_collection,
            reason="forced_revocation",
        )

    await increment_user_token_version(current_user.get("_id"), users_collection)

    emit_audit_event(
        "auth.sessions_revoked",
        outcome="success",
        actor_user_id=str(current_user.get("_id")),
        actor_role=normalize_role(current_user.get("role")),
        reason="forced_revocation",
        request=request,
    )
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"message": "All sessions revoked"},
    )
    clear_auth_cookies(response, request=request)
    return response


@router.post("/admin/users/{user_id}/revoke")
async def admin_revoke_user_sessions(
    user_id: str,
    request: Request,
    admin_user: dict = Depends(require_admin),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Allow an ADMIN user to force-revoke all active sessions for a target user."""
    try:
        target_id = ObjectId(user_id)
    except InvalidId as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid user id",
        ) from exc

    new_version = await increment_user_token_version(target_id, users_collection)
    if new_version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    emit_audit_event(
        "auth.admin_sessions_revoked",
        outcome="success",
        actor_user_id=str(admin_user.get("_id")),
        actor_role=normalize_role(admin_user.get("role")),
        target_type="user",
        target_id=user_id,
        reason="admin_forced_revocation",
        request=request,
    )
    return {"message": "User sessions revoked", "userId": user_id}


@router.delete("/delete-account")
async def delete_account(
    request: Request,
    current_user: dict = Depends(get_current_user),
    users_collection: AsyncIOMotorCollection = Depends(get_users_collection),
):
    """Delete the authenticated user's account, owned data, and active session."""
    if current_user.get("is_demo") or _normalize_email(current_user.get("email", "")) == "demo@portsense.in":
        emit_audit_event(
            "rbac.denied",
            outcome="denied",
            actor_user_id=str(current_user.get("_id")),
            actor_role=normalize_role(current_user.get("role")),
            reason="demo_account_protected",
            request=request,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo account cannot be deleted",
        )

    jwt_payload = getattr(request.state, "jwt_payload", None)
    if isinstance(jwt_payload, dict):
        try:
            revoked_collection = _resolve_collection(
                request, get_revoked_tokens_collection
            )
            await revoke_token_claims(
                jwt_payload,
                revoked_collection,
                reason="account_deleted",
            )
        except HTTPException:
            logger.warning("Unable to persist jti revocation during account deletion")

    user_id = current_user.get("_id")
    user_id_str = str(user_id)

    db = get_database()
    await db["holdings"].delete_many({"userId": user_id})
    await db["watchlist"].delete_many({"userId": user_id})
    await db["ai_centre_sessions"].delete_many({"user_id": user_id_str})
    await db["ai_centre_messages"].delete_many({"user_id": user_id_str})
    await db["user_memory"].delete_many({"user_id": user_id_str})
    await db["rebalance_plans"].delete_many({"user_id": user_id_str})
    thread_prefix = f"^{re.escape(user_id_str.replace(':', '_'))}:"
    await db["langgraph_checkpoints"].delete_many({"thread_id": {"$regex": thread_prefix}})
    await db["langgraph_checkpoint_writes"].delete_many({"thread_id": {"$regex": thread_prefix}})

    deleted_docs_count = 0
    mongo_client = get_mongo_client()
    if mongo_client is not None:
        rag_db_name = (os.getenv("RAG_DB") or "portsense_rag").strip() or "portsense_rag"
        rag_col_name = (os.getenv("RAG_COLLECTION") or "rag_documents").strip() or "rag_documents"
        rag_del = await mongo_client[rag_db_name][rag_col_name].delete_many(
            {"source": "user_doc", "user_id": user_id_str}
        )
        deleted_docs_count = int(getattr(rag_del, "deleted_count", 0) or 0)
        if deleted_docs_count > 0:
            emit_audit_event(
                "document.delete.bulk",
                outcome="success",
                actor_user_id=user_id_str,
                target_type="user_doc",
                reason="account_deleted",
                request=request,
                metadata={"chunks_deleted": deleted_docs_count},
            )

    try:
        from app.infrastructure.object_storage import build_tenant_prefix, get_object_storage_service

        storage = get_object_storage_service()
        if storage.is_configured:
            await asyncio.to_thread(storage.delete_prefix, build_tenant_prefix(user_id_str))
    except Exception:
        logger.warning("Unable to delete R2 tenant objects during account deletion", exc_info=True)

    await users_collection.delete_one({"_id": user_id})

    emit_audit_event(
        "auth.account_deleted",
        outcome="success",
        actor_user_id=user_id_str,
        actor_role=normalize_role(current_user.get("role")),
        request=request,
    )
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={"message": "Account deleted successfully"},
    )
    clear_auth_cookies(response, request=request)
    return response
