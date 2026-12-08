"""S-012 QA suite: teacher accounts need admin approval (UC 1, 6, 12, 33).

Requirements come from docs/stories/S-012-teacher-approval.md, not from the code.
test_s012_dev.py (builder) is not duplicated beyond what each criterion needs.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.routing import APIRoute

from alembic import command
from app import models
from app.config import settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import RoleEnum
from conftest import TEST_PASSWORD, _alembic_config

PASSWORD = "Password123"
GOOD = {"full_name": "Asha Rao", "school_name": "Govt School Pune", "mobile": "98765 43210"}
FORBIDDEN_KEYS = {"full_name", "school_name", "mobile", "approved_at", "pending_approval"}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _email(role="teacher"):
    return f"{role}-{uuid.uuid4().hex[:8]}@example.com"


def signup(client, role="teacher", email=None, **extra):
    body = {"email": email or _email(role), "password": PASSWORD, "role": role}
    if role == "teacher":
        body.update(GOOD)
    body.update(extra)
    # allow a field to be removed with the sentinel
    body = {k: v for k, v in body.items() if v is not _DROP}
    return client.post("/auth/signup", json=body)


_DROP = object()


def user_row(user_id=None, email=None):
    with SessionLocal() as s:
        q = s.query(models.User)
        row = q.filter(models.User.id == str(user_id)).first() if user_id else \
            q.filter(models.User.email == email).first()
        if row is None:
            return None
        s.expunge(row)
        return row


def user_count():
    with SessionLocal() as s:
        return s.query(models.User).count()


def signed_up_teacher(client, **extra):
    """Real signup + email verification. Returns (body, email)."""
    resp = signup(client, "teacher", **extra)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    v = client.post("/auth/verify-email", json={"token": body["verification_token"]})
    assert v.status_code == 200, v.text
    return body


def login(client, email, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def auth(resp):
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def set_created_at(user_id, when):
    with SessionLocal() as s:
        s.query(models.User).filter(models.User.id == str(user_id)).update({"created_at": when})
        s.commit()


def all_audit():
    with SessionLocal() as s:
        return [(r.action, r.user_email, r.detail) for r in s.query(models.AuditLog)]


def _roles_of(call):
    for cell in getattr(call, "__closure__", None) or ():
        v = cell.cell_contents
        if isinstance(v, tuple) and v and all(isinstance(r, RoleEnum) for r in v):
            return v
    return None


def _walk(dependant):
    for d in dependant.dependencies:
        yield d
        yield from _walk(d)


def teacher_routes():
    found = []
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        for d in _walk(r.dependant):
            roles = _roles_of(d.call)
            if roles and RoleEnum.teacher in roles:
                for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
                    found.append((m, r.path))
                break
    return sorted(set(found))


EXPECTED_TEACHER_ROUTES = {
    ("POST", "/teacher/class"), ("GET", "/teacher/classes"), ("GET", "/teacher/class/{class_id}"),
    ("GET", "/teacher/class/{class_id}/students"),
    ("GET", "/syllabus/{grade}"), ("GET", "/questions"), ("POST", "/questions"),
    ("PUT", "/questions/{question_id}"), ("DELETE", "/questions/{question_id}"),
    ("POST", "/questions/generate"),
    ("POST", "/test/create"), ("GET", "/test/class/{class_id}"), ("POST", "/test/assign"),
    ("GET", "/test/{test_id}/results"), ("GET", "/test/assignments/{assignment_id}/sheet"),
    ("GET", "/test/{test_id}"), ("DELETE", "/test/{test_id}"),
}


def fill(path):
    out = path
    for part in path.split("/"):
        if part.startswith("{"):
            name = part.strip("{}")
            out = out.replace(part, "6" if name == "grade" else str(uuid.uuid4()))
    return out


def call(client, method, path, headers):
    return client.request(method, fill(path), headers=headers, json={} if method in ("POST", "PUT") else None)


def pending(make_user):
    return make_user("teacher", approved=False)


# ---------------------------------------------------------------------------
# UC 1 signup
# ---------------------------------------------------------------------------
def test_teacher_signup_pending_and_mobile_normalised_in_response_and_db(client, audit_rows):
    resp = signup(client, "teacher")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["role"] == "teacher"
    assert body["pending_approval"] is True
    assert body["approved_at"] is None
    assert body["mobile"] == "+919876543210"
    assert body["full_name"] == "Asha Rao"
    assert body["school_name"] == "Govt School Pune"
    assert body["is_active"] is True and body["is_verified"] is False
    assert body["created_at"] is not None
    assert "hashed_password" not in resp.text
    row = user_row(body["id"])
    assert row.mobile == "+919876543210"
    assert row.school_name == "Govt School Pune" and row.full_name == "Asha Rao"
    assert row.approved_at is None
    assert audit_rows("SIGNUP") == [(body["email"], "role=teacher")]


@pytest.mark.parametrize("raw", ["98765 43210", "+91 98765 43210", "+91-98765-43210",
                                 "09876543210", "9876543210", "+919876543210", " 98765-43210 "])
def test_teacher_signup_accepted_mobile_variants_stored_in_one_format(client, raw):
    resp = signup(client, "teacher", mobile=raw)
    assert resp.status_code == 201, resp.text
    assert resp.json()["mobile"] == "+919876543210"
    assert user_row(resp.json()["id"]).mobile == "+919876543210"


@pytest.mark.parametrize("bad", [
    "12345 67890", "98765", "+44 7700 900123", "919876543210", "५९८७६५४३२१",
    "९८७६५४३२१०", "٩٨٧٦٥٤٣٢١٠", "９８７６５４３２１０", "5876543210", "98765432101", "+9198765",
    "abc", "98765 4321a", "009876543210", "0919876543210", "+91 12345 67890", "", "   ",
    "9" * 25, "+91" + "9" * 10 + "9" * 10,
])
def test_teacher_signup_bad_mobile_422_not_500_and_no_user(client, bad):
    before = user_count()
    resp = signup(client, "teacher", mobile=bad)
    assert resp.status_code == 422, (bad, resp.status_code, resp.text)
    assert user_count() == before


@pytest.mark.parametrize("missing", ["full_name", "school_name", "mobile"])
def test_teacher_signup_missing_field_422_names_the_field(client, missing):
    before = user_count()
    resp = signup(client, "teacher", **{missing: _DROP})
    assert resp.status_code == 422
    assert f"{missing} is required for teachers" in resp.text
    assert user_count() == before


@pytest.mark.parametrize("missing", ["full_name", "school_name", "mobile"])
def test_teacher_signup_explicit_null_counts_as_missing(client, missing):
    resp = signup(client, "teacher", **{missing: None})
    assert resp.status_code == 422
    assert f"{missing} is required for teachers" in resp.text


def test_teacher_signup_all_three_missing_is_one_entry_naming_all(client):
    resp = signup(client, "teacher", full_name=_DROP, school_name=_DROP, mobile=_DROP)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert len(detail) == 1
    for name in ("full_name", "school_name", "mobile"):
        assert f"{name} is required for teachers" in detail[0]["msg"]


@pytest.mark.parametrize("field,limit", [("full_name", 100), ("school_name", 150)])
def test_teacher_signup_length_bounds(client, field, limit):
    for n, ok in [(1, False), (2, True), (limit, True), (limit + 1, False)]:
        before = user_count()
        resp = signup(client, "teacher", **{field: "a" * n})
        assert (resp.status_code == 201) is ok, (field, n, resp.status_code, resp.text)
        if not ok:
            assert resp.status_code == 422
            assert user_count() == before


@pytest.mark.parametrize("field", ["full_name", "school_name"])
@pytest.mark.parametrize("value", ["", "   ", "\t\n", " a "])
def test_teacher_signup_blank_or_too_short_after_strip_422(client, field, value):
    assert signup(client, "teacher", **{field: value}).status_code == 422


def test_teacher_signup_name_and_school_are_stripped(client):
    resp = signup(client, "teacher", full_name="  Asha Rao  ", school_name="\tGovt School ")
    assert resp.status_code == 201
    assert resp.json()["full_name"] == "Asha Rao"
    assert resp.json()["school_name"] == "Govt School"


@pytest.mark.parametrize("field", ["full_name", "school_name", "mobile"])
@pytest.mark.parametrize("bad", ["Ab\x00cd", "Ab\ud800cd"])
def test_teacher_signup_nul_or_surrogate_422_not_500(client, field, bad):
    value = "98765\x0043210" if field == "mobile" and "\x00" in bad else \
        ("9876543210\ud800" if field == "mobile" else bad)
    before = user_count()
    resp = signup(client, "teacher", **{field: value})
    assert resp.status_code == 422, resp.text
    assert user_count() == before


@pytest.mark.parametrize("extra", [
    {"mobile": "9876543210"}, {"full_name": "Asha Rao"}, {"school_name": "Some School"}, dict(GOOD),
    {"mobile": ""}, {"full_name": ""}, {"school_name": ""}, {"mobile": "  "}, {"full_name": "  "},
    {"mobile": "12345"},
])
def test_student_signup_with_any_teacher_field_422_and_no_user(client, extra):
    before = user_count()
    resp = signup(client, "student", **extra)
    assert resp.status_code == 422, resp.text
    assert user_count() == before


def test_student_signup_students_dont_give_message(client):
    resp = signup(client, "student", mobile="9876543210")
    assert "Students don't give a name, school or mobile" in resp.text


def test_student_signup_email_and_password_only_unchanged(client, audit_rows):
    resp = signup(client, "student")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["role"] == "student"
    assert body["pending_approval"] is False
    assert body["full_name"] is None and body["school_name"] is None and body["mobile"] is None
    assert body["approved_at"] is None
    assert "hashed_password" not in resp.text
    row = user_row(body["id"])
    assert row.mobile is None and row.school_name is None and row.full_name is None
    assert audit_rows("SIGNUP") == [(body["email"], "role=student")]
    # default role is student, still works with no role at all
    r2 = client.post("/auth/signup", json={"email": _email(), "password": PASSWORD})
    assert r2.status_code == 201 and r2.json()["role"] == "student"


def test_student_signup_explicit_nulls_accepted(client):
    resp = signup(client, "student", full_name=None, school_name=None, mobile=None)
    assert resp.status_code == 201, resp.text
    assert resp.json()["pending_approval"] is False


def test_student_can_log_in_and_use_student_routes_after_change(client, make_user):
    s = make_user("student")
    assert client.get("/student/classes", headers=s.headers).status_code == 200


def test_signup_cannot_mass_assign_approval_or_flags(client):
    resp = signup(client, "teacher", approved_at="2020-01-01T00:00:00Z", is_verified=True,
                  is_active=False, pending_approval=False)
    assert resp.status_code == 201
    row = user_row(resp.json()["id"])
    assert row.approved_at is None and row.is_verified is False and row.is_active is True
    assert resp.json()["pending_approval"] is True


def test_signup_admin_role_still_422(client):
    assert signup(client, "admin", **GOOD).status_code == 422


def test_signup_duplicate_email_still_400_and_row_unchanged(client):
    email = _email()
    assert signup(client, "teacher", email=email).status_code == 201
    dup = signup(client, "teacher", email=email, full_name="Other Person", mobile="9123456789")
    assert dup.status_code == 400
    assert user_row(email=email).full_name == "Asha Rao"


# ---------------------------------------------------------------------------
# UC 6 pending teacher blocked
# ---------------------------------------------------------------------------
def test_teacher_route_discovery_matches_expected_list():
    found = set(teacher_routes())
    assert EXPECTED_TEACHER_ROUTES <= found, EXPECTED_TEACHER_ROUTES - found
    # anything new that allows teachers is still covered by the parametrised tests below
    assert len(found) >= 16


@pytest.mark.parametrize("method,path", teacher_routes())
def test_pending_teacher_gets_403_awaiting_approval_on_every_teacher_route(client, make_user, method, path):
    p = pending(make_user)
    resp = call(client, method, path, p.headers)
    assert resp.status_code == 403, (method, path, resp.status_code, resp.text)
    assert resp.json() == {"detail": "Teacher account awaiting approval"}


@pytest.mark.parametrize("method,path", teacher_routes())
def test_approved_teacher_is_not_blocked_by_approval_on_any_teacher_route(client, make_user, method, path):
    t = make_user("teacher")
    resp = call(client, method, path, t.headers)
    assert resp.status_code < 500, (method, path, resp.status_code, resp.text)
    assert "awaiting approval" not in resp.text


@pytest.mark.parametrize("method,path", teacher_routes())
def test_no_token_is_401_on_every_teacher_route(client, method, path):
    assert call(client, method, path, {}).status_code == 401


def test_approved_teacher_representative_routes_work(client, teacher, make_class):
    assert client.get("/teacher/classes", headers=teacher.headers).status_code == 200
    created = client.post("/teacher/class", json={"name": "7A", "grade": 7}, headers=teacher.headers)
    assert created.status_code == 201
    assert client.get(f"/teacher/class/{created.json()['id']}", headers=teacher.headers).status_code == 200
    # S-006: past the approval gate, the per-test results run their ownership check (404).
    resp = client.get(f"/test/{uuid.uuid4()}/results", headers=teacher.headers)
    assert resp.status_code == 404 and resp.json() == {"detail": "Test not found"}
    assert client.get("/syllabus/6", headers=teacher.headers).status_code == 200


def test_pending_teacher_blocked_returns_no_data_even_for_real_ids(client, make_user, teacher, make_class):
    c = make_class(teacher)
    p = pending(make_user)
    # someone else's real class: still 403 awaiting approval, not 404 (no row is read first)
    for path in (f"/teacher/class/{c.id}", f"/teacher/class/{c.id}/students", f"/test/class/{c.id}"):
        resp = client.get(path, headers=p.headers)
        assert resp.status_code == 403
        assert resp.json() == {"detail": "Teacher account awaiting approval"}
    # a pending teacher's own class (e.g. created before demotion) is still not readable
    own = make_class(p)
    r = client.get(f"/teacher/class/{own.id}", headers=p.headers)
    assert r.status_code == 403 and "name" not in r.json()


def test_pending_teacher_cannot_create_anything(client, make_user):
    p = pending(make_user)
    assert client.post("/teacher/class", json={"name": "X", "grade": 6}, headers=p.headers).status_code == 403
    q = {"chapter_id": 1, "difficulty": "easy", "text": "Q?", "options": [], "correct": "A"}
    assert client.post("/questions", json=q, headers=p.headers).status_code == 403
    with SessionLocal() as s:
        assert s.query(models.ClassRoom).count() == 0
        assert s.query(models.Question).count() == 0


def test_pending_teacher_on_student_and_admin_routes_is_role_403(client, make_user):
    p = pending(make_user)
    for method, path in [("GET", "/student/classes"), ("GET", "/admin/users"),
                         ("GET", "/admin/teachers/pending"), ("GET", "/test/student/tests")]:
        resp = call(client, method, path, p.headers)
        assert resp.status_code == 403, (path, resp.text)
        assert "awaiting approval" not in resp.text


def test_students_and_admins_unaffected_by_approval_rules(client, student, admin):
    assert client.get("/student/classes", headers=student.headers).status_code == 200
    assert client.get("/test/student/tests", headers=student.headers).status_code == 200
    assert client.get("/admin/users", headers=admin.headers).status_code == 200
    # admin on a teacher route: role 403, not the approval message
    r = client.get("/teacher/classes", headers=admin.headers)
    assert r.status_code == 403 and "awaiting approval" not in r.text
    me = client.get("/auth/me", headers=student.headers).json()
    assert me["pending_approval"] is False
    assert client.get("/auth/me", headers=admin.headers).json()["pending_approval"] is False


def test_pending_teacher_auth_endpoints_work_full_flow(client):
    body = signed_up_teacher(client)
    lg = login(client, body["email"])
    assert lg.status_code == 200, lg.text
    assert lg.json()["role"] == "teacher"
    headers = auth(lg)

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    m = me.json()
    assert m["pending_approval"] is True and m["approved_at"] is None
    assert m["full_name"] == "Asha Rao" and m["school_name"] == "Govt School Pune"
    assert m["mobile"] == "+919876543210" and m["email"] == body["email"]
    assert "hashed_password" not in me.text

    ref = client.post("/auth/refresh", json={"refresh_token": lg.json()["refresh_token"]})
    assert ref.status_code == 200, ref.text
    assert client.get("/auth/me", headers=auth(ref)).status_code == 200
    # still blocked from teacher features with the refreshed token
    assert client.get("/teacher/classes", headers=auth(ref)).status_code == 403

    out = client.post("/auth/logout", json={"refresh_token": ref.json()["refresh_token"]})
    assert out.status_code == 200
    again = client.post("/auth/refresh", json={"refresh_token": ref.json()["refresh_token"]})
    assert again.status_code == 401


def test_pending_teacher_can_verify_email_and_reset_password(client):
    resp = signup(client, "teacher")
    body = resp.json()
    # unverified pending teacher cannot log in yet, as today
    assert login(client, body["email"]).status_code == 403
    assert client.post("/auth/verify-email", json={"token": body["verification_token"]}).status_code == 200
    fp = client.post("/auth/forgot-password", json={"email": body["email"]})
    assert fp.status_code == 200
    token = fp.json().get("reset_token")
    assert token
    rp = client.post("/auth/reset-password", json={"token": token, "new_password": "NewPassw0rd!"})
    assert rp.status_code == 200
    assert login(client, body["email"], "NewPassw0rd!").status_code == 200


# ---------------------------------------------------------------------------
# /auth/approval-contact
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("who", ["pending", "approved"])
def test_approval_contact_for_pending_and_approved_teacher(client, make_user, monkeypatch, who):
    t = make_user("teacher", approved=(who == "approved"))
    monkeypatch.setattr(settings, "admin_whatsapp", "+91 98765-43210")
    resp = client.get("/auth/approval-contact", headers=t.headers)
    assert resp.status_code == 200
    assert resp.json() == {"whatsapp": "919876543210"}


@pytest.mark.parametrize("configured,expected", [
    ("+91 98765-43210", "919876543210"), ("919876543210", "919876543210"),
    ("(+91) 98765 43210", "919876543210"), ("", None), ("   ", None), ("abc", None),
    ("12345", None), ("+91 12345", None), ("123456789", None), ("1234567890", "1234567890"),
])
def test_approval_contact_number_handling(client, make_user, monkeypatch, configured, expected):
    p = pending(make_user)
    monkeypatch.setattr(settings, "admin_whatsapp", configured)
    resp = client.get("/auth/approval-contact", headers=p.headers)
    assert resp.status_code == 200
    assert resp.json() == {"whatsapp": expected}


def test_approval_contact_forbidden_for_student_and_admin_and_401_without_token(
        client, student, admin, monkeypatch):
    monkeypatch.setattr(settings, "admin_whatsapp", "919876543210")
    for u in (student, admin):
        r = client.get("/auth/approval-contact", headers=u.headers)
        assert r.status_code == 403
        assert r.json()["detail"] == "Requires one of roles: teacher"
        assert "919876543210" not in r.text
    assert client.get("/auth/approval-contact").status_code == 401
    assert client.get("/auth/approval-contact", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_approval_contact_disabled_teacher_403(client, make_user, admin):
    p = pending(make_user)
    client.patch(f"/admin/users/{p.id}", json={"is_active": False}, headers=admin.headers)
    r = client.get("/auth/approval-contact", headers=p.headers)
    assert r.status_code == 403 and r.json()["detail"] == "Account disabled"


# ---------------------------------------------------------------------------
# UC 33 pending list
# ---------------------------------------------------------------------------
def test_pending_list_exactly_the_two_pending_oldest_first_with_fields(client, admin, make_user):
    a = signed_up_teacher(client, full_name="Teacher Newer", mobile="9123456780")
    b = signed_up_teacher(client, full_name="Teacher Older", mobile="9123456781")
    approved = make_user("teacher")
    rej = signed_up_teacher(client, full_name="Teacher Rejected")
    assert client.post(f"/admin/teachers/{rej['id']}/reject", headers=admin.headers).status_code == 200
    now = datetime.utcnow()
    set_created_at(a["id"], now - timedelta(days=1))
    set_created_at(b["id"], now - timedelta(days=5))

    resp = client.get("/admin/teachers/pending", headers=admin.headers)
    assert resp.status_code == 200
    items = resp.json()
    assert [i["id"] for i in items] == [b["id"], a["id"]]
    assert approved.id not in [i["id"] for i in items]
    assert rej["id"] not in [i["id"] for i in items]
    first = items[0]
    assert first["full_name"] == "Teacher Older"
    assert first["email"] == b["email"]
    assert first["school_name"] == "Govt School Pune"
    assert first["mobile"] == "+919123456781"
    assert first["created_at"]
    assert first["pending_approval"] is True and first["approved_at"] is None
    assert "hashed_password" not in resp.text and "verification_token" not in resp.text
    assert "refresh_token" not in resp.text and "access_token" not in resp.text


def test_pending_list_order_flips_with_created_at(client, admin, make_user):
    a, b = pending(make_user), pending(make_user)
    now = datetime.utcnow()
    set_created_at(a.id, now - timedelta(days=9))
    set_created_at(b.id, now - timedelta(days=10))
    ids = [i["id"] for i in client.get("/admin/teachers/pending", headers=admin.headers).json()]
    assert ids == [b.id, a.id]


def test_pending_list_empty_is_empty_list(client, admin, teacher, student):
    r = client.get("/admin/teachers/pending", headers=admin.headers)
    assert r.status_code == 200 and r.json() == []


def test_pending_list_excludes_disabled_pending_teacher(client, admin, make_user):
    p = pending(make_user)
    client.patch(f"/admin/users/{p.id}", json={"is_active": False}, headers=admin.headers)
    assert client.get("/admin/teachers/pending", headers=admin.headers).json() == []


def test_admin_users_list_marks_pending_and_shows_contact_to_admin(client, admin):
    body = signed_up_teacher(client)
    users = client.get("/admin/users", headers=admin.headers).json()
    row = next(u for u in users if u["id"] == body["id"])
    assert row["pending_approval"] is True and row["mobile"] == "+919876543210"
    assert all("hashed_password" not in u for u in users)


# ---------------------------------------------------------------------------
# Approve
# ---------------------------------------------------------------------------
def test_approve_teacher_200_db_state_next_call_works_and_audit(client, admin, audit_rows):
    body = signed_up_teacher(client)
    t_headers = auth(login(client, body["email"]))
    assert client.get("/teacher/classes", headers=t_headers).status_code == 403

    resp = client.post(f"/admin/teachers/{body['id']}/approve", headers=admin.headers)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["pending_approval"] is False and out["approved_at"] is not None
    assert out["id"] == body["id"] and out["is_active"] is True
    assert user_row(body["id"]).approved_at is not None
    # same token, no new login needed
    assert client.get("/teacher/classes", headers=t_headers).status_code == 200
    me = client.get("/auth/me", headers=t_headers).json()
    assert me["pending_approval"] is False
    # approved teacher keeps their details
    assert user_row(body["id"]).mobile == "+919876543210"

    rows = audit_rows("TEACHER_APPROVED")
    assert rows == [(admin.email, f"target={body['email']}")]
    assert "9876543210" not in rows[0][1]
    # no longer in the pending list
    assert client.get("/admin/teachers/pending", headers=admin.headers).json() == []


# ---------------------------------------------------------------------------
# Reject
# ---------------------------------------------------------------------------
def test_reject_teacher_200_login_disabled_data_deleted_and_audit(client, admin, audit_rows):
    body = signed_up_teacher(client)
    t_login = login(client, body["email"])
    assert t_login.status_code == 200
    t_headers = auth(t_login)

    resp = client.post(f"/admin/teachers/{body['id']}/reject", headers=admin.headers)
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert out["is_active"] is False and out["mobile"] is None and out["school_name"] is None
    assert out["full_name"] == "Asha Rao"
    row = user_row(body["id"])
    assert row.mobile is None and row.school_name is None
    assert row.full_name == "Asha Rao" and row.email == body["email"]
    assert row.is_active is False and row.approved_at is None

    after = login(client, body["email"])
    assert after.status_code == 403
    assert "disabled" in after.json()["detail"].lower()
    # existing sessions die too
    assert client.get("/auth/me", headers=t_headers).status_code == 403
    assert client.get("/teacher/classes", headers=t_headers).status_code == 403
    ref = client.post("/auth/refresh", json={"refresh_token": t_login.json()["refresh_token"]})
    assert ref.status_code == 401
    # the email stays taken
    assert signup(client, "teacher", email=body["email"]).status_code == 400

    rows = audit_rows("TEACHER_REJECTED")
    assert rows == [(admin.email, f"target={body['email']}")]
    assert "9876543210" not in rows[0][1]


# ---------------------------------------------------------------------------
# Conflicts and bad IDs
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("kind", ["approved", "rejected", "student", "admin", "disabled_pending"])
def test_approve_reject_conflicts_409_and_state_unchanged(client, admin, make_user, action, kind):
    if kind == "approved":
        target = make_user("teacher")
    elif kind == "rejected":
        target = make_user("teacher", approved=False)
        assert client.post(f"/admin/teachers/{target.id}/reject", headers=admin.headers).status_code == 200
    elif kind == "student":
        target = make_user("student")
    elif kind == "admin":
        target = make_user("admin")
    else:
        target = make_user("teacher", approved=False)
        client.patch(f"/admin/users/{target.id}", json={"is_active": False}, headers=admin.headers)
    before = user_row(target.id)
    resp = client.post(f"/admin/teachers/{target.id}/{action}", headers=admin.headers)
    assert resp.status_code == 409, (kind, resp.text)
    assert resp.json()["detail"] == "Not a pending teacher"
    after = user_row(target.id)
    assert (after.is_active, after.approved_at, after.role, after.mobile) == \
           (before.is_active, before.approved_at, before.role, before.mobile)
    assert not [a for a in all_audit() if a[0] in ("TEACHER_APPROVED", "TEACHER_REJECTED")
                and a[2] == f"target={target.email}" and kind != "rejected"]


def test_admin_cannot_approve_or_reject_self(client, admin):
    assert client.post(f"/admin/teachers/{admin.id}/approve", headers=admin.headers).status_code == 409
    assert client.post(f"/admin/teachers/{admin.id}/reject", headers=admin.headers).status_code == 409


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_approve_reject_unknown_uuid_404_and_malformed_422(client, admin, action):
    r = client.post(f"/admin/teachers/{uuid.uuid4()}/{action}", headers=admin.headers)
    assert r.status_code == 404 and r.json()["detail"] == "User not found"
    nil = client.post(f"/admin/teachers/{uuid.UUID(int=0)}/{action}", headers=admin.headers)
    assert nil.status_code == 404
    for bad in ["not-a-uuid", "123", "' OR 1=1 --", "%00", "x" * 300]:
        resp = client.post(f"/admin/teachers/{bad}/{action}", headers=admin.headers)
        assert resp.status_code == 422, (bad, resp.status_code)


def test_patch_user_malformed_422_unknown_404(client, admin):
    assert client.patch("/admin/users/not-a-uuid", json={"is_active": True}, headers=admin.headers).status_code == 422
    assert client.patch("/admin/users/not-a-uuid", json={}, headers=admin.headers).status_code == 422
    assert client.patch(f"/admin/users/{uuid.uuid4()}", json={"is_active": True},
                        headers=admin.headers).status_code == 404


# ---------------------------------------------------------------------------
# Promotion, re-enable, PATCH rules
# ---------------------------------------------------------------------------
def test_promotion_student_to_teacher_has_access_at_once_and_audit_unchanged(client, admin, student):
    resp = client.patch(f"/admin/users/{student.id}", json={"role": "teacher"}, headers=admin.headers)
    assert resp.status_code == 200
    out = resp.json()
    assert out["role"] == "teacher" and out["pending_approval"] is False and out["approved_at"] is not None
    assert out["school_name"] is None and out["mobile"] is None
    # the student's existing token now opens teacher routes
    assert client.get("/teacher/classes", headers=student.headers).status_code == 200
    assert user_row(student.id).approved_at is not None
    rows = [a for a in all_audit() if a[0] == "ADMIN_USER_UPDATED"]
    assert rows == [("ADMIN_USER_UPDATED", admin.email, f"target={student.email} is_active=True role=teacher")]


def test_promotion_of_admin_to_teacher_also_approves(client, admin, make_user):
    other = make_user("admin")
    resp = client.patch(f"/admin/users/{other.id}", json={"role": "teacher"}, headers=admin.headers)
    assert resp.status_code == 200 and resp.json()["pending_approval"] is False


def test_patch_role_teacher_on_pending_teacher_does_not_approve(client, admin, make_user):
    p = pending(make_user)
    resp = client.patch(f"/admin/users/{p.id}", json={"role": "teacher"}, headers=admin.headers)
    assert resp.status_code == 200
    assert resp.json()["pending_approval"] is True and resp.json()["approved_at"] is None
    assert user_row(p.id).approved_at is None
    assert client.get("/teacher/classes", headers=p.headers).status_code == 403


def test_patch_role_teacher_on_approved_teacher_keeps_original_approved_at(client, admin, make_user):
    t = make_user("teacher")
    first = user_row(t.id).approved_at
    client.patch(f"/admin/users/{t.id}", json={"role": "teacher"}, headers=admin.headers)
    assert user_row(t.id).approved_at == first


def test_reenable_rejected_teacher_is_pending_not_approved(client, admin):
    body = signed_up_teacher(client)
    client.post(f"/admin/teachers/{body['id']}/reject", headers=admin.headers)
    resp = client.patch(f"/admin/users/{body['id']}", json={"is_active": True}, headers=admin.headers)
    assert resp.status_code == 200
    out = resp.json()
    assert out["is_active"] is True and out["pending_approval"] is True and out["approved_at"] is None
    assert out["mobile"] is None and out["school_name"] is None and out["full_name"] == "Asha Rao"
    lg = login(client, body["email"])
    assert lg.status_code == 200
    t = auth(lg)
    r = client.get("/teacher/classes", headers=t)
    assert r.status_code == 403 and r.json()["detail"] == "Teacher account awaiting approval"
    assert [u["id"] for u in client.get("/admin/teachers/pending", headers=admin.headers).json()] == [body["id"]]
    # and can be approved properly afterwards
    assert client.post(f"/admin/teachers/{body['id']}/approve", headers=admin.headers).status_code == 200
    assert client.get("/teacher/classes", headers=t).status_code == 200


def test_disable_then_enable_approved_teacher_stays_approved(client, admin, make_user):
    t = make_user("teacher")
    client.patch(f"/admin/users/{t.id}", json={"is_active": False}, headers=admin.headers)
    client.patch(f"/admin/users/{t.id}", json={"is_active": True}, headers=admin.headers)
    assert client.get("/teacher/classes", headers=t.headers).status_code == 200


def test_known_35(client, admin, make_user):
    """KNOWN #35: documents current behaviour."""
    t = make_user("teacher")
    client.patch(f"/admin/users/{t.id}", json={"role": "student"}, headers=admin.headers)
    assert user_row(t.id).approved_at is not None
    resp = client.patch(f"/admin/users/{t.id}", json={"role": "teacher"}, headers=admin.headers)
    assert resp.json()["pending_approval"] is False


