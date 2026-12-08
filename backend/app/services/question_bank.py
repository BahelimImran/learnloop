"""Question bank helpers (D-001, services/question_bank.py).

- McqBody: the MCQ body model, used by the seed loader and every question write
  path. The database does not enforce the shape of questions.body /
  test_questions.body (JSONB), so every write must build the body through
  McqBody (ADR-001).
- visible_questions / validate_syllabus / to_question_out: the shared read side
  (S-001), reused by generate (S-003), own questions (S-002) and test create (S-004).
"""
import secrets
import uuid
from typing import Iterable, Literal, Optional, Sequence, Union

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Query, Session, joinedload, selectinload

from .. import models, schemas
from .ownership import get_owned_class

OPTION_KEYS = ("A", "B", "C", "D")
OptionKey = Literal["A", "B", "C", "D"]

OptionText = schemas.safe_text(strip_whitespace=True, min_length=1, max_length=300)


# Use case 21/22: one MCQ option
class McqOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: OptionKey
    text: OptionText


# Use case 21/22: the JSONB body of an MCQ, in questions and test_questions:
#   {"options": [{"key": "A", "text": "..."}, ... "D"], "correct": "B"}
class McqBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    options: list[McqOption]
    correct: OptionKey

    @field_validator("options")
    @classmethod
    def four_options_a_to_d(cls, options: list[McqOption]) -> list[McqOption]:
        if len(options) != len(OPTION_KEYS):
            raise ValueError(f"exactly {len(OPTION_KEYS)} options are required, got {len(options)}")
        keys = tuple(o.key for o in options)
        if keys != OPTION_KEYS:
            raise ValueError(f"option keys must be A, B, C, D in order, got {', '.join(keys)}")
        seen = set()
        for o in options:
            norm = o.text.strip().casefold()
            if norm in seen:
                raise ValueError(f"options must be distinct (ignoring case and spaces): {o.text!r}")
            seen.add(norm)
        return options

    @model_validator(mode="after")
    def correct_is_an_option(self) -> "McqBody":
        if self.correct not in {o.key for o in self.options}:
            raise ValueError(f"correct key {self.correct!r} is not one of the options")
        return self


def build_mcq_body(option_texts: Sequence[str], correct_key: str) -> McqBody:
    """Build and validate an MCQ body from 4 option strings (A-D order) + the correct key.

    Raises ValueError on any problem (wrong count, empty or duplicate option, correct
    key not A-D). pydantic.ValidationError is a ValueError subclass.
    """
    if len(option_texts) != len(OPTION_KEYS):
        raise ValueError(
            f"exactly {len(OPTION_KEYS)} options are required, got {len(option_texts)}"
        )
    options = [{"key": key, "text": text} for key, text in zip(OPTION_KEYS, option_texts)]
    return McqBody.model_validate({"options": options, "correct": correct_key})


# Use case 15/17/21/24: the options of an MCQ body as API schemas (no answer key).
# Shared by the teacher views, the student attempt view and the result sheet.
def option_outs(body: McqBody) -> list[schemas.OptionOut]:
    return [schemas.OptionOut(key=o.key, text=o.text) for o in body.options]


def _unprocessable(message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)


def _id_list(ids: Iterable[int]) -> str:
    return ", ".join(str(i) for i in ids)


# ---------------------------------------------------------------------------
# Use case 21: Browse question bank - visibility rule (D-001)
# A teacher sees shared questions (owner_id NULL) plus their own, never another
# teacher's private ones, and never a soft-deleted question (ADR-005).
# ---------------------------------------------------------------------------
def visible_questions(db: Session, teacher_id: Union[str, uuid.UUID]) -> Query:
    return db.query(models.Question).filter(
        models.Question.deleted_at.is_(None),
        or_(models.Question.owner_id.is_(None), models.Question.owner_id == str(teacher_id)),
    )


# Use case 21: Browse question bank - syllabus tree for one grade (read-only reference data)
def load_syllabus(db: Session, grade: int) -> schemas.SyllabusOut:
    # 3 queries in total: subjects, then chapters and topics via selectinload.
    # Chapter/topic order comes from the relationship order_by (number / sort_order).
    subjects = (
        db.query(models.Subject)
        .options(selectinload(models.Subject.chapters).selectinload(models.Chapter.topics))
        .filter(models.Subject.grade == grade)
        .order_by(models.Subject.sort_order, models.Subject.id)
        .all()
    )
    return schemas.SyllabusOut(
        grade=grade,
        subjects=[schemas.SubjectOut.model_validate(s) for s in subjects],
    )


