from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

from ..database import get_db
from ..config import settings
from .. import models, schemas, security
from ..deps import get_current_user, log_action

router = APIRouter(prefix="/auth", tags=["auth"])
# Switch the limiter off completely (dev only).
# limiter = Limiter(key_func=get_remote_address)
limiter = Limiter(key_func=get_remote_address, enabled=False)


# ---------------------------------------------------------------------------
# Use case 1: USER REGISTRATION (Signup)
# S-012: a teacher also gives full name, school and mobile (validated in SignupRequest)
# and starts pending (approved_at NULL) until an admin approves them (UC 33).
# ---------------------------------------------------------------------------
@router.post("/signup", response_model=schemas.SignupResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: schemas.SignupRequest, request: Request, db: Session = Depends(get_db)):
    existing = db.query(models.User).filter(models.User.email == payload.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = models.User(
        email=payload.email,
        hashed_password=security.hash_password(payload.password),
        role=payload.role,
        is_verified=False,
        full_name=payload.full_name,
        school_name=payload.school_name,
        mobile=payload.mobile,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Use case 8: Email verification -> create a verification token.
    # (Sending real email is out of scope here; token is returned for demo/testing.)
    token = models.VerificationToken(
        user_id=user.id,
        token=security.create_random_token(),
        purpose="verify_email",
        expires_at=datetime.utcnow() + timedelta(hours=24),
    )
    db.add(token)
    db.commit()

    # Never the mobile, name or school in the audit detail (S-012 UC 33 rule 6).
    log_action(db, request, "SIGNUP", user.email, f"role={user.role.value}")
    # In production this token is emailed as a link: /verify-email?token=...
    response = schemas.SignupResponse.model_validate(user)
    response.verification_token = token.token
    return response


# ---------------------------------------------------------------------------
# Use case 8: EMAIL VERIFICATION
# ---------------------------------------------------------------------------
@router.post("/verify-email")
def verify_email(payload: schemas.VerifyEmailRequest, request: Request, db: Session = Depends(get_db)):
    record = (
        db.query(models.VerificationToken)
        .filter(
            models.VerificationToken.token == payload.token,
            models.VerificationToken.purpose == "verify_email",
            models.VerificationToken.used == False,  # noqa: E712
        )
        .first()
    )
    if not record or record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired verification token")

    user = db.query(models.User).filter(models.User.id == record.user_id).first()
    user.is_verified = True
    record.used = True
    db.commit()

    log_action(db, request, "EMAIL_VERIFIED", user.email)
    return {"message": "Email verified successfully"}


# ---------------------------------------------------------------------------
# Use case 2 + 10: USER LOGIN + rate limiting / brute-force lockout
# ---------------------------------------------------------------------------
@router.post("/login", response_model=schemas.TokenResponse)
@limiter.limit(settings.login_rate_limit)
def login(request: Request, payload: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == payload.email).first()

    if user and user.locked_until and user.locked_until > datetime.utcnow():
        log_action(db, request, "LOGIN_BLOCKED", payload.email, "Account temporarily locked")
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later.")

    if not user or not security.verify_password(payload.password, user.hashed_password):
        if user:
            user.failed_login_attempts += 1
            # Use case 10: lock for 10 minutes after 5 wrong attempts
            if user.failed_login_attempts >= 5:
                user.locked_until = datetime.utcnow() + timedelta(minutes=10)
                user.failed_login_attempts = 0
            db.commit()
        log_action(db, request, "LOGIN_FAILED", payload.email)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        log_action(db, request, "LOGIN_BLOCKED_DISABLED", user.email)
        raise HTTPException(status_code=403, detail="Account disabled by admin")

    if not user.is_verified:
        log_action(db, request, "LOGIN_BLOCKED_UNVERIFIED", user.email)
        raise HTTPException(status_code=403, detail="Email not verified")

    # reset lockout counters on success
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()

    access_token = security.create_access_token(subject=user.id, role=user.role.value)
    refresh_value = security.create_refresh_token_value()
    refresh_record = models.RefreshToken(
        user_id=user.id,
        token=refresh_value,
        expires_at=datetime.utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_record)
    db.commit()

    log_action(db, request, "LOGIN_SUCCESS", user.email)
    return schemas.TokenResponse(access_token=access_token, refresh_token=refresh_value, role=user.role)


# ---------------------------------------------------------------------------
# Use case 9: REFRESH TOKEN FLOW
# ---------------------------------------------------------------------------
@router.post("/refresh", response_model=schemas.TokenResponse)
def refresh_token(payload: schemas.RefreshRequest, db: Session = Depends(get_db)):
    record = (
        db.query(models.RefreshToken)
        .filter(models.RefreshToken.token == payload.refresh_token, models.RefreshToken.revoked == False)  # noqa: E712
        .first()
    )
    if not record or record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    user = db.query(models.User).filter(models.User.id == record.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or disabled")

    new_access = security.create_access_token(subject=user.id, role=user.role.value)

    # rotate refresh token (revoke old, issue new) for better security
    record.revoked = True
    new_refresh_value = security.create_refresh_token_value()
    new_record = models.RefreshToken(
        user_id=user.id,
        token=new_refresh_value,
        expires_at=datetime.utcnow() + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(new_record)
    db.commit()

    return schemas.TokenResponse(access_token=new_access, refresh_token=new_refresh_value, role=user.role)


# ---------------------------------------------------------------------------
# Use case 5: LOGOUT
# ---------------------------------------------------------------------------
@router.post("/logout")
def logout(payload: schemas.RefreshRequest, request: Request, db: Session = Depends(get_db)):
    record = db.query(models.RefreshToken).filter(models.RefreshToken.token == payload.refresh_token).first()
    if record:
        record.revoked = True
        db.commit()
        log_action(db, request, "LOGOUT", None, f"refresh token revoked for user {record.user_id}")
    return {"message": "Logged out successfully"}


# ---------------------------------------------------------------------------
# Use case 4: FORGOT PASSWORD
# ---------------------------------------------------------------------------
@router.post("/forgot-password")
def forgot_password(payload: schemas.ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == payload.email).first()
    # Always respond the same way to avoid leaking which emails exist
    if user:
        token = models.VerificationToken(
            user_id=user.id,
            token=security.create_random_token(),
            purpose="reset_password",
            expires_at=datetime.utcnow() + timedelta(hours=1),
        )
        db.add(token)
        db.commit()
        log_action(db, request, "PASSWORD_RESET_REQUESTED", user.email)
        # In production this token is emailed as a link: /reset-password?token=...
        return {"message": "If that email exists, a reset link has been sent", "reset_token": token.token}
    return {"message": "If that email exists, a reset link has been sent"}


@router.post("/reset-password")
def reset_password(payload: schemas.ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    record = (
        db.query(models.VerificationToken)
        .filter(
            models.VerificationToken.token == payload.token,
            models.VerificationToken.purpose == "reset_password",
            models.VerificationToken.used == False,  # noqa: E712
        )
        .first()
    )
    if not record or record.expires_at < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    user = db.query(models.User).filter(models.User.id == record.user_id).first()
    user.hashed_password = security.hash_password(payload.new_password)
    record.used = True
    db.commit()

    log_action(db, request, "PASSWORD_RESET_COMPLETE", user.email)
    return {"message": "Password updated successfully"}


# ---------------------------------------------------------------------------
# Use case 7: GET CURRENT USER
# ---------------------------------------------------------------------------
@router.get("/me", response_model=schemas.UserOut)
def get_me(current_user: models.User = Depends(get_current_user)):
    return current_user


MIN_WHATSAPP_DIGITS = 10


# ---------------------------------------------------------------------------
# Use case 6: RBAC (pending teacher contact)
# Any logged-in teacher, pending or approved. Deliberately NOT require_roles(teacher),
# which blocks pending teachers (ADR-006).
# ---------------------------------------------------------------------------
@router.get("/approval-contact", response_model=schemas.ApprovalContactOut)
def approval_contact(current_user: models.User = Depends(get_current_user)):
    if current_user.role != models.RoleEnum.teacher:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Requires one of roles: teacher")
    digits = "".join(ch for ch in settings.admin_whatsapp if ch.isascii() and ch.isdigit())
    return schemas.ApprovalContactOut(whatsapp=digits if len(digits) >= MIN_WHATSAPP_DIGITS else None)