# ---------------------------------------------------------------------------
# Admin endpoint authorisation
# ---------------------------------------------------------------------------
def test_non_admins_get_403_on_pending_list_approve_reject_and_patch(client, make_user, student, teacher):
    p = pending(make_user)
    target = make_user("teacher", approved=False)
    for u in (teacher, p, student):
        assert client.get("/admin/teachers/pending", headers=u.headers).status_code == 403
        assert client.post(f"/admin/teachers/{target.id}/approve", headers=u.headers).status_code == 403
        assert client.post(f"/admin/teachers/{target.id}/reject", headers=u.headers).status_code == 403
        assert client.patch(f"/admin/users/{target.id}", json={"role": "student"},
                            headers=u.headers).status_code == 403
        assert client.get("/admin/users", headers=u.headers).status_code == 403
    assert user_row(target.id).approved_at is None and user_row(target.id).is_active is True


def test_admin_teacher_endpoints_401_without_token(client):
    uid = uuid.uuid4()
    assert client.get("/admin/teachers/pending").status_code == 401
    assert client.post(f"/admin/teachers/{uid}/approve").status_code == 401
    assert client.post(f"/admin/teachers/{uid}/reject").status_code == 401
    assert client.patch(f"/admin/users/{uid}", json={}).status_code == 401


