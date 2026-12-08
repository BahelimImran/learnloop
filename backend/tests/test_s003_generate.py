"""S-003: generate questions (UC 23). POST /questions/generate.

Named after the D-001 test plan; extra edge cases at the end.
"""
import uuid
from collections import Counter

import pytest

from app import models
from app.database import SessionLocal


def gen(client, user, room, syllabus, **extra):
    body = {
        "class_id": str(room.id),
        "subject_id": syllabus.maths.id,
        "chapter_id": syllabus.m1.id,
        "difficulty": "medium",
        "count": 10,
        **extra,
    }
    return client.post("/questions/generate", json=body, headers=user.headers)


def ids(resp):
    return [q["id"] for q in resp.json()["items"]]


def test_generate_returns_n_distinct(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question().id for _ in range(20)}
    make_question(chapter=syllabus.m2)  # other chapter: never returned
    resp = gen(client, teacher, room, syllabus)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"items", "requested", "returned", "used_count", "message"}
    got = ids(resp)
    assert len(got) == 10 and len(set(got)) == 10
    assert set(got) <= pool
    assert body["requested"] == 10 and body["returned"] == 10
    assert body["used_count"] == 0 and body["message"] is None


def test_generate_fewer_matches_message(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question().id for _ in range(4)}
    make_question(difficulty="hard")
    resp = gen(client, teacher, room, syllabus)
    body = resp.json()
    assert resp.status_code == 200
    assert set(ids(resp)) == pool
    assert body["returned"] == 4 and body["requested"] == 10
    assert body["message"].startswith("Only 4 questions match")


def test_generate_zero_matches(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    resp = gen(client, teacher, room, syllabus)
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == [] and body["returned"] == 0
    assert body["message"]


@pytest.mark.parametrize("count", [0, 51, -1, "ten", None])
def test_generate_count_bounds_422(client, teacher, syllabus, make_class, count):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, count=count).status_code == 422


@pytest.mark.parametrize("count", [1, 50])
def test_generate_count_boundaries_ok(client, teacher, syllabus, make_class, make_question, count):
    room = make_class(teacher)
    for _ in range(3):
        make_question()
    resp = gen(client, teacher, room, syllabus, count=count)
    assert resp.status_code == 200 and resp.json()["returned"] == min(count, 3)


def test_generate_other_teachers_class_404(client, teacher, teacher2, syllabus, make_class, make_question):
    make_question()
    room = make_class(teacher2)
    assert gen(client, teacher, room, syllabus).status_code == 404
    # unknown class too, and 404 wins over a syllabus 422
    ghost = type("R", (), {"id": uuid.uuid4()})
    assert gen(client, teacher, ghost, syllabus).status_code == 404
    assert gen(client, teacher, room, syllabus, chapter_id=999999).status_code == 404


def test_generate_replace_excludes_current_set(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    all_ids = [make_question().id for _ in range(6)]
    current = all_ids[:5]
    resp = gen(client, teacher, room, syllabus, count=1, exclude_ids=current)
    assert resp.status_code == 200
    assert ids(resp) == [all_ids[5]]
    assert resp.json()["message"] is None
    # nothing left to swap in
    resp = gen(client, teacher, room, syllabus, count=1, exclude_ids=all_ids)
    assert resp.json()["items"] == []
    assert resp.json()["message"] == "No more matching questions."


def test_generate_hard_only_hard(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    hard = {make_question(difficulty="hard").id for _ in range(5)}
    for d in ("easy", "medium", "easy", "medium"):
        make_question(difficulty=d)
    resp = gen(client, teacher, room, syllabus, difficulty="hard")
    assert set(ids(resp)) == hard
    assert {q["difficulty"] for q in resp.json()["items"]} == {"hard"}


def test_generate_subject_wrong_grade_422(client, teacher, syllabus, make_class):
    room = make_class(teacher, grade=6)
    resp = gen(client, teacher, room, syllabus, subject_id=syllabus.sci8.id, chapter_id=syllabus.c8.id)
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_generate_mixed_spread(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    for d in ("easy", "medium", "hard"):
        for _ in range(6):
            make_question(difficulty=d)
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=10)
    spread = Counter(q["difficulty"] for q in resp.json()["items"])
    assert sorted(spread.values()) == [3, 3, 4]


def test_generate_mixed_tops_up_short_bucket(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question(difficulty="hard")
    for d in ("easy", "medium"):
        for _ in range(6):
            make_question(difficulty=d)
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=10)
    spread = Counter(q["difficulty"] for q in resp.json()["items"])
    assert resp.json()["returned"] == 10
    assert spread["hard"] == 1 and sorted([spread["easy"], spread["medium"]]) == [4, 5]


# ---- extra edge cases ------------------------------------------------------
def test_generate_topics_filter(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    want = {make_question(topics=["m1a"]).id, make_question(topics=["m1a", "m1b"]).id}
    make_question(topics=["m1c"])
    resp = gen(client, teacher, room, syllabus, topic_ids=[syllabus.topic["m1a"]])
    assert set(ids(resp)) == want and len(ids(resp)) == 2


def test_generate_topic_from_other_chapter_and_chapter_from_other_subject_422(
    client, teacher, syllabus, make_class
):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, topic_ids=[syllabus.topic["m2a"]]).status_code == 422
    assert gen(client, teacher, room, syllabus, chapter_id=syllabus.s1.id).status_code == 422


def test_generate_visibility_own_shared_not_others_or_deleted(
    client, teacher, teacher2, syllabus, make_class, make_question
):
    room = make_class(teacher)
    shared = make_question()
    mine = make_question(owner=teacher)
    make_question(owner=teacher2)
    make_question(deleted=True)
    resp = gen(client, teacher, room, syllabus)
    assert set(ids(resp)) == {shared.id, mine.id}
    sources = {q["id"]: q["source"] for q in resp.json()["items"]}
    assert sources == {shared.id: "bank", mine.id: "mine"}


def test_generate_saves_nothing(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question()
    with SessionLocal() as s:
        before = (s.query(models.Test).count(), s.query(models.AuditLog).count())
    assert gen(client, teacher, room, syllabus).status_code == 200
    with SessionLocal() as s:
        after = (s.query(models.Test).count(), s.query(models.AuditLog).count())
    assert before == after


def test_generate_bad_inputs_422_not_500(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, difficulty="extreme").status_code == 422
    assert gen(client, teacher, room, syllabus, exclude_ids=["nope"]).status_code == 422
    too_many = [str(uuid.uuid4()) for _ in range(51)]
    assert gen(client, teacher, room, syllabus, exclude_ids=too_many).status_code == 422
    resp = client.post("/questions/generate", headers=teacher.headers, json={
        "class_id": "not-a-uuid", "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
        "difficulty": "easy", "count": 5})
    assert resp.status_code == 422
    assert gen(client, teacher, room, syllabus, subject_id=99999999999).status_code == 422


def test_generate_student_admin_403_and_no_token_401(client, teacher, student, admin, syllabus, make_class):
    room = make_class(teacher)
    assert gen(client, student, room, syllabus).status_code == 403
    assert gen(client, admin, room, syllabus).status_code == 403
    resp = client.post("/questions/generate", json={
        "class_id": str(room.id), "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
        "difficulty": "easy", "count": 5})
    assert resp.status_code == 401
