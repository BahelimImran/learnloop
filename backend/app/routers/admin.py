from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import require_roles, log_action
from ..models import RoleEnum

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


@router.patch("/users/{user_id}", response_model=schemas.UserOut)
def update_user(
    user_id: str,
    payload: schemas.AdminUserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.admin)),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.role is not None:
        user.role = payload.role

    db.commit()
    db.refresh(user)

    log_action(
        db, request, "ADMIN_USER_UPDATED", current_user.email,
        f"target={user.email} is_active={user.is_active} role={user.role.value}"
    )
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
