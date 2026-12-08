"""Shared pytest setup for the LearnLoop backend.

Safety first: these tests run ONLY against the database `learnloop_test`.
The URL is built from the DATABASE_URL in backend/.env (or TEST_DATABASE_URL)
by swapping the database name. The run aborts if the final name isn't
`learnloop_test`. The password is never printed.

Isolation: the schema is built once per session with `alembic downgrade base`
then `alembic upgrade head` (so the migration is tested too). After every test
all data tables are TRUNCATEd (alembic_version is kept). Truncating is simpler
and more reliable here than a transaction-per-test pattern, because the app
commits inside its handlers (log_action commits) and opens its own sessions.
"""
import itertools
import os
import secrets
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import psycopg2
import pytest
from dotenv import dotenv_values
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

REQUIRED_DB_NAME = "learnloop_test"
TEST_PASSWORD = "Test-Passw0rd!"  # test-only credential for factory users


def _build_test_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        url = make_url(explicit)
    else:
        main_url = dotenv_values(BACKEND_DIR / ".env").get("DATABASE_URL")
        if not main_url:
            raise RuntimeError("DATABASE_URL not found in backend/.env; set TEST_DATABASE_URL")
        url = make_url(main_url).set(database=REQUIRED_DB_NAME)
    if url.database != REQUIRED_DB_NAME:
        raise RuntimeError(
            f"SAFETY GUARD: test database must be named {REQUIRED_DB_NAME!r}, got {url.database!r}"
        )
    if url.host not in ("localhost", "127.0.0.1"):
        raise RuntimeError("SAFETY GUARD: tests only run against a local database")
    return url.render_as_string(hide_password=False)


TEST_DATABASE_URL = _build_test_url()
# Must happen before `import app...`: app/database.py builds the engine at import time,
# and pydantic-settings lets an env var override .env.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models, security  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

# Second guard, on what the app really connects to.
assert make_url(settings.database_url).database == REQUIRED_DB_NAME
assert engine.url.database == REQUIRED_DB_NAME


def _ensure_database_exists() -> None:
    url = make_url(TEST_DATABASE_URL)
    try:
        psycopg2.connect(
            dbname=url.database, user=url.username, password=url.password,
            host=url.host, port=url.port,
        ).close()
        return
    except psycopg2.OperationalError:
        pass
    admin = psycopg2.connect(
        dbname="postgres", user=url.username, password=url.password, host=url.host, port=url.port,
    )
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f'CREATE DATABASE "{REQUIRED_DB_NAME}"')
    admin.close()


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def _database_schema():
    _ensure_database_exists()
    cfg = _alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


def _truncate_all() -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL lock_timeout = '10s'")
        names = [
            t.name for t in models.Base.metadata.sorted_tables if t.name != "alembic_version"
        ]
        conn.exec_driver_sql(
            "TRUNCATE " + ", ".join(f'"{n}"' for n in names) + " RESTART IDENTITY CASCADE"
        )


@pytest.fixture(autouse=True)
def _clean_database(_database_schema):
    # Autouse fixtures are set up first, so this teardown runs after every other fixture
    # (e.g. `db` sessions) is closed, and TRUNCATE can't block on their locks.
    _truncate_all()
    yield
    _truncate_all()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
_PASSWORD_HASH = security.hash_password(TEST_PASSWORD)  # hashed once: bcrypt is slow
_counter = itertools.count(1)


@pytest.fixture
def make_user(client):
    """make_user(role, email=None, approved=True) -> user with .id .email .role .headers.

    Created directly in the DB (verified + active), then logged in through the real
    POST /auth/login to get the token. Every user has a distinct email, so the
    per-account lockout never interferes.
    Teachers are approved by default (S-012); approved=False makes a pending teacher.
    """

    def _make(role="teacher", email=None, approved=True):
        email = email or f"{role}{next(_counter)}-{secrets.token_hex(3)}@example.com"
        is_teacher = models.RoleEnum(role) == models.RoleEnum.teacher
        with SessionLocal() as s:
            user = models.User(
                email=email,
                hashed_password=_PASSWORD_HASH,
                role=models.RoleEnum(role),
                is_verified=True,
                is_active=True,
                approved_at=datetime.now(timezone.utc) if is_teacher and approved else None,
            )
            s.add(user)
            s.commit()
            user_id = user.id
        resp = client.post("/auth/login", json={"email": email, "password": TEST_PASSWORD})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        return SimpleNamespace(
            id=user_id, email=email, role=role,
            access_token=body["access_token"],
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )

    return _make


@pytest.fixture
def teacher(make_user):
    return make_user("teacher")


@pytest.fixture
def teacher2(make_user):
    return make_user("teacher")


@pytest.fixture
def student(make_user):
    return make_user("student")


@pytest.fixture
def admin(make_user):
    return make_user("admin")


