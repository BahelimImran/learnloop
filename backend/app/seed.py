"""Seed loader for the syllabus and the shared question bank (D-001, ADR-004).

Run from backend/ after `alembic upgrade head`:

    python -m app.seed                      # every backend/seed/*.json
    python -m app.seed seed/class06_maths.json   # only the given files

File format (one subject of one grade per file):

    {"grade": 6,
     "subject": {"slug": "maths", "name": "Mathematics", "sort_order": 1},
     "source": "NCERT ...", "note": "optional",
     "chapters": [{"number": 1, "name": "...", "topics": ["..."],
                   "questions": [{"difficulty": "easy", "topics": ["..."], "text": "...",
                                  "options": ["...", "...", "...", "..."],
                                  "correct": "B", "explanation": "..."}]}]}

`topics` and `questions` may be missing or empty.

Behaviour:
- Every file is validated first. If any file is invalid, nothing is written and the
  command exits 1, naming the file, chapter and question index.
- Then each file is written in its own transaction (a file is never half-written).
- Idempotent upserts by natural key: subject (grade, slug), chapter (subject, number),
  topic (chapter, name; sort_order = list index). A shared question (owner_id NULL)
  is inserted only if no shared question with the same (chapter, text) exists,
  including soft-deleted (retired) ones.
"""
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal
from .services.question_bank import build_mcq_body

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SeedError(Exception):
    """A seed file is invalid. The message names the file, chapter and question."""


# ---------------------------------------------------------------------------
# Use case 21: seed file schema
# ---------------------------------------------------------------------------
class SeedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    difficulty: models.Difficulty
    topics: list[NonEmpty] = Field(default_factory=list)
    text: NonEmpty
    options: list[str]
    correct: Literal["A", "B", "C", "D"]
    explanation: NonEmpty

    @field_validator("topics", mode="before")
    @classmethod
    def null_is_empty(cls, value):
        return [] if value is None else value


class SeedChapter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: int = Field(ge=1, le=32767)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    topics: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    ] = Field(default_factory=list)
    # Raw dicts: each question is validated on its own so errors name its index.
    questions: list[dict] = Field(default_factory=list)

    @field_validator("topics", "questions", mode="before")
    @classmethod
    def null_is_empty(cls, value):
        return [] if value is None else value


class SeedSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    sort_order: int = Field(default=0, ge=0, le=32767)


class SeedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grade: int = Field(ge=1, le=12)
    subject: SeedSubject
    source: NonEmpty
    note: Optional[str] = None
    chapters: list[SeedChapter]


@dataclass
class ParsedChapter:
    meta: SeedChapter
    questions: list[tuple[SeedQuestion, dict]]  # (question, validated MCQ body as dict)


@dataclass
class ParsedFile:
    path: Path
    data: SeedFile
    chapters: list[ParsedChapter]


@dataclass
class Summary:
    counts: dict = field(default_factory=lambda: {
        k: {"inserted": 0, "updated": 0, "unchanged": 0}
        for k in ("subjects", "chapters", "topics")
    } | {"questions": {"inserted": 0, "skipped": 0}})

    def add(self, kind: str, outcome: str) -> None:
        self.counts[kind][outcome] += 1

    def line(self) -> str:
        return "; ".join(
            f"{kind} " + ", ".join(f"{k}={v}" for k, v in c.items())
            for kind, c in self.counts.items()
        )


def _format_errors(err: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in err.errors()
    )


# ---------------------------------------------------------------------------
# Use case 21: validation (no DB access)
# ---------------------------------------------------------------------------
def parse_file(path: Path) -> ParsedFile:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SeedError(f"{path.name}: cannot read JSON: {exc}") from exc

    # Validate the file shape (questions stay raw dicts for now).
    try:
        data = SeedFile.model_validate(raw)
    except ValidationError as exc:
        raise SeedError(f"{path.name}: {_format_errors(exc)}") from exc

    numbers = [c.number for c in data.chapters]
    dupes = sorted({n for n in numbers if numbers.count(n) > 1})
    if dupes:
        raise SeedError(f"{path.name}: duplicate chapter numbers {dupes}")

    chapters = []
    for ch in data.chapters:
        where = f"{path.name}: chapter {ch.number} ({ch.name})"
        topic_names = ch.topics
        dup_topics = sorted({t for t in topic_names if topic_names.count(t) > 1})
        if dup_topics:
            raise SeedError(f"{where}: duplicate topics {dup_topics}")
        known_topics = set(topic_names)

        texts_seen = set()
        questions = []
        for index, raw_q in enumerate(ch.questions):
            qwhere = f"{where}, question index {index}"
            try:
                q = SeedQuestion.model_validate(raw_q)
            except ValidationError as exc:
                raise SeedError(f"{qwhere}: {_format_errors(exc)}") from exc
            try:
                body = build_mcq_body(q.options, q.correct)
            except ValidationError as exc:
                raise SeedError(f"{qwhere}: {_format_errors(exc)}") from exc
            except ValueError as exc:
                raise SeedError(f"{qwhere}: {exc}") from exc
            unknown = [t for t in q.topics if t not in known_topics]
            if unknown:
                raise SeedError(f"{qwhere}: topics not listed in this chapter: {unknown}")
            if q.text in texts_seen:
                raise SeedError(f"{qwhere}: same question text appears twice in this chapter")
            texts_seen.add(q.text)
            questions.append((q, body.model_dump()))
        chapters.append(ParsedChapter(meta=ch, questions=questions))

    return ParsedFile(path=path, data=data, chapters=chapters)