def _validate_topics(
    db: Session, chapter: models.Chapter, topic_ids: Sequence[int]
) -> list[models.Topic]:
    wanted = list(dict.fromkeys(topic_ids))  # de-duplicate, keep order
    if not wanted:
        return []
    topics = (
        db.query(models.Topic)
        .filter(models.Topic.id.in_(wanted), models.Topic.chapter_id == chapter.id)
        .order_by(models.Topic.sort_order, models.Topic.id)
        .all()
    )
    missing = [tid for tid in wanted if tid not in {t.id for t in topics}]
    if missing:
        noun = "Topic" if len(missing) == 1 else "Topics"
        verb = "isn't" if len(missing) == 1 else "aren't"
        raise _unprocessable(f"{noun} {_id_list(missing)} {verb} part of this chapter")
    return topics


# ---------------------------------------------------------------------------
# Use case 21: Browse question bank - validate a subject/chapter/topic selection.
# Also used by generate (S-003) and test create (S-004) with `grade` = class grade.
# Raises 422 with a readable message; never lets a bad ID reach a FK (500).
# ---------------------------------------------------------------------------
def validate_syllabus(
    db: Session,
    subject_id: int,
    chapter_id: int,
    topic_ids: Sequence[int] = (),
    grade: Optional[int] = None,
) -> tuple[models.Subject, models.Chapter, list[models.Topic]]:
    subject = db.get(models.Subject, subject_id)
    if subject is None:
        raise _unprocessable(f"Subject {subject_id} doesn't exist")
    if grade is not None and subject.grade != grade:
        raise _unprocessable(
            f"{subject.name} (subject {subject_id}) is for Class {subject.grade}, "
            f"not Class {grade}"
        )
    chapter = db.get(models.Chapter, chapter_id)
    if chapter is None or chapter.subject_id != subject.id:
        raise _unprocessable(f"Chapter {chapter_id} isn't part of this subject")
    topics = _validate_topics(db, chapter, topic_ids)
    return subject, chapter, topics


# Use case 22: optional filters on "My questions" (mine=true). Anything given is
# still validated; topics need a chapter to be checked against.
def _validate_optional_syllabus(
    db: Session,
    subject_id: Optional[int],
    chapter_id: Optional[int],
    topic_ids: Sequence[int],
) -> tuple[Optional[models.Subject], Optional[models.Chapter], list[models.Topic]]:
    if subject_id is not None and chapter_id is not None:
        return validate_syllabus(db, subject_id, chapter_id, topic_ids)
    if topic_ids and chapter_id is None:
        raise _unprocessable("Pick a chapter before filtering by topic")
    if chapter_id is not None:
        chapter = db.get(models.Chapter, chapter_id)
        if chapter is None:
            raise _unprocessable(f"Chapter {chapter_id} doesn't exist")
        return None, chapter, _validate_topics(db, chapter, topic_ids)
    if subject_id is not None:
        subject = db.get(models.Subject, subject_id)
        if subject is None:
            raise _unprocessable(f"Subject {subject_id} doesn't exist")
        return subject, None, []
    return None, None, []


# Use case 21/23: OR filter - tagged with any of the chosen topics. A subquery (not
# a join) so a question tagged with two chosen topics appears once. No topics = no filter.
def _tagged_with_any(query: Query, topics: Sequence[models.Topic]) -> Query:
    if not topics:
        return query
    return query.filter(
        models.Question.id.in_(
            select(models.QuestionTopic.question_id).where(
                models.QuestionTopic.topic_id.in_([t.id for t in topics])
            )
        )
    )


# Eager loads to_question_out needs (avoids N+1 queries).
_QUESTION_OUT_LOADS = (
    joinedload(models.Question.chapter).joinedload(models.Chapter.subject),
    selectinload(models.Question.topics),
)


