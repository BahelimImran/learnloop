import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import require_roles, log_action
from ..models import RoleEnum
from ..services import teacher_approval

router = APIRouter(prefix="/admin", tags=["admin"])


# ---------------------------------------------------------------------------
# Use case 12: ADMIN CONTROL
# ---------------------------------------------------------------------------
@router.get("/users", response_model=list[schemas.UserOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    return db.query(models.User).all()


# Use case 12: ADMIN CONTROL (S-012: user_id is a UUID, so a malformed ID is a 422;
# promoting someone to teacher counts as approval)
@router.patch("/users/{user_id}", response_model=schemas.UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: schemas.AdminUserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    user = db.query(models.User).filter(models.User.id == str(user_id)).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.is_active is not None:
        # Re-enabling changes nothing else: a never-approved teacher is pending again.
        user.is_active = payload.is_active
    if payload.role is not None:
        # Use case 33: APPROVE TEACHER - the admin is the approver, so promotion approves.
        if (
            payload.role == RoleEnum.teacher
            and user.role != RoleEnum.teacher
            and user.approved_at is None
        ):
            user.approved_at = datetime.now(timezone.utc)
        user.role = payload.role

    db.commit()
    db.refresh(user)

    log_action(
        db, request, "ADMIN_USER_UPDATED", current_user.email,
        f"target={user.email} is_active={user.is_active} role={user.role.value}"
    )
    return user


# ---------------------------------------------------------------------------
# S-012 admin actions: pending list, approve, reject.
# Pending teacher = role teacher AND approved_at IS NULL (ADR-006). Logic lives in
# services/teacher_approval.py. Audit names the teacher by email only, never the mobile.
# ---------------------------------------------------------------------------
# Use case 33: APPROVE TEACHER
@router.get("/teachers/pending", response_model=list[schemas.UserOut])
def list_pending_teachers(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    return teacher_approval.list_pending_teachers(db)


# Use case 33: APPROVE TEACHER
@router.post("/teachers/{user_id}/approve", response_model=schemas.UserOut)
def approve_teacher(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    user = teacher_approval.approve_teacher(db, user_id)
    log_action(db, request, "TEACHER_APPROVED", current_user.email, f"target={user.email}")
    return user


# Use case 33: APPROVE TEACHER
@router.post("/teachers/{user_id}/reject", response_model=schemas.UserOut)
def reject_teacher(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    user = teacher_approval.reject_teacher(db, user_id)
    log_action(db, request, "TEACHER_REJECTED", current_user.email, f"target={user.email}")
    return user


# ---------------------------------------------------------------------------
# Use case 11: AUDIT LOGGING (admin view)
# ---------------------------------------------------------------------------
@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    logs = db.query(models.AuditLog).order_by(models.AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": log.id,
            "user_email": log.user_email,
            "action": log.action,
            "ip_address": log.ip_address,
            "detail": log.detail,
            "created_at": log.created_at,
        }
        for log in logs
    ]
