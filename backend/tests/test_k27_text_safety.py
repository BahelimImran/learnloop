"""KNOWN_ISSUES #27: NUL / lone-surrogate text must be a 422, never a 500.

The question endpoints are covered in test_s002_own_questions_qa.py. This file covers the
other text inputs, and the login case where a 500 used to show whether an email exists.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app import security
from app.main import app

NUL = "a\u0000b"


@pytest.fixture
def raw():
    # Report a server crash as a 500 status instead of re-raising it.
    return TestClient(app, raise_server_exceptions=False)


def post_raw_json(raw, path, body_text, headers=None):
    """Send JSON text as-is, so a lone surrogate escape (\\ud800) reaches the server."""
    return raw.post(path, content=body_text,
                    headers={**(headers or {}), "Content-Type": "application/json"})


# ---------------- login: same answer for known and unknown emails ----------------
@pytest.mark.parametrize("password_json", ['"a\\u0000b"', '"bad \\ud800 x"'])
def test_login_bad_password_text_gives_same_status_for_known_and_unknown_email(
    raw, make_user, password_json
):
    user = make_user("student")
    known = post_raw_json(raw, "/auth/login", '{"email": "%s", "password": %s}' % (user.email, password_json))
    unknown = post_raw_json(raw, "/auth/login", '{"email": "nobody@example.com", "password": %s}' % password_json)
    assert known.status_code == unknown.status_code == 422
    assert known.json() == unknown.json()


def test_login_still_works_and_wrong_password_still_401(raw, make_user):
    user = make_user("teacher")  # make_user logs in through the real endpoint
    assert raw.post("/auth/login", json={"email": user.email, "password": "wrong-password"}).status_code == 401


def test_verify_password_returns_false_instead_of_raising():
    hashed = security.hash_password("correct-horse")
    assert security.verify_password("correct-horse", hashed) is True
    assert security.verify_password("a\x00b", hashed) is False


# ---------------- unauthenticated token endpoints ----------------
@pytest.mark.parametrize("path,field,extra", [
    ("/auth/verify-email", "token", {}),
    ("/auth/reset-password", "token", {"new_password": "Password123!"}),
    ("/auth/refresh", "refresh_token", {}),
    ("/auth/logout", "refresh_token", {}),
])
def test_token_endpoints_reject_nul_with_422(raw, path, field, extra):
    resp = raw.post(path, json={field: NUL, **extra})
    assert resp.status_code == 422, resp.text[:200]


@pytest.mark.parametrize("path,field", [
    ("/auth/verify-email", "token"),
    ("/auth/refresh", "refresh_token"),
    ("/auth/logout", "refresh_token"),
])
def test_token_endpoints_reject_lone_surrogate_with_422(raw, path, field):
    resp = post_raw_json(raw, path, '{"%s": "bad \\ud800 x"}' % field)
    assert resp.status_code == 422, resp.text[:200]


@pytest.mark.parametrize("path,field", [("/auth/verify-email", "token"), ("/auth/refresh", "refresh_token")])
def test_overlong_token_is_422(raw, path, field):
    assert raw.post(path, json={field: "x" * 257}).status_code == 422


def test_unknown_but_clean_tokens_keep_their_old_4xx(raw):
    # The new type must not change normal answers for a well-formed but unknown token.
    assert raw.post("/auth/verify-email", json={"token": "nope"}).status_code == 400
    assert raw.post("/auth/refresh", json={"refresh_token": "nope"}).status_code == 401


def test_reset_password_rejects_nul_in_new_password(raw):
    resp = raw.post("/auth/reset-password", json={"token": "abc", "new_password": "Password\u0000123"})
    assert resp.status_code == 422


def test_signup_rejects_nul_password_and_saves_nothing(raw):
    resp = raw.post("/auth/signup", json={"email": "nul@example.com", "password": "Password\u0000123"})
    assert resp.status_code == 422
    # The email is still free, so a clean signup works.
    ok = raw.post("/auth/signup", json={"email": "nul@example.com", "password": "Password123"})
    assert ok.status_code in (200, 201), ok.text[:200]


# ---------------- classes ----------------
def test_class_create_rejects_nul_name(raw, teacher):
    resp = raw.post("/teacher/class", json={"name": NUL, "grade": 6}, headers=teacher.headers)
    assert resp.status_code == 422


def test_class_create_keeps_strip_and_length_rules(raw, teacher):
    assert raw.post("/teacher/class", json={"name": "   ", "grade": 6}, headers=teacher.headers).status_code == 422
    assert raw.post("/teacher/class", json={"name": "x" * 101, "grade": 6}, headers=teacher.headers).status_code == 422
    ok = raw.post("/teacher/class", json={"name": "  Class A  ", "grade": 6}, headers=teacher.headers)
    assert ok.status_code in (200, 201) and ok.json()["name"] == "Class A"


def test_join_class_rejects_nul_code(raw, student):
    resp = raw.post("/student/join-class", json={"join_code": NUL}, headers=student.headers)
    assert resp.status_code == 422


# ---------------- tests router ----------------
def test_assign_rejects_nul_ids(raw, teacher):
    body = {"test_id": NUL, "student_ids": ["x"]}
    assert raw.post("/test/assign", json=body, headers=teacher.headers).status_code == 422
    body = {"test_id": "x", "student_ids": [NUL]}
    assert raw.post("/test/assign", json=body, headers=teacher.headers).status_code == 422


def test_error_message_is_readable(raw, teacher):
    resp = raw.post("/teacher/class", json={"name": NUL, "grade": 6}, headers=teacher.headers)
    messages = json.dumps(resp.json()["detail"])
    assert "NUL" in messages