# ---------------------------------------------------------------------------
# Classes
# ---------------------------------------------------------------------------
@pytest.fixture
def make_class():
    """make_class(teacher, grade=6, name="Class A") -> SimpleNamespace(id, name, grade, ...)."""

    def _make(teacher, grade=6, name="Class A"):
        with SessionLocal() as s:
            row = models.ClassRoom(
                name=name, grade=grade, teacher_id=teacher.id,
                join_code=secrets.token_hex(3).upper(),
            )
            s.add(row)
            s.commit()
            return SimpleNamespace(
                id=row.id, name=row.name, grade=row.grade, join_code=row.join_code,
                teacher_id=row.teacher_id,
            )

    return _make


@pytest.fixture
def join_class():
    def _join(student, class_room):
        with SessionLocal() as s:
            s.add(models.ClassMembership(student_id=student.id, class_id=class_room.id))
            s.commit()

    return _join


# ---------------------------------------------------------------------------
# Small deterministic syllabus (Class 6: Maths + Science, Class 8: Science chapter only)
# ---------------------------------------------------------------------------
@pytest.fixture
def syllabus():
    """Inserted directly. Names are deliberately unlike the real seed content.

    syl.maths / syl.science: .id .name; chapters: syl.m1, syl.m2 (Maths), syl.s1 (Science),
    each with .id .number .name; topics: syl.topic["m1a"] etc. -> id.
    syl.c8 is a Class 8 Science chapter with no topics and no questions.
    """
    with SessionLocal() as s:
        maths = models.Subject(grade=6, slug="tmaths", name="Test Maths", sort_order=1)
        science = models.Subject(grade=6, slug="tscience", name="Test Science", sort_order=2)
        sci8 = models.Subject(grade=8, slug="tscience", name="Test Science 8", sort_order=1)
        s.add_all([maths, science, sci8])
        s.flush()
        m1 = models.Chapter(subject_id=maths.id, number=1, name="M-One")
        m2 = models.Chapter(subject_id=maths.id, number=2, name="M-Two")
        s1 = models.Chapter(subject_id=science.id, number=1, name="S-One")
        c8 = models.Chapter(subject_id=sci8.id, number=1, name="Eight-One")
        s.add_all([m1, m2, s1, c8])
        s.flush()
        topics = {}
        for key, chapter, name, order in [
            ("m1a", m1, "M1 Alpha", 0), ("m1b", m1, "M1 Beta", 1), ("m1c", m1, "M1 Gamma", 2),
            ("m2a", m2, "M2 Alpha", 0), ("s1a", s1, "S1 Alpha", 0),
        ]:
            t = models.Topic(chapter_id=chapter.id, name=name, sort_order=order)
            s.add(t)
            s.flush()
            topics[key] = t.id
        s.commit()

        def ch(row):
            return SimpleNamespace(id=row.id, number=row.number, name=row.name)

        return SimpleNamespace(
            maths=SimpleNamespace(id=maths.id, name=maths.name),
            science=SimpleNamespace(id=science.id, name=science.name),
            sci8=SimpleNamespace(id=sci8.id, name=sci8.name),
            m1=ch(m1), m2=ch(m2), s1=ch(s1), c8=ch(c8),
            topic=topics,
        )


@pytest.fixture
def make_question(syllabus):
    """make_question(owner=None, chapter=None, topics=(), difficulty="medium", text=None,
    deleted=False, correct="B") -> SimpleNamespace(id, text, chapter_id, ...).

    owner=None makes a shared bank question. `topics` are keys of syllabus.topic.
    """

    def _make(owner=None, chapter=None, topics=(), difficulty="medium", text=None,
              deleted=False, correct="B"):
        chapter = chapter or syllabus.m1
        text = text or f"Question {uuid.uuid4().hex[:8]}?"
        body = {
            "options": [{"key": k, "text": f"{text[:12]} option {k}"} for k in "ABCD"],
            "correct": correct,
        }
        with SessionLocal() as s:
            q = models.Question(
                owner_id=owner.id if owner else None,
                type=models.QuestionType.mcq,
                chapter_id=chapter.id,
                difficulty=models.Difficulty(difficulty),
                text=text,
                body=body,
                explanation=f"Because of {text[:20]}",
                deleted_at=datetime.now(timezone.utc) if deleted else None,
            )
            s.add(q)
            s.flush()
            for key in topics:
                s.add(models.QuestionTopic(question_id=q.id, topic_id=syllabus.topic[key]))
            s.commit()
            return SimpleNamespace(
                id=q.id, text=text, chapter_id=chapter.id, difficulty=difficulty, correct=correct,
            )

    return _make


# ---------------------------------------------------------------------------
# Audit log helper
# ---------------------------------------------------------------------------
@pytest.fixture
def audit_rows():
    """audit_rows(action) -> list of (user_email, detail) for that action."""

    def _rows(action):
        with SessionLocal() as s:
            return [
                (r.user_email, r.detail)
                for r in s.query(models.AuditLog).filter(models.AuditLog.action == action)
            ]

    return _rows