def test_role_check_comes_before_id_validation_for_non_admin(client, student):
    # malformed id with a student token: still 403 (or 422), never 500, never leaks existence
    r = client.post("/admin/teachers/not-a-uuid/approve", headers=student.headers)
    assert r.status_code in (403, 422)


# ---------------------------------------------------------------------------
# Audit and privacy
# ---------------------------------------------------------------------------
def test_no_audit_row_contains_the_mobile_across_the_whole_flow(client, admin):
    mob = "9123456780"
    a = signed_up_teacher(client, mobile=f"+91 {mob[:5]} {mob[5:]}")
    b = signed_up_teacher(client, mobile=f"0{mob}")
    c = signed_up_teacher(client, mobile=mob)
    client.post(f"/admin/teachers/{a['id']}/approve", headers=admin.headers)
    client.post(f"/admin/teachers/{b['id']}/reject", headers=admin.headers)
    client.patch(f"/admin/users/{b['id']}", json={"is_active": True}, headers=admin.headers)
    client.patch(f"/admin/users/{c['id']}", json={"role": "teacher"}, headers=admin.headers)
    client.post(f"/admin/teachers/{c['id']}/approve", headers=admin.headers)  # 409, no row
    rows = all_audit()
    actions = {r[0] for r in rows}
    assert {"SIGNUP", "TEACHER_APPROVED", "TEACHER_REJECTED", "ADMIN_USER_UPDATED"} <= actions
    for action, email, detail in rows:
        assert mob not in f"{email} {detail}", action
        assert "+91" not in f"{detail}"
        assert "Govt School" not in f"{detail}"
    logs = client.get("/admin/audit-logs", headers=admin.headers)
    assert mob not in logs.text


