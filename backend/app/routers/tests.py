import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import require_roles, log_action
from ..models import RoleEnum, SubmissionStatus

router = APIRouter(prefix="/test", tags=["tests"])


# ---------------------------------------------------------------------------
# Use case 15: CREATE TEST (Teacher)
# ---------------------------------------------------------------------------
@router.post("/create", response_model=schemas.TestOut, status_code=201)
def create_test(
    payload: schemas.TestCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    class_room = db.query(models.ClassRoom).filter(models.ClassRoom.id == payload.class_id).first()
    if not class_room or class_room.teacher_id != current_user.id:
        raise HTTPException(status_code=404, detail="Class not found")

    test = models.Test(
        title=payload.title,
        class_id=payload.class_id,
        questions=json.dumps(payload.questions or []),
    )
    db.add(test)
    db.commit()
    db.refresh(test)

    log_action(db, request, "TEST_CREATED", current_user.email, test.title)
    return test


@router.get("/class/{class_id}", response_model=list[schemas.TestOut])
def list_class_tests(
    class_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return db.query(models.Test).filter(models.Test.class_id == class_id).all()


# ---------------------------------------------------------------------------
# Use case 16: ASSIGN TEST (CORE USE CASE) - targeted assignment, not whole class
# ---------------------------------------------------------------------------
@router.post("/assign", response_model=list[schemas.AssignmentOut], status_code=201)
def assign_test(
    payload: schemas.AssignTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    test = db.query(models.Test).filter(models.Test.id == payload.test_id).first()
    if not test:
        raise HTTPException(status_code=404, detail="Test not found")
    class_room = db.query(models.ClassRoom).filter(models.ClassRoom.id == test.class_id).first()
    if not class_room or class_room.teacher_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not your class")

    created = []
    for student_id in payload.student_ids:
        exists = (
            db.query(models.TestAssignment)
            .filter(
                models.TestAssignment.test_id == payload.test_id,
                models.TestAssignment.student_id == student_id,
            )
            .first()
        )
        if exists:
            continue
        assignment = models.TestAssignment(test_id=payload.test_id, student_id=student_id)
        db.add(assignment)
        created.append(assignment)

    db.commit()
    for a in created:
        db.refresh(a)

    log_action(
        db, request, "TEST_ASSIGNED", current_user.email,
        f"test={test.title} students={len(payload.student_ids)}"
    )
    return created


# ---------------------------------------------------------------------------
# Use case 17: ATTEMPT TEST (Student) - list assigned tests
# ---------------------------------------------------------------------------
@router.get("/student/tests", response_model=list[schemas.StudentTestOut])
def list_student_tests(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    rows = (
        db.query(models.TestAssignment, models.Test)
        .join(models.Test, models.Test.id == models.TestAssignment.test_id)
        .filter(models.TestAssignment.student_id == current_user.id)
        .all()
    )
    return [
        schemas.StudentTestOut(
            assignment_id=a.id, test_id=t.id, title=t.title, status=a.status
        )
        for a, t in rows
    ]


@router.get("/student/tests/{assignment_id}")
def get_test_for_attempt(
    assignment_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    assignment = (
        db.query(models.TestAssignment)
        .filter(models.TestAssignment.id == assignment_id, models.TestAssignment.student_id == current_user.id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    test = db.query(models.Test).filter(models.Test.id == assignment.test_id).first()

    if assignment.status == SubmissionStatus.assigned:
        assignment.status = SubmissionStatus.in_progress
        db.commit()

    return {
        "assignment_id": assignment.id,
        "test_id": test.id,
        "title": test.title,
        "questions": json.loads(test.questions or "[]"),
        "status": assignment.status,
    }


# ---------------------------------------------------------------------------
# Use case 18: SUBMIT TEST (Student)
# ---------------------------------------------------------------------------
@router.post("/submit/{assignment_id}", response_model=schemas.AssignmentOut)
def submit_test(
    assignment_id: str,
    payload: schemas.SubmitTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    from datetime import datetime

    assignment = (
        db.query(models.TestAssignment)
        .filter(models.TestAssignment.id == assignment_id, models.TestAssignment.student_id == current_user.id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if assignment.status == SubmissionStatus.completed:
        raise HTTPException(status_code=400, detail="Test already submitted")

    assignment.answers = json.dumps(payload.answers)
    assignment.status = SubmissionStatus.completed
    assignment.submitted_at = datetime.utcnow()
    db.commit()
    db.refresh(assignment)

    log_action(db, request, "TEST_SUBMITTED", current_user.email, f"assignment={assignment_id}")
    return assignment


# ---------------------------------------------------------------------------
# Use case 19: TRACK PROGRESS (Teacher)
# ---------------------------------------------------------------------------
@router.get("/results", response_model=list[schemas.ProgressRow])
def track_progress(
    class_id: str = None,
    test_id: str = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    query = (
        db.query(models.TestAssignment, models.Test, models.User)
        .join(models.Test, models.Test.id == models.TestAssignment.test_id)
        .join(models.User, models.User.id == models.TestAssignment.student_id)
        .join(models.ClassRoom, models.ClassRoom.id == models.Test.class_id)
        .filter(models.ClassRoom.teacher_id == current_user.id)
    )
    if class_id:
        query = query.filter(models.Test.class_id == class_id)
    if test_id:
        query = query.filter(models.Test.id == test_id)

    rows = query.all()
    return [
        schemas.ProgressRow(student_email=u.email, test_title=t.title, status=a.status, score=a.score)
        for a, t, u in rows
    ]
