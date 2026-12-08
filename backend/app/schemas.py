import re
import uuid
from datetime import datetime
from typing import Annotated, Optional, Literal

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator,
    model_validator,
)

from .models import RoleEnum, SubmissionStatus, QuestionType, Difficulty


# ---------------- Shared text type (KNOWN_ISSUES #27) ----------------
def _db_safe(value: str) -> str:
    """Reject text Postgres/psycopg2 or bcrypt can't handle, so it's a 422 and not a 500."""
    if "\x00" in value:
        raise ValueError("Text can't contain a NUL character")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Text contains an invalid character") from None
    return value


def safe_text(**constraints):
    """A str type for every client-sent string that reaches the DB or a password hash.

    Length/strip rules go in as StringConstraints keywords; the NUL/encoding check runs
    after them (nesting Annotated the other way round breaks the str constraints).
    """
    return Annotated[str, StringConstraints(**constraints), AfterValidator(_db_safe)]


SafeText = safe_text()
Token = safe_text(max_length=256)


# ---------------- Auth ----------------
# Use case 1: teacher mobile. Spaces/dashes allowed, optional +91 or 0, 10 digits starting 6-9.
# [0-9], not \d: \d also matches non-ASCII digits, which the DB CHECK would then reject (500).
_MOBILE_SEPARATORS = re.compile(r"[\s\-]")
_INDIAN_MOBILE = re.compile(r"(\+91|0)?[6-9][0-9]{9}")
TEACHER_FIELDS = ("full_name", "school_name", "mobile")


# Use case 1: SIGNUP - teachers also give name, school and mobile (S-012); students never do.
class SignupRequest(BaseModel):
    email: EmailStr
    password: safe_text(min_length=8)
    role: RoleEnum = RoleEnum.student
    full_name: Optional[safe_text(strip_whitespace=True, min_length=2, max_length=100)] = None
    school_name: Optional[safe_text(strip_whitespace=True, min_length=2, max_length=150)] = None
    mobile: Optional[safe_text(max_length=20)] = None

    @field_validator("role")
    @classmethod
    def no_self_service_admin(cls, value: RoleEnum) -> RoleEnum:
        # Admins are created only via create_admin.py or promoted by another admin.
        if value == RoleEnum.admin:
            raise ValueError("Signup role must be 'student' or 'teacher'")
        return value

    @field_validator("mobile")
    @classmethod
    def normalise_mobile(cls, value: Optional[str]) -> Optional[str]:
        """Store every mobile as +91XXXXXXXXXX (matches ck_users_mobile_format)."""
        if value is None:
            return None
        compact = _MOBILE_SEPARATORS.sub("", value)
        if not _INDIAN_MOBILE.fullmatch(compact):
            raise ValueError("Enter a 10-digit Indian mobile number")
        return "+91" + compact[-10:]

    @model_validator(mode="after")
    def teacher_fields_by_role(self) -> "SignupRequest":
        given = {name: getattr(self, name) is not None for name in TEACHER_FIELDS}
        if self.role == RoleEnum.teacher:
            missing = [name for name, present in given.items() if not present]
            if missing:
                raise ValueError("; ".join(f"{name} is required for teachers" for name in missing))
        elif any(given.values()):
            raise ValueError("Students don't give a name, school or mobile")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: SafeText


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: RoleEnum


class RefreshRequest(BaseModel):
    refresh_token: Token


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: Token
    new_password: safe_text(min_length=8)


class VerifyEmailRequest(BaseModel):
    token: Token


# Use case 7/12/33: a user as seen by themselves (/auth/me, signup) or an admin. Never put
# this in a response another teacher or a student can read (name/school/mobile, D-012).
class UserOut(BaseModel):
    id: str
    email: EmailStr
    role: RoleEnum
    is_verified: bool
    is_active: bool
    full_name: Optional[str] = None
    school_name: Optional[str] = None
    mobile: Optional[str] = None
    approved_at: Optional[datetime] = None
    pending_approval: bool  # User.pending_approval property
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class SignupResponse(UserOut):
    # Demo build only: no email server is wired up, so the verification token is
    # returned to the client (same approach as reset_token in /auth/forgot-password).
    verification_token: Optional[str] = None


# Use case 6: WhatsApp contact for the "Waiting for approval" page.
# International digits, no "+", ready for https://wa.me/<whatsapp>. None = not configured.
class ApprovalContactOut(BaseModel):
    whatsapp: Optional[str] = None


# ---------------- Classes ----------------
# Use case 13: CREATE CLASS - grade (Class 1-12) is required and never changes.
class ClassCreate(BaseModel):
    name: safe_text(strip_whitespace=True, min_length=1, max_length=100)
    grade: int = Field(ge=1, le=12)


class ClassOut(BaseModel):
    id: str
    name: str
    grade: int
    join_code: str
    teacher_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class JoinClassRequest(BaseModel):
    join_code: safe_text(max_length=64)


