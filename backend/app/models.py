import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column, String, Boolean, DateTime, ForeignKey, Integer, SmallInteger, Text, Enum,
    UniqueConstraint, CheckConstraint, Index, PrimaryKeyConstraint,
)
from sqlalchemy import text as sql_text  # aliased: Question/TestQuestion have a `text` column
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from .database import Base


def gen_uuid():
    return str(uuid.uuid4())


def utc_now():
    """Timezone-aware 'now' for the new TIMESTAMPTZ columns (D-001)."""
    return datetime.now(timezone.utc)


class RoleEnum(str, enum.Enum):
    student = "student"
    teacher = "teacher"
    admin = "admin"


class SubmissionStatus(str, enum.Enum):
    assigned = "assigned"
    in_progress = "in_progress"
    completed = "completed"


# Use case 21/22: question type and difficulty (Postgres enums question_type, difficulty).
# S-008 adds more question types later (new enum value + body schema, no table change).
class QuestionType(str, enum.Enum):
    mcq = "mcq"


class Difficulty(str, enum.Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


# One Enum object per Postgres type, shared by every column that uses it.
question_type_enum = Enum(QuestionType, name="question_type")
difficulty_enum = Enum(Difficulty, name="difficulty")


# ---------------------------------------------------------------------------
# Use case 1/2/6/8/12: User account, role, verification, admin control
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        # Use case 1: teacher mobile is stored in one format, +91XXXXXXXXXX (D-012).
        CheckConstraint(
            r"mobile IS NULL OR mobile ~ '^\+91[6-9][0-9]{9}$'", name="ck_users_mobile_format"
        ),
    )

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(Enum(RoleEnum), nullable=False, default=RoleEnum.student)
    is_verified = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)  # admin disable (use case 12)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # Use case 1/33: teacher-only contact details (adults; never collected from students).
    # Shown only to admins and the teacher themselves. Reject deletes mobile + school.
    full_name = Column(String(100), nullable=True)
    school_name = Column(String(150), nullable=True)
    mobile = Column(String(13), nullable=True)  # not unique (D-012)
    # Use case 33: set on approve or on promotion to teacher; never cleared (ADR-006).
    approved_at = Column(DateTime(timezone=True), nullable=True)

    classes_taught = relationship("ClassRoom", back_populates="teacher")
    memberships = relationship("ClassMembership", back_populates="student")

    @property
    def pending_approval(self) -> bool:
        """Use case 6/33: a teacher the admin hasn't approved yet (ADR-006)."""
        return self.role == RoleEnum.teacher and self.approved_at is None


# ---------------------------------------------------------------------------
# Use case 9: Refresh token flow (allows invalidation on logout)
# ---------------------------------------------------------------------------
class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    user_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    revoked = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Use case 4/8: Email verification + password reset tokens
# ---------------------------------------------------------------------------
class VerificationToken(Base):
    __tablename__ = "verification_tokens"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    user_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    purpose = Column(String, nullable=False)  # "verify_email" | "reset_password"
    used = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# ---------------------------------------------------------------------------
