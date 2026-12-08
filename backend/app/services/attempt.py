"""Student attempt, submit and result (D-001, S-005), and the teacher's read-only view of
a submitted sheet (S-006).

- The attempt view is built field by field from the test_questions snapshot. It never
  includes the answer key or the explanation (S-005 rule 1): AttemptQuestionOut has no
  such field, and the snapshot body is never dumped.
- Submit scores on the server only (services/scoring.py), under a row lock on the
  assignment, and writes one assignment_answers row per question (ADR-003).
- The routers commit through deps.log_action, so the changes here are only flushed and
  are saved together with their audit row.
"""
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, schemas
from .ownership import get_own_assignment, get_teacher_assignment
from .question_bank import McqBody, option_outs
from .scoring import score_submission

TA = models.TestAssignment
TQ = models.TestQuestion
Status = models.SubmissionStatus


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def _test_and_subject(db: Session, test_id: str) -> tuple[models.Test, str]:
    return (
        db.query(models.Test, models.Subject.name)
        .join(models.Subject, models.Subject.id == models.Test.subject_id)
        .filter(models.Test.id == test_id)
        .one()
    )


def _snapshot_questions(db: Session, test_id: str) -> list[models.TestQuestion]:
    return db.query(TQ).filter(TQ.test_id == test_id).order_by(TQ.position).all()


def percent(score: int, total: int) -> int:
    """100 * score / total rounded half up, in integer arithmetic (1/8 -> 13, 7/10 -> 70)."""
    if total <= 0:
        return 0
    return (200 * score + total) // (2 * total)


# ---------------------------------------------------------------------------
# Use case 17: ATTEMPT TEST / Use case 24: VIEW MY RESULT - GET /test/student/tests
# Newest assigned first. 2 queries whatever the count (question counts are grouped).
# ---------------------------------------------------------------------------
def list_student_tests(db: Session, student: models.User) -> list[schemas.StudentTestOut]:
    rows = (
        db.query(TA, models.Test.title, models.Subject.name)
        .join(models.Test, models.Test.id == TA.test_id)
        .join(models.Subject, models.Subject.id == models.Test.subject_id)
        .filter(TA.student_id == student.id)
        .order_by(TA.assigned_at.desc().nulls_last(), TA.id)
        .all()
    )
    test_ids = list({str(a.test_id) for a, _, _ in rows})
    counts: dict[str, int] = {}
    if test_ids:
        counts = {
            str(test_id): n
            for test_id, n in db.query(TQ.test_id, func.count(TQ.id))
            .filter(TQ.test_id.in_(test_ids))
            .group_by(TQ.test_id)
            .all()
        }
    return [
        schemas.StudentTestOut(
            assignment_id=str(a.id),
            test_id=str(a.test_id),
            title=title,
            subject_name=subject_name,
            question_count=counts.get(str(a.test_id), 0),
            status=a.status,
            score=a.score,
            total=a.total,
            assigned_at=a.assigned_at,
            submitted_at=a.submitted_at,
        )
        for a, title, subject_name in rows
    ]


# ---------------------------------------------------------------------------
# Use case 17: ATTEMPT TEST - GET /test/student/tests/{assignment_id}
# Own assignment (404) -> assigned moves to in_progress -> completed is 409.
# Returns (attempt view, started) where started = this call moved it to in_progress;
# the caller audits and commits in that case.
# ---------------------------------------------------------------------------
def open_attempt(
    db: Session, student: models.User, assignment_id: uuid.UUID
) -> tuple[schemas.AttemptOut, bool]:
    assignment = get_own_assignment(db, assignment_id, student)
    # Conditional UPDATE instead of read-then-write, so a submit committed in between is
    # never overwritten back to in_progress. It waits on a submit's row lock, then
    # re-checks the status.
    started = (
        db.query(TA)
        .filter(TA.id == assignment.id, TA.status == Status.assigned)
        .update({TA.status: Status.in_progress}, synchronize_session=False)
    ) == 1
    db.refresh(assignment)
    if assignment.status == Status.completed:
        raise _conflict("Already submitted")

    test, subject_name = _test_and_subject(db, assignment.test_id)
    questions = _snapshot_questions(db, test.id)
    out = schemas.AttemptOut(
        assignment_id=str(assignment.id),
        test_id=str(test.id),
        title=test.title,
        subject_name=subject_name,
        chapters=list(dict.fromkeys(tq.chapter_name for tq in questions)),
        question_count=len(questions),
        status=assignment.status,
        questions=[
            schemas.AttemptQuestionOut(
                id=str(tq.id),
                position=tq.position,
                text=tq.text,
                options=option_outs(McqBody.model_validate(tq.body)),
            )
            for tq in questions
        ],
    )
    return out, started


