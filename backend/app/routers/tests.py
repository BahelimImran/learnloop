import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import require_roles, log_action
from ..models import RoleEnum
from ..services import test_builder

router = APIRouter(prefix="/test", tags=["tests"])

# D-001 slice 0: the question-bank data model removed test_assignments.answers.
# Attempt / submit are rebuilt in S-005; until then they answer 503 instead of
# touching removed columns.
UPGRADING_DETAIL = "Test creation/attempts are being upgraded"

# Static paths (/create, /class/..., /assign, /student/..., /results) are declared
# before /{test_id} at the end of this file, so they aren't swallowed by it.


# ---------------------------------------------------------------------------
# Use case 15: CREATE TEST (Teacher) - snapshot the selected questions (D-001, ADR-002)
# ---------------------------------------------------------------------------
@router.post("/create", response_model=schemas.TestDetailOut, status_code=status.HTTP_201_CREATED)
def create_test(
    payload: schemas.TestCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    test = test_builder.create_test(db, current_user, payload)
    count = len(payload.question_ids)
    # log_action commits, so the test, its snapshot and the audit row are saved together.
    log_action(db, request, "TEST_CREATED", current_user.email, f"test={test.id} questions={count}")
    return test_builder.build_test_detail(db, test)


# Use case 15: CREATE TEST - list a class's tests with summary counts
# (owner only, fixes KNOWN_ISSUES #1). Also feeds Use case 19: TRACK PROGRESS.
@router.get("/class/{class_id}", response_model=list[schemas.TestSummaryOut])
def list_class_tests(
    class_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return test_builder.list_class_tests(db, class_id, current_user)


# ---------------------------------------------------------------------------
# Use case 16: ASSIGN TEST (CORE USE CASE) - targeted assignment, not whole class.
# All or nothing (fixes KNOWN_ISSUES #2); not the owner -> 404 (D-001; was 403).
# ---------------------------------------------------------------------------
@router.post("/assign", response_model=schemas.AssignResultOut)
def assign_test(
    payload: schemas.AssignTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    test, created, already = test_builder.assign_test(db, current_user, payload)
    # Built before the commit, which would expire the new rows and reload each one.
    out = schemas.AssignResultOut(
        created=[schemas.AssignmentOut.model_validate(a) for a in created],
        already_assigned=already,
    )
    # log_action commits: assignments, locked_at and the audit row are saved together.
    log_action(
        db, request, "TEST_ASSIGNED", current_user.email,
        f"test={test.id} created={len(created)} already={len(already)}",
    )
    return out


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


# Use case 17: ATTEMPT TEST (Student) - open one assignment
@router.get("/student/tests/{assignment_id}")
def get_test_for_attempt(
    assignment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    # TODO S-005: AttemptOut from the test_questions snapshot (no answer keys), 409 when
    # completed, assigned -> in_progress. Use services.ownership.get_own_assignment.
    raise HTTPException(status_code=503, detail=UPGRADING_DETAIL)


# ---------------------------------------------------------------------------
# Use case 18: SUBMIT TEST (Student)
# ---------------------------------------------------------------------------
@router.post("/submit/{assignment_id}", response_model=schemas.AssignmentOut)
def submit_test(
    assignment_id: uuid.UUID,
    payload: schemas.SubmitTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    # TODO S-005: score on the server, one assignment_answers row per question, row lock,
    # 409 when already submitted. Use services.ownership.get_own_assignment.
    raise HTTPException(status_code=503, detail=UPGRADING_DETAIL)


# ---------------------------------------------------------------------------
# Use case 19: TRACK PROGRESS (Teacher)
# ---------------------------------------------------------------------------
@router.get("/results", response_model=list[schemas.ProgressRow])
def track_progress(
    class_id: Optional[uuid.UUID] = None,
    test_id: Optional[uuid.UUID] = None,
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
        query = query.filter(models.Test.class_id == str(class_id))
    if test_id:
        query = query.filter(models.Test.id == str(test_id))

    rows = query.all()
    return [
        schemas.ProgressRow(
            student_email=u.email, test_title=t.title, status=a.status,
            score=a.score, total=a.total,
        )
        for a, t, u in rows
    ]


# ---------------------------------------------------------------------------
# Use case 15: CREATE TEST - open one test with its snapshot questions (answers included).
# Also feeds Use case 19: TRACK PROGRESS. Declared after every static path.
# ---------------------------------------------------------------------------
@router.get("/{test_id}", response_model=schemas.TestDetailOut)
def get_test(
    test_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    return test_builder.get_test_detail(db, test_id, current_user)


# Use case 15: CREATE TEST - delete an unassigned test (assigned -> 409, business rule 4)
@router.delete("/{test_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_test(
    test_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.teacher)),
):
    deleted_id = test_builder.delete_test(db, test_id, current_user)
    log_action(db, request, "TEST_DELETED", current_user.email, f"test={deleted_id}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
