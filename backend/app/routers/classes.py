import random
import string

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import get_current_user, require_roles, log_action
from ..models import RoleEnum

router = APIRouter(tags=["classes"])


def generate_join_code(db: Session, length: int = 6) -> str:
    while True:
        code = "".join(random.choices(string.ascii_uppercase + string.digits, k=length))
        if not db.query(models.ClassRoom).filter(models.ClassRoom.join_code == code).first():
            return code


# ---------------------------------------------------------------------------
# Use case 13: CREATE CLASS (Teacher)
# ---------------------------------------------------------------------------
@router.post("/teacher/class", response_model=schemas.ClassOut, status_code=201)
def create_class(
    payload: schemas.ClassCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    class_room = models.ClassRoom(
        name=payload.name,
        teacher_id=current_user.id,
        join_code=generate_join_code(db),
    )
    db.add(class_room)
    db.commit()
    db.refresh(class_room)
    log_action(db, request, "CLASS_CREATED", current_user.email, class_room.name)
    return class_room


@router.get("/teacher/classes", response_model=list[schemas.ClassOut])
def list_my_classes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return db.query(models.ClassRoom).filter(models.ClassRoom.teacher_id == current_user.id).all()


# ---------------------------------------------------------------------------
# Use case 14: JOIN CLASS (Student)
# ---------------------------------------------------------------------------
@router.post("/student/join-class", status_code=201)
def join_class(
    payload: schemas.JoinClassRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    class_room = db.query(models.ClassRoom).filter(models.ClassRoom.join_code == payload.join_code).first()
    if not class_room:
        raise HTTPException(status_code=404, detail="Invalid join code")

    existing = (
        db.query(models.ClassMembership)
        .filter(
            models.ClassMembership.student_id == current_user.id,
            models.ClassMembership.class_id == class_room.id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Already joined this class")

    membership = models.ClassMembership(student_id=current_user.id, class_id=class_room.id)
    db.add(membership)
    db.commit()

    log_action(db, request, "CLASS_JOINED", current_user.email, class_room.name)
    return {"message": f"Joined class '{class_room.name}' successfully", "class_id": class_room.id}


@router.get("/student/classes", response_model=list[schemas.ClassOut])
def list_joined_classes(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    memberships = (
        db.query(models.ClassRoom)
        .join(models.ClassMembership, models.ClassMembership.class_id == models.ClassRoom.id)
        .filter(models.ClassMembership.student_id == current_user.id)
        .all()
    )
    return memberships


@router.get("/teacher/class/{class_id}/students")
def list_class_students(
    class_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    class_room = db.query(models.ClassRoom).filter(models.ClassRoom.id == class_id).first()
    if not class_room or class_room.teacher_id != current_user.id:
        raise HTTPException(status_code=404, detail="Class not found")

    rows = (
        db.query(models.User)
        .join(models.ClassMembership, models.ClassMembership.student_id == models.User.id)
        .filter(models.ClassMembership.class_id == class_id)
        .all()
    )
    return [{"id": s.id, "email": s.email} for s in rows]