# ---------------------------------------------------------------------------
# Use case 21: idempotent upserts (one transaction per file, committed by caller)
# ---------------------------------------------------------------------------
def _upsert_subject(db: Session, grade: int, s: SeedSubject, summary: Summary) -> models.Subject:
    row = (
        db.query(models.Subject)
        .filter(models.Subject.grade == grade, models.Subject.slug == s.slug)
        .first()
    )
    if row is None:
        row = models.Subject(grade=grade, slug=s.slug, name=s.name, sort_order=s.sort_order)
        db.add(row)
        db.flush()
        summary.add("subjects", "inserted")
    elif (row.name, row.sort_order) != (s.name, s.sort_order):
        row.name, row.sort_order = s.name, s.sort_order
        summary.add("subjects", "updated")
    else:
        summary.add("subjects", "unchanged")
    return row


def _upsert_chapter(db: Session, subject_id: int, c: SeedChapter, summary: Summary) -> models.Chapter:
    row = (
        db.query(models.Chapter)
        .filter(models.Chapter.subject_id == subject_id, models.Chapter.number == c.number)
        .first()
    )
    if row is None:
        row = models.Chapter(subject_id=subject_id, number=c.number, name=c.name)
        db.add(row)
        db.flush()
        summary.add("chapters", "inserted")
    elif row.name != c.name:
        row.name = c.name
        summary.add("chapters", "updated")
    else:
        summary.add("chapters", "unchanged")
    return row


def _upsert_topics(
    db: Session, chapter_id: int, names: list[str], summary: Summary
) -> dict[str, int]:
    existing = {
        t.name: t
        for t in db.query(models.Topic).filter(models.Topic.chapter_id == chapter_id).all()
    }
    ids = {}
    for sort_order, name in enumerate(names):
        row = existing.get(name)
        if row is None:
            row = models.Topic(chapter_id=chapter_id, name=name, sort_order=sort_order)
            db.add(row)
            db.flush()
            summary.add("topics", "inserted")
        elif row.sort_order != sort_order:
            row.sort_order = sort_order
            summary.add("topics", "updated")
        else:
            summary.add("topics", "unchanged")
        ids[name] = row.id
    return ids


def _insert_questions(
    db: Session,
    chapter_id: int,
    topic_ids: dict[str, int],
    questions: list[tuple[SeedQuestion, dict]],
    summary: Summary,
) -> None:
    existing_texts = {
        text
        for (text,) in db.query(models.Question.text).filter(
            models.Question.owner_id.is_(None), models.Question.chapter_id == chapter_id
        )
    }
    for q, body in questions:
        if q.text in existing_texts:
            summary.add("questions", "skipped")
            continue
        row = models.Question(
            owner_id=None,
            type=models.QuestionType.mcq,
            chapter_id=chapter_id,
            difficulty=q.difficulty,
            text=q.text,
            body=body,
            explanation=q.explanation,
        )
        db.add(row)
        db.flush()
        for name in q.topics:
            db.add(models.QuestionTopic(question_id=row.id, topic_id=topic_ids[name]))
        existing_texts.add(q.text)
        summary.add("questions", "inserted")


def load_file(db: Session, parsed: ParsedFile) -> Summary:
    summary = Summary()
    subject = _upsert_subject(db, parsed.data.grade, parsed.data.subject, summary)
    for ch in parsed.chapters:
        chapter = _upsert_chapter(db, subject.id, ch.meta, summary)
        topic_ids = _upsert_topics(db, chapter.id, ch.meta.topics, summary)
        _insert_questions(db, chapter.id, topic_ids, ch.questions, summary)
    return summary


# Use case 21: entry point
def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")

    paths = [Path(a) for a in argv] if argv else sorted(SEED_DIR.glob("*.json"))
    if not paths:
        print(f"No seed files found in {SEED_DIR}", file=sys.stderr)
        return 1

    # 1. Validate everything before writing anything.
    parsed, errors = [], []
    for path in paths:
        try:
            parsed.append(parse_file(path))
        except SeedError as exc:
            errors.append(str(exc))
    if errors:
        print("Seed aborted, nothing written. Invalid files:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    # Two files must not claim the same (grade, subject slug).
    keys = [(p.data.grade, p.data.subject.slug) for p in parsed]
    clashes = sorted({k for k in keys if keys.count(k) > 1})
    if clashes:
        print(f"Seed aborted, nothing written. Same grade+subject in several files: {clashes}",
              file=sys.stderr)
        return 1

    # 2. One transaction per file.
    db = SessionLocal()
    try:
        for p in parsed:
            try:
                summary = load_file(db, p)
                db.commit()
            except Exception as exc:
                db.rollback()
                print(f"{p.path.name}: FAILED, rolled back: {exc}", file=sys.stderr)
                return 1
            print(f"{p.path.name} (grade {p.data.grade}, {p.data.subject.slug}): {summary.line()}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