# Use case 13: Create class (teacher)
# ---------------------------------------------------------------------------
class ClassRoom(Base):
    __tablename__ = "classes"
    __table_args__ = (CheckConstraint("grade BETWEEN 1 AND 12", name="ck_classes_grade"),)

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
    # Use case 13: grade (Class 1-12) is set at creation and never changed.
    grade = Column(SmallInteger, nullable=False)
    teacher_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    join_code = Column(String, unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    teacher = relationship("User", back_populates="classes_taught")
    members = relationship("ClassMembership", back_populates="class_room")
    tests = relationship("Test", back_populates="class_room")


# ---------------------------------------------------------------------------
# Use case 14: Join class (student)
# ---------------------------------------------------------------------------
class ClassMembership(Base):
    __tablename__ = "class_memberships"
    __table_args__ = (UniqueConstraint("student_id", "class_id", name="uq_student_class"),)

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    student_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    class_id = Column(UUID(as_uuid=False), ForeignKey("classes.id"), nullable=False)
    joined_at = Column(DateTime, default=datetime.utcnow)

    student = relationship("User", back_populates="memberships")
    class_room = relationship("ClassRoom", back_populates="members")


# ---------------------------------------------------------------------------
# Use case 21: Question bank - syllabus reference tables (seeded, read-only)
# grade -> subject -> chapter -> topic. Filled by `python -m app.seed`.
# ---------------------------------------------------------------------------
class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (
        UniqueConstraint("grade", "slug", name="uq_subjects_grade_slug"),
        CheckConstraint("grade BETWEEN 1 AND 12", name="ck_subjects_grade"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    grade = Column(SmallInteger, nullable=False)
    slug = Column(String(40), nullable=False)
    name = Column(String(80), nullable=False)
    sort_order = Column(SmallInteger, nullable=False, default=0, server_default=sql_text("0"))

    chapters = relationship("Chapter", back_populates="subject", order_by="Chapter.number")


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("subject_id", "number", name="uq_chapters_subject_number"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    number = Column(SmallInteger, nullable=False)
    name = Column(String(160), nullable=False)

    subject = relationship("Subject", back_populates="chapters")
    topics = relationship("Topic", back_populates="chapter", order_by="Topic.sort_order")


class Topic(Base):
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("chapter_id", "name", name="uq_topics_chapter_name"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id"), nullable=False)
    name = Column(String(160), nullable=False)
    sort_order = Column(SmallInteger, nullable=False, default=0, server_default=sql_text("0"))

    chapter = relationship("Chapter", back_populates="topics")


# ---------------------------------------------------------------------------
# Use case 21: Question bank (owner_id NULL = shared LearnLoop bank)
# Use case 22: Teacher's own question (owner_id = teacher)
# Soft delete only (ADR-005): every read goes through
# services/question_bank.visible_questions -> deleted_at IS NULL.
# body JSONB = {"options": [{"key": "A", "text": ...}, ...], "correct": "B"}
# (validated by services/question_bank.McqBody before every write, ADR-001).
# ---------------------------------------------------------------------------
class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        Index(
            "ix_questions_chapter_difficulty_live", "chapter_id", "difficulty",
            postgresql_where=sql_text("deleted_at IS NULL"),
        ),
        Index(
            "ix_questions_owner_live", "owner_id",
            postgresql_where=sql_text("deleted_at IS NULL"),
        ),
    )

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    owner_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    type = Column(
        question_type_enum, nullable=False,
        default=QuestionType.mcq, server_default=sql_text("'mcq'"),
    )
    chapter_id = Column(Integer, ForeignKey("chapters.id"), nullable=False)
    difficulty = Column(difficulty_enum, nullable=False)
    text = Column(Text, nullable=False)
    body = Column(JSONB, nullable=False)
    explanation = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    chapter = relationship("Chapter")
    topics = relationship("Topic", secondary="question_topics", order_by="Topic.sort_order")


class QuestionTopic(Base):
    __tablename__ = "question_topics"
    __table_args__ = (
        PrimaryKeyConstraint("question_id", "topic_id", name="pk_question_topics"),
        Index("ix_question_topics_topic_id", "topic_id"),
    )

    question_id = Column(
        UUID(as_uuid=False), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=False)


# ---------------------------------------------------------------------------
# Use case 15: Create test (teacher)
# The questions live in test_questions (snapshot, ADR-002), not on this row.
# ---------------------------------------------------------------------------
class Test(Base):
    __tablename__ = "tests"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    title = Column(String, nullable=False)
    class_id = Column(UUID(as_uuid=False), ForeignKey("classes.id"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    # Use case 16: set on the first assign; a locked test can't be deleted.
    locked_at = Column(DateTime(timezone=True), nullable=True)

    class_room = relationship("ClassRoom", back_populates="tests")
    subject = relationship("Subject")
    assignments = relationship("TestAssignment", back_populates="test")
    test_questions = relationship(
        "TestQuestion", back_populates="test", order_by="TestQuestion.position",
        cascade="all, delete-orphan", passive_deletes=True,
    )


# ---------------------------------------------------------------------------
# Use case 15: Test question snapshot (ADR-002). A full copy of the bank
# question at test creation, so later bank edits never change the test.
# source_question_id links back to the bank for usage (UC 29) and analytics.
# ---------------------------------------------------------------------------
class TestQuestion(Base):
    __tablename__ = "test_questions"
    __table_args__ = (
        UniqueConstraint("test_id", "position", name="uq_test_questions_test_position"),
        UniqueConstraint("test_id", "source_question_id", name="uq_test_questions_test_source"),
        Index("ix_test_questions_source_question_id", "source_question_id"),
    )

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    test_id = Column(
        UUID(as_uuid=False), ForeignKey("tests.id", ondelete="CASCADE"), nullable=False
    )
    position = Column(SmallInteger, nullable=False)
    source_question_id = Column(
        UUID(as_uuid=False), ForeignKey("questions.id", ondelete="SET NULL"), nullable=True
    )
    type = Column(question_type_enum, nullable=False)
    chapter_id = Column(Integer, ForeignKey("chapters.id"), nullable=False)
    chapter_name = Column(String(160), nullable=False)
    # [{"id": 12, "name": "..."}]
    topics = Column(JSONB, nullable=False, default=list, server_default=sql_text("'[]'::jsonb"))
    difficulty = Column(difficulty_enum, nullable=False)
    text = Column(Text, nullable=False)
    body = Column(JSONB, nullable=False)
    explanation = Column(Text, nullable=False)

    test = relationship("Test", back_populates="test_questions")


# ---------------------------------------------------------------------------
# Use case 16/17/18/19: Assign / attempt / submit / track progress
# Per-question answers live in assignment_answers (ADR-003).
# ---------------------------------------------------------------------------
class TestAssignment(Base):
    __tablename__ = "test_assignments"
    __table_args__ = (UniqueConstraint("test_id", "student_id", name="uq_test_student"),)

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    test_id = Column(UUID(as_uuid=False), ForeignKey("tests.id"), nullable=False, index=True)
    student_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    status = Column(Enum(SubmissionStatus), default=SubmissionStatus.assigned, nullable=False)
    score = Column(Integer, nullable=True)
    # Use case 18: number of questions scored, set on submit together with score.
    total = Column(SmallInteger, nullable=True)
    assigned_at = Column(DateTime, default=datetime.utcnow)
    submitted_at = Column(DateTime, nullable=True)

    test = relationship("Test", back_populates="assignments")
    student = relationship("User")
    answer_rows = relationship(
        "AssignmentAnswer", back_populates="assignment",
        cascade="all, delete-orphan", passive_deletes=True,
    )


# ---------------------------------------------------------------------------
# Use case 18: Submit test - one answer row per question, blanks included
# (chosen_key NULL = left blank, is_correct false). Personal data of children
# (DPDP): visible only to the student and the class teacher.
# ---------------------------------------------------------------------------
class AssignmentAnswer(Base):
    __tablename__ = "assignment_answers"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id", "test_question_id", name="uq_assignment_answers_assignment_question"
        ),
    )

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    assignment_id = Column(
        UUID(as_uuid=False), ForeignKey("test_assignments.id", ondelete="CASCADE"), nullable=False
    )
    test_question_id = Column(UUID(as_uuid=False), ForeignKey("test_questions.id"), nullable=False)
    chosen_key = Column(String(1), nullable=True)
    is_correct = Column(Boolean, nullable=False)

    assignment = relationship("TestAssignment", back_populates="answer_rows")
    test_question = relationship("TestQuestion")


# ---------------------------------------------------------------------------
# Use case 11: Audit logging
# ---------------------------------------------------------------------------
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    user_email = Column(String, nullable=True)
    action = Column(String, nullable=False)
    ip_address = Column(String, nullable=True)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