# ---------------------------------------------------------------------------
# Use case 21/22: build the teacher-facing QuestionOut from a row + its JSONB body.
# Expects question.chapter, question.chapter.subject and question.topics to be
# eager-loaded by the caller (see browse_questions) to avoid N+1 queries.
# ---------------------------------------------------------------------------
def to_question_out(
    question: models.Question,
    teacher_id: Union[str, uuid.UUID],
    usage: Optional[schemas.UsageSummary] = None,
) -> schemas.QuestionOut:
    body = McqBody.model_validate(question.body)
    chapter = question.chapter
    is_mine = question.owner_id is not None and str(question.owner_id) == str(teacher_id)
    return schemas.QuestionOut(
        id=str(question.id),
        type=question.type,
        grade=chapter.subject.grade,
        subject_id=chapter.subject_id,
        subject_name=chapter.subject.name,
        chapter_id=chapter.id,
        chapter_name=chapter.name,
        topics=[schemas.TopicOut(id=t.id, name=t.name) for t in question.topics],
        difficulty=question.difficulty,
        text=question.text,
        options=option_outs(body),
        correct_key=body.correct,
        explanation=question.explanation,
        source="mine" if is_mine else "bank",
        usage=usage,
    )


# ---------------------------------------------------------------------------
# Use case 21: Browse question bank (GET /questions)
# Use case 22: list own questions (mine=true)
# ---------------------------------------------------------------------------
def browse_questions(
    db: Session,
    teacher: models.User,
    *,
    subject_id: Optional[int],
    chapter_id: Optional[int],
    topic_ids: Sequence[int],
    difficulty: Optional[models.Difficulty],
    mine: bool,
    class_id: Optional[uuid.UUID],
    limit: int,
    offset: int,
) -> schemas.QuestionPage:
    if mine:
        # Use case 22: subject/chapter/topics are optional, but validated when given.
        subject, chapter, topics = _validate_optional_syllabus(db, subject_id, chapter_id, topic_ids)
    else:
        if subject_id is None or chapter_id is None:
            raise _unprocessable("subject_id and chapter_id are required unless mine=true")
        subject, chapter, topics = validate_syllabus(db, subject_id, chapter_id, topic_ids)

    if class_id is not None:
        # Only feeds the "seen in this class" flag (S-010), but ownership is checked now (404).
        get_owned_class(db, class_id, teacher)

    query = visible_questions(db, teacher.id)
    if mine:
        query = query.filter(models.Question.owner_id == str(teacher.id))
    if chapter is not None:
        query = query.filter(models.Question.chapter_id == chapter.id)
    elif subject is not None:
        query = query.filter(
            models.Question.chapter_id.in_(
                select(models.Chapter.id).where(models.Chapter.subject_id == subject.id)
            )
        )
    query = _tagged_with_any(query, topics)
    if difficulty is not None:
        query = query.filter(models.Question.difficulty == difficulty)

    total = query.count()
    # Use case 22: "My questions" lists the newest first; browse keeps a stable oldest-first order.
    order = (
        (models.Question.created_at.desc(), models.Question.id)
        if mine
        else (models.Question.created_at, models.Question.id)
    )
    rows = (
        query.options(*_QUESTION_OUT_LOADS)
        .order_by(*order)
        .offset(offset)
        .limit(limit)
        .all()
    )
    # usage stays None until S-010 adds usage_summary (one grouped query per page).
    return schemas.QuestionPage(
        items=[to_question_out(q, teacher.id) for q in rows],
        total=total,
    )


# ---------------------------------------------------------------------------
# Use case 22: Write own question (POST/PUT/DELETE /questions)
# Rule 1: own questions are private (owner_id = teacher). Rule 4: edits and deletes
# touch the bank row only; tests keep their snapshot in test_questions (ADR-002).
# Delete is soft (ADR-005), so test_questions.source_question_id keeps its link.
# ---------------------------------------------------------------------------
def get_own_question(
    db: Session, question_id: Union[str, uuid.UUID], teacher: models.User
) -> models.Question:
    """The teacher's own live question, else 404 (shared, someone else's, deleted or unknown
    all look the same, so the response doesn't reveal whether the row exists)."""
    question = (
        db.query(models.Question)
        .filter(
            models.Question.id == str(question_id),
            models.Question.owner_id == str(teacher.id),
            models.Question.deleted_at.is_(None),
        )
        .first()
    )
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found")
    return question


def _apply_question_write(
    db: Session, question: models.Question, req: schemas.QuestionWrite
) -> None:
    # Rule 5: the chapter and topics must exist in the syllabus.
    chapter = db.get(models.Chapter, req.chapter_id)
    if chapter is None:
        raise _unprocessable(f"Chapter {req.chapter_id} doesn't exist")
    topics = _validate_topics(db, chapter, req.topic_ids)
    try:
        body = build_mcq_body(req.options, OPTION_KEYS[req.correct_index])
    except ValueError as exc:  # QuestionWrite already checks this; McqBody is the last guard
        raise _unprocessable(str(exc)) from exc

    question.chapter_id = chapter.id
    question.chapter = chapter
    question.difficulty = req.difficulty
    question.text = req.text
    question.body = body.model_dump()
    question.explanation = req.explanation
    question.topics = topics  # replaces the question_topics rows


