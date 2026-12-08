"""Test builder (D-001, S-004): create a test from selected questions, list/open/delete
tests, and assign them to chosen students.

- A test keeps its own snapshot of every question in test_questions (ADR-002), so later
  bank edits never change it.
- A test is locked (no delete) from its first assignment.
- Summaries for every test in a class are built with a fixed number of queries (no N+1).

The routers commit through deps.log_action, so the row changes here are only flushed and
are saved together with their audit row.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional, Sequence

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import models, schemas
from .ownership import get_owned_class, get_owned_test
from .question_bank import McqBody, option_outs, visible_questions


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def _conflict(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


# ---------------------------------------------------------------------------
# Use case 15/19: summary counts for a set of tests (3 queries whatever the count)
# ---------------------------------------------------------------------------
def _snapshot_meta(db: Session, test_ids: Sequence[str]) -> dict[str, dict]:
    """question_count + distinct chapter/topic names (first appearance by position)."""
    meta = {tid: {"count": 0, "chapters": [], "topics": []} for tid in test_ids}
    if not test_ids:
        return meta
    rows = (
        db.query(
            models.TestQuestion.test_id,
            models.TestQuestion.chapter_name,
            models.TestQuestion.topics,
        )
        .filter(models.TestQuestion.test_id.in_(test_ids))
        .order_by(models.TestQuestion.test_id, models.TestQuestion.position)
        .all()
    )
    for test_id, chapter_name, topics in rows:
        entry = meta[str(test_id)]
        entry["count"] += 1
        if chapter_name not in entry["chapters"]:
            entry["chapters"].append(chapter_name)
        for topic in topics or []:
            name = topic.get("name")
            if name and name not in entry["topics"]:
                entry["topics"].append(name)
    return meta


def _assignment_stats(db: Session, test_ids: Sequence[str]) -> dict[str, tuple]:
    """(assigned, in_progress, completed, average score of scored completed attempts)."""
    if not test_ids:
        return {}
    TA = models.TestAssignment
    completed = TA.status == models.SubmissionStatus.completed
    rows = (
        db.query(
            TA.test_id,
            func.count(TA.id),
            func.count(TA.id).filter(TA.status == models.SubmissionStatus.in_progress),
            func.count(TA.id).filter(completed),
            func.avg(TA.score).filter(completed, TA.score.isnot(None)),
        )
        .filter(TA.test_id.in_(test_ids))
        .group_by(TA.test_id)
        .all()
    )
    return {
        str(test_id): (assigned, in_progress, done, avg)
        for test_id, assigned, in_progress, done, avg in rows
    }


def _summary_fields(test: models.Test, subject_name: str, meta: dict, stats: Optional[tuple]) -> dict:
    assigned, in_progress, done, avg = stats or (0, 0, 0, None)
    return dict(
        id=str(test.id),
        title=test.title,
        subject_name=subject_name,
        chapters=meta["chapters"],
        topics=meta["topics"],
        created_at=test.created_at,
        question_count=meta["count"],
        locked=test.locked_at is not None,
        assigned_count=assigned,
        in_progress_count=in_progress,
        attempted_count=done,
        average_score=round(float(avg), 1) if avg is not None else None,
        total=meta["count"],
    )


# Use case 15/19: GET /test/class/{class_id} - newest first
def list_class_tests(
    db: Session, class_id: uuid.UUID, teacher: models.User
) -> list[schemas.TestSummaryOut]:
    class_room = get_owned_class(db, class_id, teacher)
    rows = (
        db.query(models.Test, models.Subject.name)
        .join(models.Subject, models.Subject.id == models.Test.subject_id)
        .filter(models.Test.class_id == class_room.id)
        .order_by(models.Test.created_at.desc(), models.Test.id)
        .all()
    )
    test_ids = [str(t.id) for t, _ in rows]
    meta = _snapshot_meta(db, test_ids)
    stats = _assignment_stats(db, test_ids)
    return [
        schemas.TestSummaryOut(**_summary_fields(t, name, meta[str(t.id)], stats.get(str(t.id))))
        for t, name in rows
    ]


def _question_out(tq: models.TestQuestion) -> schemas.TestQuestionOut:
    body = McqBody.model_validate(tq.body)
    return schemas.TestQuestionOut(
        id=str(tq.id),
        position=tq.position,
        text=tq.text,
        options=option_outs(body),
        correct_key=body.correct,
        explanation=tq.explanation,
        difficulty=tq.difficulty,
        chapter_name=tq.chapter_name,
        topics=[schemas.TopicOut(id=t["id"], name=t["name"]) for t in (tq.topics or [])],
        source_question_id=str(tq.source_question_id) if tq.source_question_id else None,
    )


def _one_summary_fields(db: Session, test: models.Test) -> dict:
    """Summary fields of one test: the same numbers the class Tests list shows."""
    test_id = str(test.id)
    subject = db.get(models.Subject, test.subject_id)
    meta = _snapshot_meta(db, [test_id])[test_id]
    stats = _assignment_stats(db, [test_id]).get(test_id)
    return _summary_fields(test, subject.name, meta, stats)


def build_test_detail(db: Session, test: models.Test) -> schemas.TestDetailOut:
    questions = (
        db.query(models.TestQuestion)
        .filter(models.TestQuestion.test_id == str(test.id))
        .order_by(models.TestQuestion.position)
        .all()
    )
    return schemas.TestDetailOut(
        **_one_summary_fields(db, test),
        class_id=str(test.class_id),
        questions=[_question_out(tq) for tq in questions],
    )


# Use case 15/19: GET /test/{test_id}
def get_test_detail(db: Session, test_id: uuid.UUID, teacher: models.User) -> schemas.TestDetailOut:
    return build_test_detail(db, get_owned_test(db, test_id, teacher))


# ---------------------------------------------------------------------------
# Use case 19: TRACK PROGRESS - GET /test/{test_id}/results
# Test ownership (404) -> the test summary + every assignment (any status), by email.
# ---------------------------------------------------------------------------
def get_test_results(db: Session, test_id: uuid.UUID, teacher: models.User) -> schemas.TestResultsOut:
    test = get_owned_test(db, test_id, teacher)
    TA = models.TestAssignment
    rows = (
        db.query(TA, models.User.email)
        .join(models.User, models.User.id == TA.student_id)
        .filter(TA.test_id == test.id)
        .order_by(models.User.email, TA.id)
        .all()
    )
    return schemas.TestResultsOut(
        test=schemas.TestSummaryOut(**_one_summary_fields(db, test)),
        students=[
            schemas.StudentResultRow(
                assignment_id=str(a.id),
                student_id=str(a.student_id),
                student_email=email,
                status=a.status,
                score=a.score,
                total=a.total,
                submitted_at=a.submitted_at,
            )
            for a, email in rows
        ],
    )


# ---------------------------------------------------------------------------
# Use case 15: CREATE TEST - POST /test/create
# Checks: class ownership (404) -> subject for the class grade (422) -> every question
# usable (422) -> snapshot. The caller commits (with the audit row).
# ---------------------------------------------------------------------------
def _snapshot_topics(question: models.Question) -> list[dict]:
    topics = sorted(question.topics, key=lambda t: (t.sort_order, t.name))
    return [{"id": t.id, "name": t.name} for t in topics]


def create_test(db: Session, teacher: models.User, req: schemas.TestCreate) -> models.Test:
    class_room = get_owned_class(db, req.class_id, teacher)

    subject = db.get(models.Subject, req.subject_id)
    if subject is None:
        raise _unprocessable(f"Subject {req.subject_id} doesn't exist")
    if subject.grade != class_room.grade:
        raise _unprocessable(f"This subject isn't for Class {class_room.grade}")

    wanted = [str(qid) for qid in req.question_ids]
    rows = (
        visible_questions(db, teacher.id)
        .options(joinedload(models.Question.chapter), selectinload(models.Question.topics))
        .filter(models.Question.id.in_(wanted))
        .all()
    )
    usable: dict[str, tuple[models.Question, McqBody]] = {}
    for q in rows:
        if q.chapter.subject_id != subject.id:
            continue
        try:
            body = McqBody.model_validate(q.body)  # ADR-001: every write goes through McqBody
        except ValidationError:
            continue
        usable[str(q.id)] = (q, body)
    # Unknown, deleted, another teacher's private question and wrong subject all get the
    # same message, so the response never reveals that a private question exists.
    unusable = [qid for qid in wanted if qid not in usable]
    if unusable:
        raise _unprocessable(f"These questions can't be used: {', '.join(unusable)}")

    test = models.Test(title=req.title, class_id=class_room.id, subject_id=subject.id)
    db.add(test)
    db.flush()
    for position, qid in enumerate(wanted, start=1):
        q, body = usable[qid]
        db.add(models.TestQuestion(
            test_id=test.id,
            position=position,
            source_question_id=q.id,
            type=q.type,
            chapter_id=q.chapter_id,
            chapter_name=q.chapter.name,
            topics=_snapshot_topics(q),
            difficulty=q.difficulty,
            text=q.text,
            body=body.model_dump(),
            explanation=q.explanation,
        ))
    db.flush()
    return test


# ---------------------------------------------------------------------------
# Use case 15: DELETE /test/{test_id} - only while unassigned (business rule 4)
# The tests row is locked so an assign can't slip in between the check and the delete.
# ---------------------------------------------------------------------------
def delete_test(db: Session, test_id: uuid.UUID, teacher: models.User) -> str:
    test = get_owned_test(db, test_id, teacher, for_update=True)
    has_assignments = (
        db.query(models.TestAssignment.id)
        .filter(models.TestAssignment.test_id == test.id)
        .first()
        is not None
    )
    if test.locked_at is not None or has_assignments:
        raise _conflict("Assigned tests can't be deleted")
    deleted_id = str(test.id)
    db.delete(test)  # test_questions go with it (ON DELETE CASCADE)
    db.flush()
    return deleted_id


# ---------------------------------------------------------------------------
# Use case 16: ASSIGN TEST - POST /test/assign
# Checks: test ownership (404, row locked) -> has questions (409) -> every id is a
# student member of the class (422, nothing created) -> create the missing rows.
# The caller commits (with the audit row).
# ---------------------------------------------------------------------------
def assign_test(
    db: Session, teacher: models.User, req: schemas.AssignTestRequest
) -> tuple[models.Test, list[models.TestAssignment], list[str]]:
    # The lock makes concurrent assigns/deletes of this test wait for each other, so two
    # assigns can't both insert the same student (uq_test_student would be a 500).
    test = get_owned_test(db, req.test_id, teacher, for_update=True)

    question_count = (
        db.query(func.count(models.TestQuestion.id))
        .filter(models.TestQuestion.test_id == test.id)
        .scalar()
    )
    if not question_count:
        raise _conflict("This test has no questions")

    wanted = [str(sid) for sid in req.student_ids]
    members = {
        str(sid)
        for (sid,) in db.query(models.User.id)
        .join(models.ClassMembership, models.ClassMembership.student_id == models.User.id)
        .filter(
            models.ClassMembership.class_id == test.class_id,
            models.User.role == models.RoleEnum.student,
            models.User.id.in_(wanted),
        )
        .all()
    }
    # Unknown ids, non-students and non-members are treated the same (all or nothing, #2).
    rejected = [sid for sid in wanted if sid not in members]
    if rejected:
        raise _unprocessable(f"These aren't students in this class: {', '.join(rejected)}")

    existing = {
        str(sid)
        for (sid,) in db.query(models.TestAssignment.student_id)
        .filter(
            models.TestAssignment.test_id == test.id,
            models.TestAssignment.student_id.in_(wanted),
        )
        .all()
    }
    already = [sid for sid in wanted if sid in existing]
    created = [
        models.TestAssignment(test_id=test.id, student_id=sid)
        for sid in wanted
        if sid not in existing
    ]
    db.add_all(created)
    # Business rule 2: locked from the first assignment.
    if created and test.locked_at is None:
        test.locked_at = datetime.now(timezone.utc)
    db.flush()
    return test, created, already