# Use case 18/24: the result sheet from the snapshot + the stored answer rows.
def _result_out(
    assignment: models.TestAssignment,
    test: models.Test,
    subject_name: str,
    questions: list[models.TestQuestion],
    answers: dict[str, tuple],
) -> schemas.ResultOut:
    """answers: test_question_id -> (chosen_key, is_correct). A missing row = blank."""
    items = []
    for tq in questions:
        body = McqBody.model_validate(tq.body)
        chosen, is_correct = answers.get(str(tq.id), (None, False))
        items.append(schemas.ResultQuestionOut(
            id=str(tq.id),
            position=tq.position,
            text=tq.text,
            options=option_outs(body),
            chosen_key=chosen,
            correct_key=body.correct,
            is_correct=is_correct,
            explanation=tq.explanation,
        ))
    score, total = assignment.score or 0, assignment.total or 0
    return schemas.ResultOut(
        assignment_id=str(assignment.id),
        test_id=str(test.id),
        title=test.title,
        subject_name=subject_name,
        score=score,
        total=total,
        percent=percent(score, total),
        submitted_at=assignment.submitted_at,
        questions=items,
    )


# ---------------------------------------------------------------------------
# Use case 18: SUBMIT TEST - POST /test/submit/{assignment_id}
# Own assignment, row locked (404) -> completed is 409 -> every key a question of this
# test (422, nothing saved) -> score -> one answer row per question. The caller commits
# (with the audit row). Allowed from assigned or in_progress.
# ---------------------------------------------------------------------------
def submit(
    db: Session, student: models.User, assignment_id: uuid.UUID, req: schemas.SubmitTestRequest
) -> schemas.ResultOut:
    # Lock first, then check the status, so a double submit waits here and then sees
    # completed (409) instead of writing a second set of answer rows.
    assignment = get_own_assignment(db, assignment_id, student, for_update=True)
    if assignment.status == Status.completed:
        raise _conflict("Already submitted")

    test, subject_name = _test_and_subject(db, assignment.test_id)
    questions = _snapshot_questions(db, test.id)
    question_ids = {str(tq.id) for tq in questions}
    answers = {str(qid): key for qid, key in req.answers.items()}
    unknown = [qid for qid in answers if qid not in question_ids]
    if unknown:
        raise _unprocessable(f"These questions aren't in this test: {', '.join(unknown)}")

    rows, score, total = score_submission(questions, answers)
    db.add_all(
        models.AssignmentAnswer(
            assignment_id=assignment.id,
            test_question_id=row.test_question_id,
            chosen_key=row.chosen_key,
            is_correct=row.is_correct,
        )
        for row in rows
    )
    assignment.score = score
    assignment.total = total
    assignment.status = Status.completed
    # submitted_at is a naive DateTime column (KNOWN_ISSUES #12): stored as naive UTC,
    # the same way assigned_at (datetime.utcnow) is written.
    assignment.submitted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.flush()
    by_question = {row.test_question_id: (row.chosen_key, row.is_correct) for row in rows}
    # Built before the commit, which would expire the rows and reload them.
    return _result_out(assignment, test, subject_name, questions, by_question)


# ---------------------------------------------------------------------------
# Use case 24: VIEW MY RESULT - GET /test/student/results/{assignment_id}
# Own assignment (404) -> not completed is 409 -> score, choices, keys, explanations.
# ---------------------------------------------------------------------------
def get_result(db: Session, student: models.User, assignment_id: uuid.UUID) -> schemas.ResultOut:
    assignment = get_own_assignment(db, assignment_id, student)
    return load_result(db, assignment)


# Use case 19/24: the stored result sheet of an assignment whose ownership the caller has
# already checked. Not completed -> 409. Shared by the student result and the teacher sheet.
def load_result(db: Session, assignment: models.TestAssignment) -> schemas.ResultOut:
    if assignment.status != Status.completed:
        raise _conflict("Not submitted yet")
    test, subject_name = _test_and_subject(db, assignment.test_id)
    questions = _snapshot_questions(db, test.id)
    answers = {
        str(qid): (chosen, is_correct)
        for qid, chosen, is_correct in db.query(
            models.AssignmentAnswer.test_question_id,
            models.AssignmentAnswer.chosen_key,
            models.AssignmentAnswer.is_correct,
        ).filter(models.AssignmentAnswer.assignment_id == assignment.id)
    }
    return _result_out(assignment, test, subject_name, questions, answers)


# ---------------------------------------------------------------------------
# Use case 19: TRACK PROGRESS - GET /test/assignments/{assignment_id}/sheet
# Teacher owns the assignment's class (404 first) -> not completed is 409 -> the same
# sheet the student sees, plus the student's email.
# ---------------------------------------------------------------------------
def get_teacher_sheet(
    db: Session, teacher: models.User, assignment_id: uuid.UUID
) -> schemas.TeacherSheetOut:
    assignment = get_teacher_assignment(db, assignment_id, teacher)
    result = load_result(db, assignment)
    student_email = (
        db.query(models.User.email).filter(models.User.id == assignment.student_id).scalar()
    )
    return schemas.TeacherSheetOut(**result.model_dump(), student_email=student_email)
