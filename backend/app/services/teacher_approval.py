"""Use case 33: approve or reject a pending teacher (D-012, ADR-006).

Pending teacher = role teacher AND approved_at IS NULL. Rejected = pending + is_active false.
Approve and reject both lock the user row (SELECT ... FOR UPDATE) until the commit, so two
admins acting at once run one after the other and the second gets a 409.
"""
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .. import models


# Use case 33: APPROVE TEACHER - oldest first, rejected (disabled) teachers excluded
def list_pending_teachers(db: Session) -> list[models.User]:
    return (
        db.query(models.User)
        .filter(
            models.User.role == models.RoleEnum.teacher,
            models.User.approved_at.is_(None),
            models.User.is_active.is_(True),
        )
        .order_by(models.User.created_at.asc(), models.User.id.asc())
        .all()
    )


# Use case 33: APPROVE TEACHER - shared lookup + lock + 409 for approve and reject
def lock_pending_teacher(db: Session, user_id: uuid.UUID) -> models.User:
    user = (
        db.query(models.User)
        .filter(models.User.id == str(user_id))  # column is UUID(as_uuid=False)
        .with_for_update()
        .populate_existing()
        .first()
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not user.pending_approval or not user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Not a pending teacher")
    return user


# Use case 33: APPROVE TEACHER - full teacher access at once
def approve_teacher(db: Session, user_id: uuid.UUID) -> models.User:
    user = lock_pending_teacher(db, user_id)
    user.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return user


# Use case 33: APPROVE TEACHER - reject disables the account and deletes mobile + school.
# full_name and email stay, so the audit trail and the AdminPanel row still make sense.
def reject_teacher(db: Session, user_id: uuid.UUID) -> models.User:
    user = lock_pending_teacher(db, user_id)
    user.is_active = False
    user.mobile = None
    user.school_name = None
    db.commit()
    db.refresh(user)
    return user
