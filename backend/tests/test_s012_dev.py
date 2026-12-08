"""S-012 dev sanity checks (backend-dev). The full suite is QA's test_s012_*.py."""
import uuid

import pytest

from app import models
from app.config import settings
from app.database import SessionLocal

TEACHER_FIELDS = {"full_name": "Asha Rao", "school_name": "Govt School Pune", "mobile": "98765 43210"}


def _signup(client, role, **extra):
    return client.post(
        "/auth/signup",
        json={"email": f"{role}-{uuid.uuid4().hex[:6]}@example.com", "password": "Password123",
              "role": role, **extra},
    )


def _user_count():
    with SessionLocal() as s:
        return s.query(models.User).count()


# --- Use case 1: signup -----------------------------------------------------
@pytest.mark.parametrize("raw", ["98765 43210", "+91-98765-43210", "09876543210", "+919876543210"])
def test_teacher_signup_pending_and_mobile_normalised(client, audit_rows, raw):
    resp = _signup(client, "teacher", **{**TEACHER_FIELDS, "mobile": raw})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["mobile"] == "+919876543210"
    assert body["pending_approval"] is True
    assert body["approved_at"] is None
    assert body["full_name"] == "Asha Rao"
    rows = audit_rows("SIGNUP")
    assert rows and all(detail == "role=teacher" for _, detail in rows)


@pytest.mark.parametrize("missing", ["full_name", "school_name", "mobile"])
def test_teacher_signup_missing_field_422(client, missing):
    fields = {k: v for k, v in TEACHER_FIELDS.items() if k != missing}
    resp = _signup(client, "teacher", **fields)
    assert resp.status_code == 422
    assert f"{missing} is required for teachers" in resp.text


@pytest.mark.parametrize("bad", ["12345 67890", "98765", "+447911123456", "919876543210", "९८७६५४३२१०"])
def test_teacher_signup_bad_mobile_422(client, bad):
    resp = _signup(client, "teacher", **{**TEACHER_FIELDS, "mobile": bad})
    assert resp.status_code == 422
    assert "Enter a 10-digit Indian mobile number" in resp.text


@pytest.mark.parametrize("extra", [{"mobile": "9876543210"}, {"mobile": ""}, {"full_name": ""},
                                   {"school_name": "Some School"}])
def test_student_signup_with_teacher_fields_422(client, extra):
    before = _user_count()
    resp = _signup(client, "student", **extra)
    assert resp.status_code == 422
    assert _user_count() == before


def test_student_signup_unchanged(client):
    resp = _signup(client, "student")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["pending_approval"] is False
    assert body["mobile"] is None


# --- Use case 6: pending teacher blocked --------------------------------------
def test_pending_teacher_blocked_but_me_works(client, make_user):
    pending = make_user("teacher", approved=False)
    resp = client.get("/teacher/classes", headers=pending.headers)
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Teacher account awaiting approval"
    me = client.get("/auth/me", headers=pending.headers)
    assert me.status_code == 200
    assert me.json()["pending_approval"] is True


def test_approved_teacher_not_blocked(client, teacher):
    assert client.get("/teacher/classes", headers=teacher.headers).status_code == 200


def test_approval_contact(client, make_user, student, monkeypatch):
    pending = make_user("teacher", approved=False)
    monkeypatch.setattr(settings, "admin_whatsapp", "+91 98765-43210")
    resp = client.get("/auth/approval-contact", headers=pending.headers)
    assert resp.status_code == 200
    assert resp.json() == {"whatsapp": "919876543210"}
    monkeypatch.setattr(settings, "admin_whatsapp", "")
    assert client.get("/auth/approval-contact", headers=pending.headers).json() == {"whatsapp": None}
    assert client.get("/auth/approval-contact", headers=student.headers).status_code == 403


# --- Use case 33: approve / reject ---------------------------------------------
def test_pending_list_approve(client, make_user, admin, teacher, audit_rows):
    pending = make_user("teacher", approved=False)
    listed = client.get("/admin/teachers/pending", headers=admin.headers)
    assert listed.status_code == 200
    assert [u["id"] for u in listed.json()] == [pending.id]

    resp = client.post(f"/admin/teachers/{pending.id}/approve", headers=admin.headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["pending_approval"] is False
    assert client.get("/teacher/classes", headers=pending.headers).status_code == 200
    assert audit_rows("TEACHER_APPROVED") == [(admin.email, f"target={pending.email}")]

    again = client.post(f"/admin/teachers/{pending.id}/approve", headers=admin.headers)
    assert again.status_code == 409
    assert client.post(f"/admin/teachers/{teacher.id}/reject", headers=admin.headers).status_code == 409


def test_reject_then_reenable_is_pending(client, admin, audit_rows):
    signup = _signup(client, "teacher", **TEACHER_FIELDS).json()
    resp = client.post(f"/admin/teachers/{signup['id']}/reject", headers=admin.headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_active"] is False
    assert body["mobile"] is None and body["school_name"] is None
    assert body["full_name"] == "Asha Rao"
    assert audit_rows("TEACHER_REJECTED") == [(admin.email, f"target={signup['email']}")]
    assert client.post(f"/admin/teachers/{signup['id']}/reject", headers=admin.headers).status_code == 409

    patched = client.patch(f"/admin/users/{signup['id']}", json={"is_active": True}, headers=admin.headers)
    assert patched.status_code == 200
    assert patched.json()["pending_approval"] is True


def test_promotion_counts_as_approval(client, admin, student):
    resp = client.patch(f"/admin/users/{student.id}", json={"role": "teacher"}, headers=admin.headers)
    assert resp.status_code == 200
    assert resp.json()["pending_approval"] is False
    assert resp.json()["approved_at"] is not None


def test_admin_teacher_endpoints_errors(client, admin, teacher, student):
    unknown = uuid.uuid4()
    assert client.post(f"/admin/teachers/{unknown}/approve", headers=admin.headers).status_code == 404
    assert client.post("/admin/teachers/not-a-uuid/approve", headers=admin.headers).status_code == 422
    assert client.patch("/admin/users/not-a-uuid", json={}, headers=admin.headers).status_code == 422
    assert client.post(f"/admin/teachers/{student.id}/approve", headers=admin.headers).status_code == 409
    for user in (teacher, student):
        assert client.get("/admin/teachers/pending", headers=user.headers).status_code == 403
        assert client.post(f"/admin/teachers/{unknown}/reject", headers=user.headers).status_code == 403