def create_own_question(
    db: Session, teacher: models.User, req: schemas.QuestionWrite
) -> models.Question:
    question = models.Question(owner_id=str(teacher.id), type=models.QuestionType.mcq)
    _apply_question_write(db, question, req)
    db.add(question)
    db.flush()  # assigns the id; the caller commits together with the audit row
    return question


def update_own_question(
    db: Session, question_id: uuid.UUID, teacher: models.User, req: schemas.QuestionWrite
) -> models.Question:
    question = get_own_question(db, question_id, teacher)
    _apply_question_write(db, question, req)
    db.flush()
    return question


def delete_own_question(db: Session, question_id: uuid.UUID, teacher: models.User) -> None:
    question = get_own_question(db, question_id, teacher)
    question.deleted_at = models.utc_now()
    db.flush()


# ---------------------------------------------------------------------------
# Use case 23: Generate questions (POST /questions/generate)
# ---------------------------------------------------------------------------
_shuffler = secrets.SystemRandom()  # not a secret, but CLAUDE.md: no `random` module
_MIXED_ORDER = (models.Difficulty.easy, models.Difficulty.medium, models.Difficulty.hard)


# Use case 23: rule 3 - "Mixed" spreads the set over Easy/Medium/Hard as evenly as the
# matches allow. Round-robin over the shuffled buckets: 10 -> 4/3/3, and a bucket that
# runs out is topped up from the others.
def _pick_mixed(candidates: Sequence[tuple[str, models.Difficulty]], count: int) -> list[str]:
    buckets = {d: [] for d in _MIXED_ORDER}
    for qid, difficulty in candidates:
        buckets[difficulty].append(qid)
    for ids in buckets.values():
        _shuffler.shuffle(ids)
    picked: list[str] = []
    while len(picked) < count and any(buckets.values()):
        for d in _MIXED_ORDER:
            if buckets[d] and len(picked) < count:
                picked.append(buckets[d].pop())
    _shuffler.shuffle(picked)  # don't present them grouped by difficulty
    return picked


def _generate_message(requested: int, returned: int, replacing: bool) -> Optional[str]:
    if returned >= requested:
        return None
    if replacing and returned == 0:
        return "No more matching questions."
    if returned == 0:
        return "No questions match. Widen the filters or write your own."
    noun, verb = ("question", "matches") if returned == 1 else ("questions", "match")
    return f"Only {returned} {noun} {verb}. Widen the filters or write your own."


def generate(
    db: Session, teacher: models.User, req: schemas.GenerateRequest
) -> schemas.GenerateOut:
    # 404 before 422, so another teacher's class id reveals nothing about it.
    class_room = get_owned_class(db, req.class_id, teacher)
    # Rule 1: grade always comes from the class.
    _, chapter, topics = validate_syllabus(
        db, req.subject_id, req.chapter_id, req.topic_ids, grade=class_room.grade
    )

    query = visible_questions(db, teacher.id).filter(models.Question.chapter_id == chapter.id)
    query = _tagged_with_any(query, topics)
    if req.difficulty != "mixed":
        query = query.filter(models.Question.difficulty == models.Difficulty(req.difficulty))
    if req.exclude_ids:
        query = query.filter(models.Question.id.notin_([str(i) for i in req.exclude_ids]))

    # The bank is small, so load candidate IDs and pick in Python (D-001), not ORDER BY random().
    candidates = query.with_entities(models.Question.id, models.Question.difficulty).all()
    if req.difficulty == "mixed":
        picked = _pick_mixed(candidates, req.count)
    else:
        ids = [qid for qid, _ in candidates]
        picked = _shuffler.sample(ids, min(req.count, len(ids)))  # rule 2: no repeats

    rows = (
        db.query(models.Question)
        .options(*_QUESTION_OUT_LOADS)
        .filter(models.Question.id.in_(picked))
        .all()
        if picked
        else []
    )
    by_id = {str(q.id): q for q in rows}
    items = [to_question_out(by_id[str(qid)], teacher.id) for qid in picked]

    return schemas.GenerateOut(
        items=items,
        requested=req.count,
        returned=len(items),
        used_count=0,  # S-010 adds unused-first ordering and this count
        message=_generate_message(req.count, len(items), replacing=bool(req.exclude_ids)),
    )