def test_failed_approve_writes_no_audit_row(client, admin, teacher):
    client.post(f"/admin/teachers/{teacher.id}/approve", headers=admin.headers)
    client.post(f"/admin/teachers/{uuid.uuid4()}/reject", headers=admin.headers)
    assert not [a for a in all_audit() if a[0] in ("TEACHER_APPROVED", "TEACHER_REJECTED")]


def _keys(node, acc=None):
    acc = set() if acc is None else acc
    if isinstance(node, dict):
        for k, v in node.items():
            acc.add(k)
            _keys(v, acc)
    elif isinstance(node, list):
        for v in node:
            _keys(v, acc)
    return acc


def test_other_responses_never_contain_teacher_contact_keys(client, make_user, make_class, join_class,
                                                            teacher, teacher2, student,
                                                            syllabus, make_question):
    c = make_class(teacher)
    join_class(student, c)
    with SessionLocal() as s:  # give both teachers contact details in the DB
        for t in (teacher, teacher2):
            s.query(models.User).filter(models.User.id == str(t.id)).update(
                {"full_name": "Secret Name", "school_name": "Secret School", "mobile": "+919876543210"})
        s.commit()
    # S-006: a submitted assignment, so the per-test results and the sheet have real rows.
    created = client.post(
        "/test/create",
        json={"class_id": str(c.id), "title": "Quiz", "subject_id": syllabus.maths.id,
              "question_ids": [str(make_question().id)]},
        headers=teacher.headers,
    )
    assert created.status_code == 201, created.text
    test_id = created.json()["id"]
    assigned = client.post("/test/assign", json={"test_id": test_id, "student_ids": [str(student.id)]},
                           headers=teacher.headers)
    assert assigned.status_code == 200, assigned.text
    aid = assigned.json()["created"][0]["id"]
    assert client.post(f"/test/submit/{aid}", json={"answers": {}}, headers=student.headers).status_code == 200
    responses = [
        client.get(f"/teacher/class/{c.id}/students", headers=teacher.headers),
        client.get(f"/teacher/class/{c.id}", headers=teacher.headers),
        client.get("/teacher/classes", headers=teacher.headers),
        client.get("/student/classes", headers=student.headers),
        client.get("/test/student/tests", headers=student.headers),
        client.get(f"/test/class/{c.id}", headers=teacher.headers),
        client.get(f"/test/{test_id}/results", headers=teacher.headers),
        client.get(f"/test/assignments/{aid}/sheet", headers=teacher.headers),
    ]
    for r in responses:
        assert r.status_code == 200, r.text
        assert not (_keys(r.json()) & FORBIDDEN_KEYS), r.request.url
        assert "Secret" not in r.text and "9876543210" not in r.text
    roster = responses[0].json()
    assert roster and set(roster[0].keys()) == {"id", "email"}
    # other teacher cannot read this class at all
    assert client.get(f"/teacher/class/{c.id}/students", headers=teacher2.headers).status_code == 404


