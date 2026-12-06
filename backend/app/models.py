import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Column, String, Boolean, DateTime, ForeignKey, Integer, Text, Enum, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .database import Base


def gen_uuid():
    return str(uuid.uuid4())


class RoleEnum(str, enum.Enum):
    student = "student"
    teacher = "teacher"
    admin = "admin"


class SubmissionStatus(str, enum.Enum):
    assigned = "assigned"
    in_progress = "in_progress"
    completed = "completed"


# ---------------------------------------------------------------------------
# Use case 1/2/6/8/12: User account, role, verification, admin control
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(Enum(RoleEnum), nullable=False, default=RoleEnum.student)
    is_verified = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)  # admin disable (use case 12)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    classes_taught = relationship("ClassRoom", back_populates="teacher")
    memberships = relationship("ClassMembership", back_populates="student")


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

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    name = Column(String, nullable=False)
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
# Use case 15: Create test (teacher)
# ---------------------------------------------------------------------------
class Test(Base):
    __tablename__ = "tests"

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    title = Column(String, nullable=False)
    class_id = Column(UUID(as_uuid=False), ForeignKey("classes.id"), nullable=False)
    questions = Column(Text, nullable=True)  # JSON-encoded question list
    created_at = Column(DateTime, default=datetime.utcnow)

    class_room = relationship("ClassRoom", back_populates="tests")
    assignments = relationship("TestAssignment", back_populates="test")


# ---------------------------------------------------------------------------
# Use case 16/17/18/19: Assign / attempt / submit / track progress
# ---------------------------------------------------------------------------
class TestAssignment(Base):
    __tablename__ = "test_assignments"
    __table_args__ = (UniqueConstraint("test_id", "student_id", name="uq_test_student"),)

    id = Column(UUID(as_uuid=False), primary_key=True, default=gen_uuid)
    test_id = Column(UUID(as_uuid=False), ForeignKey("tests.id"), nullable=False)
    student_id = Column(UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    status = Column(Enum(SubmissionStatus), default=SubmissionStatus.assigned, nullable=False)
    answers = Column(Text, nullable=True)  # JSON-encoded answers
    score = Column(Integer, nullable=True)
    assigned_at = Column(DateTime, default=datetime.utcnow)
    submitted_at = Column(DateTime, nullable=True)

    test = relationship("Test", back_populates="assignments")
    student = relationship("User")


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