# Use case 13: CREATE CLASS - one row of the class roster (GET /teacher/class/{id}/students)
class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str


# ---------------- Syllabus + question bank (D-001) ----------------
# Use case 21: Browse question bank - syllabus tree for one grade
class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class ChapterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: int
    name: str
    topics: list[TopicOut]


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    chapters: list[ChapterOut]


class SyllabusOut(BaseModel):
    grade: int
    subjects: list[SubjectOut]


OptionKey = Literal["A", "B", "C", "D"]


# Use case 21: one MCQ option as shown to a teacher (shared by later test/result schemas)
class OptionOut(BaseModel):
    key: OptionKey
    text: str


# Use case 29 (S-010): "used before" badge. None on QuestionOut when count = 0.
class UsageSummary(BaseModel):
    count: int
    seen_in_class: bool


# Use case 21/22: a bank question as listed for a teacher (answer key included)
class QuestionOut(BaseModel):
    id: str
    type: QuestionType
    grade: int  # the subject's grade (added in S-002 so the edit form can load the syllabus)
    subject_id: int
    subject_name: str
    chapter_id: int
    chapter_name: str
    topics: list[TopicOut]
    difficulty: Difficulty
    text: str
    options: list[OptionOut]
    correct_key: Literal["A", "B", "C", "D"]
    explanation: str
    source: Literal["bank", "mine"]
    usage: Optional[UsageSummary] = None


class QuestionPage(BaseModel):
    items: list[QuestionOut]
    total: int


# Use case 22: Write own question - create/edit body (POST /questions, PUT /questions/{id}).
# Rule 2: exactly 4 non-empty, distinct options and exactly 1 correct (correct_index).
# Rule 3: explanation required. The chapter/topics are checked against the syllabus in
# services/question_bank (rule 5).
QUESTION_OPTION_COUNT = 4
QUESTION_MAX_TOPICS = 10


class QuestionWrite(BaseModel):
    chapter_id: int
    topic_ids: list[int] = Field(default_factory=list, max_length=QUESTION_MAX_TOPICS)
    difficulty: Difficulty
    text: safe_text(strip_whitespace=True, min_length=1, max_length=1000)
    options: list[safe_text(strip_whitespace=True, min_length=1, max_length=300)]
    correct_index: int = Field(ge=0, le=QUESTION_OPTION_COUNT - 1)
    explanation: safe_text(strip_whitespace=True, min_length=1, max_length=2000)

    @field_validator("options")
    @classmethod
    def four_distinct_options(cls, options: list[str]) -> list[str]:
        if len(options) != QUESTION_OPTION_COUNT:
            raise ValueError(
                f"Exactly {QUESTION_OPTION_COUNT} options are required, got {len(options)}"
            )
        seen = set()
        for text in options:
            norm = text.casefold()  # already stripped
            if norm in seen:
                raise ValueError(f"Options must all be different: {text!r} appears twice")
            seen.add(norm)
        return options


# Use case 23: Generate questions - "N questions on this chapter" from the bank.
# Grade comes from the class. Nothing is saved (S-003 rule 4).
GENERATE_MAX = 50


class GenerateRequest(BaseModel):
    class_id: uuid.UUID
    subject_id: int
    chapter_id: int
    topic_ids: list[int] = Field(default_factory=list)
    difficulty: Literal["easy", "medium", "hard", "mixed"]
    count: int = Field(ge=1, le=GENERATE_MAX)
    # "Replace one" = count 1 + the IDs already in the set.
    exclude_ids: list[uuid.UUID] = Field(default_factory=list, max_length=GENERATE_MAX)


class GenerateOut(BaseModel):
    items: list[QuestionOut]
    requested: int
    returned: int
    used_count: int  # always 0 until S-010 adds "used before"
    message: Optional[str] = None


# ---------------- Tests ----------------
TEST_MAX_QUESTIONS = 50
ASSIGN_MAX_STUDENTS = 200


def _repeated(ids: list[uuid.UUID]) -> list[str]:
    """IDs that appear more than once, in order of their first repeat."""
    seen, repeated = set(), []
    for value in ids:
        if value in seen and str(value) not in repeated:
            repeated.append(str(value))
        seen.add(value)
    return repeated


