import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..deps import require_roles, log_action
from ..models import RoleEnum
from ..services import attempt, test_builder

router = APIRouter(prefix="/test", tags=["tests"])

# Static paths (/create, /class/..., /assign, /student/..., /submit/..., /results) are declared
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
# Use case 17: ATTEMPT TEST (Student) - list own assigned tests, newest first.
# Use case 24: VIEW MY RESULT - the dashboard shows score/total for completed ones.
# ---------------------------------------------------------------------------
@router.get("/student/tests", response_model=list[schemas.StudentTestOut])
def list_student_tests(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    return attempt.list_student_tests(db, current_user)


# Use case 17: ATTEMPT TEST (Student) - open one own assignment, without answer keys or
# explanations (S-005 rule 1). assigned -> in_progress; completed -> 409.
@router.get("/student/tests/{assignment_id}", response_model=schemas.AttemptOut)
def get_test_for_attempt(
    assignment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    out, started = attempt.open_attempt(db, current_user, assignment_id)
    if started:
        # log_action commits the assigned -> in_progress change with its audit row.
        log_action(db, request, "TEST_STARTED", current_user.email, f"assignment={out.assignment_id}")
    return out


# ---------------------------------------------------------------------------
# Use case 18: SUBMIT TEST (Student) - scored on the server, one answer row per question,
# row lock against double submits; already submitted -> 409. Returns the result sheet.
# ---------------------------------------------------------------------------
@router.post("/submit/{assignment_id}", response_model=schemas.ResultOut)
def submit_test(
    assignment_id: uuid.UUID,
    payload: schemas.SubmitTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    out = attempt.submit(db, current_user, assignment_id, payload)
    # log_action commits: answer rows, score, status and the audit row are saved together.
    log_action(
        db, request, "TEST_SUBMITTED", current_user.email,
        f"assignment={out.assignment_id} score={out.score}/{out.total}",
    )
    return out


# ---------------------------------------------------------------------------
# Use case 24: VIEW MY RESULT (Student) - own submitted assignment only; else 409.
# ---------------------------------------------------------------------------
@router.get("/student/results/{assignment_id}", response_model=schemas.ResultOut)
def get_my_result(
    assignment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles(RoleEnum.student)),
):
    return attempt.get_result(db, current_user, assignment_id)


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