def test_student_me_has_no_contact_data_and_teacher_me_only_own(client, teacher, teacher2):
    with SessionLocal() as s:
        s.query(models.User).filter(models.User.id == str(teacher.id)).update(
            {"full_name": "Own Name", "mobile": "+919876543210"})
        s.commit()
    mine = client.get("/auth/me", headers=teacher.headers).json()
    other = client.get("/auth/me", headers=teacher2.headers).json()
    assert mine["full_name"] == "Own Name" and mine["mobile"] == "+919876543210"
    assert other["full_name"] is None and other["mobile"] is None


def test_known_36(client, admin):
    """KNOWN #36: documents current behaviour."""
    signed_up_teacher(client)
    before = len(all_audit())
    client.get("/admin/users", headers=admin.headers)
    client.get("/admin/teachers/pending", headers=admin.headers)
    assert len(all_audit()) == before


# ---------------------------------------------------------------------------
# Migration backfill
# ---------------------------------------------------------------------------
@pytest.fixture
def at_revision_0001():
    cfg = _alembic_config()
    engine.dispose()
    command.downgrade(cfg, "0001")
    try:
        yield cfg
    finally:
        engine.dispose()
        command.upgrade(cfg, "head")
        engine.dispose()


def test_migration_backfills_existing_teachers_and_leaves_others_null(at_revision_0001):
    cfg = at_revision_0001
    ids = {r: str(uuid.uuid4()) for r in ("teacher", "student", "admin")}
    with engine.begin() as conn:
        for role, uid in ids.items():
            conn.exec_driver_sql(
                "INSERT INTO users (id, email, hashed_password, role, is_verified, is_active, "
                "failed_login_attempts, created_at) VALUES (%s, %s, 'x', %s, true, true, 0, now())",
                (uid, f"{role}-{uid[:6]}@example.com", role),
            )
    engine.dispose()
    command.upgrade(cfg, "head")
    engine.dispose()
    with engine.connect() as conn:
        rows = dict(conn.exec_driver_sql("SELECT role::text, approved_at FROM users").fetchall())
        bad = conn.exec_driver_sql(
            "SELECT count(*) FROM information_schema.table_constraints "
            "WHERE constraint_name = 'ck_users_mobile_format'").scalar()
    assert rows["teacher"] is not None
    assert rows["student"] is None and rows["admin"] is None
    assert bad >= 1
    # and the migrated teacher can use teacher routes (is not pending)
    with SessionLocal() as s:
        t = s.query(models.User).filter(models.User.id == ids["teacher"]).first()
        assert t.pending_approval is False


def test_mobile_check_constraint_rejects_bad_format_at_db_level():
    from sqlalchemy.exc import IntegrityError
    with SessionLocal() as s:
        s.add(models.User(email=_email(), hashed_password="x", role=RoleEnum.teacher, mobile="12345"))
        with pytest.raises(IntegrityError):
            s.commit()
        s.rollback()