# Use case 15: CREATE TEST - a test built from selected bank / own questions (D-001).
# Order of question_ids = test order. Grade comes from the class.
class TestCreate(BaseModel):
    class_id: uuid.UUID
    title: safe_text(strip_whitespace=True, min_length=1, max_length=200)
    subject_id: int
    question_ids: list[uuid.UUID] = Field(min_length=1, max_length=TEST_MAX_QUESTIONS)

    @field_validator("question_ids")
    @classmethod
    def unique_questions(cls, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        repeated = _repeated(ids)
        if repeated:
            raise ValueError(f"Each question can be added only once (repeated: {', '.join(repeated)})")
        return ids


# Use case 15: one snapshot question of a test, as the class teacher sees it (answer included)
class TestQuestionOut(BaseModel):
    id: str
    position: int
    text: str
    options: list[OptionOut]
    correct_key: Literal["A", "B", "C", "D"]
    explanation: str
    difficulty: Difficulty
    chapter_name: str
    topics: list[TopicOut]
    source_question_id: Optional[str] = None  # NULL if the bank row is ever hard-deleted


# Use case 15/19: one card in a class's Tests list
class TestSummaryOut(BaseModel):
    id: str
    title: str
    subject_name: str
    chapters: list[str]
    topics: list[str]
    created_at: datetime
    question_count: int
    locked: bool
    assigned_count: int  # every assignment, whatever its status
    in_progress_count: int
    attempted_count: int  # completed
    average_score: Optional[float] = None  # completed + scored only, 1 decimal
    total: int  # = question_count


# Use case 15/19: one test with its snapshot questions
class TestDetailOut(TestSummaryOut):
    class_id: str
    questions: list[TestQuestionOut]


# Use case 16: ASSIGN TEST - chosen students only, all or nothing (D-001)
class AssignTestRequest(BaseModel):
    test_id: uuid.UUID
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=ASSIGN_MAX_STUDENTS)

    @field_validator("student_ids")
    @classmethod
    def unique_students(cls, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        repeated = _repeated(ids)
        if repeated:
            raise ValueError(f"Each student can be listed only once (repeated: {', '.join(repeated)})")
        return ids


# Use case 18: SUBMIT TEST - test_question id -> chosen option (None = blank).
# Missing questions are blank too, so {} is a valid all-blank submission. A malformed id
# or an option outside A-D is a 422 here; ids not in this test are a 422 in the service.
class SubmitTestRequest(BaseModel):
    answers: dict[uuid.UUID, Optional[OptionKey]] = Field(max_length=TEST_MAX_QUESTIONS)


class AssignmentOut(BaseModel):
    id: str
    test_id: str
    student_id: str
    status: SubmissionStatus
    score: Optional[int] = None
    assigned_at: datetime
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# Use case 16: result of POST /test/assign. already_assigned = student ids (request order)
class AssignResultOut(BaseModel):
    created: list[AssignmentOut]
    already_assigned: list[str]


# Use case 17: ATTEMPT TEST / Use case 24: VIEW MY RESULT - one row of the student's
# dashboard. score/total are None until submitted.
class StudentTestOut(BaseModel):
    assignment_id: str
    test_id: str
    title: str
    subject_name: str
    question_count: int
    status: SubmissionStatus
    score: Optional[int] = None
    total: Optional[int] = None
    assigned_at: datetime
    submitted_at: Optional[datetime] = None


# Use case 17: ATTEMPT TEST - one question as the student sees it before submitting.
# Deliberately has NO correct_key / explanation / body field (S-005 rule 1), so the
# server can't leak the answer even by accident.
class AttemptQuestionOut(BaseModel):
    id: str  # test_question id (the key to use in SubmitTestRequest.answers)
    position: int
    text: str
    options: list[OptionOut]


# Use case 17: ATTEMPT TEST - GET /test/student/tests/{assignment_id}
class AttemptOut(BaseModel):
    assignment_id: str
    test_id: str
    title: str
    subject_name: str
    chapters: list[str]  # distinct, snapshot order
    question_count: int
    status: SubmissionStatus
    questions: list[AttemptQuestionOut]


# Use case 24: VIEW MY RESULT - one question after submitting (answer + explanation shown)
class ResultQuestionOut(BaseModel):
    id: str
    position: int
    text: str
    options: list[OptionOut]
    chosen_key: Optional[OptionKey] = None  # None = left blank
    correct_key: OptionKey
    is_correct: bool
    explanation: str


# Use case 18: SUBMIT TEST (response) / Use case 24: VIEW MY RESULT
class ResultOut(BaseModel):
    assignment_id: str
    test_id: str
    title: str
    subject_name: str
    score: int
    total: int
    percent: int  # 100 * score / total, rounded half up
    submitted_at: datetime
    questions: list[ResultQuestionOut]


# Use case 19: TRACK PROGRESS - one assigned student of a test (every status).
# score/total/submitted_at are None until submitted.
class StudentResultRow(BaseModel):
    assignment_id: str
    student_id: str
    student_email: str
    status: SubmissionStatus
    score: Optional[int] = None
    total: Optional[int] = None
    submitted_at: Optional[datetime] = None


# Use case 19: TRACK PROGRESS - GET /test/{test_id}/results. `test` has the same counts and
# average as the class Tests list; students are ordered by email.
class TestResultsOut(BaseModel):
    test: TestSummaryOut
    students: list[StudentResultRow]


# Use case 19: TRACK PROGRESS - the teacher's view of one student's submitted sheet
# (same fields as the student's own result, plus whose sheet it is).
class TeacherSheetOut(ResultOut):
    student_email: str


# ---------------- Admin ----------------
class AdminUserUpdate(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[RoleEnum] = None
