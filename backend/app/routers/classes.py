import random
import string
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import get_current_user, require_roles, log_action
from ..models import RoleEnum
from ..services.ownership import get_owned_class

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
    # Use case 13: grade (1-12) and trimmed name are validated by schemas.ClassCreate (422)
    class_room = models.ClassRoom(
        name=payload.name,
        grade=payload.grade,
        teacher_id=current_user.id,
        join_code=generate_join_code(db),
    )
    db.add(class_room)
    db.commit()
    db.refresh(class_room)
    log_action(
        db, request, "CLASS_CREATED", current_user.email,
        f"name={class_room.name} grade={class_room.grade}",
    )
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


# Use case 13: CREATE CLASS - one of the teacher's own classes (ClassDetail header)
@router.get("/teacher/class/{class_id}", response_model=schemas.ClassOut)
def get_my_class(
    class_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return get_owned_class(db, class_id, current_user)


# Use case 13: CREATE CLASS - roster of the teacher's own class (used by UC 16 assign)
@router.get("/teacher/class/{class_id}/students", response_model=list[schemas.StudentOut])
def list_class_students(
    class_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    class_room = get_owned_class(db, class_id, current_user)

    return (
        db.query(models.User)
        .join(models.ClassMembership, models.ClassMembership.student_id == models.User.id)
        .filter(models.ClassMembership.class_id == class_room.id)
        .all()
    )
