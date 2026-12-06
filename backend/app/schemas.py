from datetime import datetime
from typing import Optional, List, Any

from pydantic import BaseModel, EmailStr, Field, field_validator

from .models import RoleEnum, SubmissionStatus


# ---------------- Auth ----------------
class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    role: RoleEnum = RoleEnum.student

    @field_validator("role")
    @classmethod
    def no_self_service_admin(cls, value: RoleEnum) -> RoleEnum:
        # Admins are created only via create_admin.py or promoted by another admin.
        if value == RoleEnum.admin:
            raise ValueError("Signup role must be 'student' or 'teacher'")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: RoleEnum


class RefreshRequest(BaseModel):
    refresh_token: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class VerifyEmailRequest(BaseModel):
    token: str


class UserOut(BaseModel):
    id: str
    email: EmailStr
    role: RoleEnum
    is_verified: bool
    is_active: bool

    class Config:
        from_attributes = True


class SignupResponse(UserOut):
    # Demo build only: no email server is wired up, so the verification token is
    # returned to the client (same approach as reset_token in /auth/forgot-password).
    verification_token: Optional[str] = None


# ---------------- Classes ----------------
class ClassCreate(BaseModel):
    name: str


class ClassOut(BaseModel):
    id: str
    name: str
    join_code: str
    teacher_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class JoinClassRequest(BaseModel):
    join_code: str


# ---------------- Tests ----------------
class TestCreate(BaseModel):
    title: str
    class_id: str
    questions: Optional[List[Any]] = None


class TestOut(BaseModel):
    id: str
    title: str
    class_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class AssignTestRequest(BaseModel):
    test_id: str
    student_ids: List[str]


class SubmitTestRequest(BaseModel):
    answers: dict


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


class StudentTestOut(BaseModel):
    assignment_id: str
    test_id: str
    title: str
    status: SubmissionStatus

    class Config:
        from_attributes = True


class ProgressRow(BaseModel):
    student_email: str
    test_title: str
    status: SubmissionStatus
    score: Optional[int] = None


# ---------------- Admin ----------------
class AdminUserUpdate(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[RoleEnum] = None
