"""Smoke tests: the app starts, and login + /auth/me work for every role."""
import pytest


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.parametrize("role", ["teacher", "student", "admin"])
def test_login_and_me_for_each_role(client, make_user, role):
    user = make_user(role)
    resp = client.get("/auth/me", headers=user.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["role"] == role
    assert body["email"] == user.email
    assert "hashed_password" not in resp.text


def test_me_without_token_401(client):
    assert client.get("/auth/me").status_code == 401
