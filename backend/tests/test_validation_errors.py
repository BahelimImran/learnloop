"""422 responses never send the submitted values back (KNOWN_ISSUES #37)."""
import uuid

SECRET = "Sup3rSecretPass!"


def _signup(client, role, **extra):
    return client.post(
        "/auth/signup",
        json={"email": f"{role}-{uuid.uuid4().hex[:6]}@example.com", "password": SECRET,
              "role": role, **extra},
    )


def _assert_clean_422(resp):
    assert resp.status_code == 422
    assert SECRET not in resp.text
    detail = resp.json()["detail"]
    assert isinstance(detail, list) and detail
    for err in detail:
        assert "input" not in err
        assert {"type", "loc", "msg"} <= err.keys()


def test_teacher_missing_fields_422_has_no_password(client):
    _assert_clean_422(_signup(client, "teacher"))


def test_student_with_teacher_field_422_has_no_password(client):
    _assert_clean_422(_signup(client, "student", mobile="9876543210"))


def test_field_error_still_names_the_field(client):
    resp = _signup(client, "teacher", full_name="Asha Rao", school_name="DPS", mobile="12345")
    _assert_clean_422(resp)
    assert any("mobile" in str(e["loc"]) or "mobile" in e["msg"].lower() for e in resp.json()["detail"])
