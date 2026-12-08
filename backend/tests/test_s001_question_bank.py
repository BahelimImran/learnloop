"""S-001: classroom grade (UC 13 changed) + browse the question bank (UC 21).

Each test is named after the acceptance criterion or error flow it checks.
"""
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app import models
from app.database import SessionLocal
from app.main import app

QUESTION_FIELDS = {
    "id", "type", "grade", "subject_id", "subject_name", "chapter_id", "chapter_name", "topics",
    "difficulty", "text", "options", "correct_key", "explanation", "source", "usage",
}


def count_classes():
    with SessionLocal() as s:
        return s.query(models.ClassRoom).count()


def browse(client, user, subject, chapter, **extra):
    params = {"subject_id": subject.id, "chapter_id": chapter.id, **extra}
    return client.get("/questions", params=params, headers=user.headers)


def ids(resp):
    return [q["id"] for q in resp.json()["items"]]


# ===========================================================================
# UC 13: create class with a grade
# ===========================================================================
def test_create_class_with_grade_shows_grade(client, teacher):
    resp = client.post("/teacher/class", json={"name": "8-A", "grade": 8}, headers=teacher.headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert set(body) == {"id", "name", "grade", "join_code", "teacher_id", "created_at"}
    assert body["name"] == "8-A" and body["grade"] == 8
    assert body["teacher_id"] == teacher.id
    assert len(body["join_code"]) == 6
    assert "hashed_password" not in resp.text

    listing = client.get("/teacher/classes", headers=teacher.headers).json()
    assert [(c["name"], c["grade"]) for c in listing] == [("8-A", 8)]

    one = client.get(f"/teacher/class/{body['id']}", headers=teacher.headers)
    assert one.status_code == 200
    assert one.json()["grade"] == 8 and one.json()["name"] == "8-A"


def test_create_class_trims_name(client, teacher):
    resp = client.post("/teacher/class", json={"name": "  8-B  ", "grade": 8}, headers=teacher.headers)
    assert resp.status_code == 201
    assert resp.json()["name"] == "8-B"


def test_student_class_list_shows_grade(client, teacher, student, make_class, join_class):
    room = make_class(teacher, grade=9, name="9-C")
    join_class(student, room)
    resp = client.get("/student/classes", headers=student.headers)
    assert resp.status_code == 200
    assert [(c["name"], c["grade"]) for c in resp.json()] == [("9-C", 9)]


def test_create_class_without_grade_422(client, teacher):
    resp = client.post("/teacher/class", json={"name": "8-A"}, headers=teacher.headers)
    assert resp.status_code == 422
    assert count_classes() == 0


@pytest.mark.parametrize("grade", [0, 13, -1, "abc", None, 8.5])
def test_create_class_grade_out_of_range_422(client, teacher, grade):
    resp = client.post("/teacher/class", json={"name": "X", "grade": grade}, headers=teacher.headers)
    assert resp.status_code == 422
    assert count_classes() == 0


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, None])
def test_create_class_bad_name_422(client, teacher, name):
    resp = client.post("/teacher/class", json={"name": name, "grade": 8}, headers=teacher.headers)
    assert resp.status_code == 422
    assert count_classes() == 0


def test_create_class_name_100_chars_ok(client, teacher):
    resp = client.post("/teacher/class", json={"name": "x" * 100, "grade": 1}, headers=teacher.headers)
    assert resp.status_code == 201


@pytest.mark.parametrize("grade", [1, 12])
def test_create_class_grade_boundaries_ok(client, teacher, grade):
    resp = client.post("/teacher/class", json={"name": "B", "grade": grade}, headers=teacher.headers)
    assert resp.status_code == 201 and resp.json()["grade"] == grade


def test_create_class_no_token_401(client):
    assert client.post("/teacher/class", json={"name": "A", "grade": 8}).status_code == 401


def test_create_class_student_and_admin_403(client, student, admin):
    for user in (student, admin):
        resp = client.post("/teacher/class", json={"name": "A", "grade": 8}, headers=user.headers)
        assert resp.status_code == 403
    assert count_classes() == 0


def test_class_create_audit_detail(client, teacher, audit_rows):
    client.post("/teacher/class", json={"name": "8-A", "grade": 8}, headers=teacher.headers)
    assert audit_rows("CLASS_CREATED") == [(teacher.email, "name=8-A grade=8")]


def test_failed_class_create_writes_no_audit(client, teacher, audit_rows):
    client.post("/teacher/class", json={"name": "8-A", "grade": 13}, headers=teacher.headers)
    assert audit_rows("CLASS_CREATED") == []


def test_db_rejects_grade_out_of_range():
    """The CHECK constraint from the migration backs up the API validation."""
    with SessionLocal() as s:
        teacher = models.User(email="t@example.com", hashed_password="x", role=models.RoleEnum.teacher)
        s.add(teacher)
        s.flush()
        s.add(models.ClassRoom(name="bad", grade=13, teacher_id=teacher.id, join_code="ABC123"))
        with pytest.raises(IntegrityError):
            s.flush()
        s.rollback()


# ---- GET /teacher/class/{id} ----------------------------------------------
def test_get_class_other_teacher_404(client, teacher, teacher2, make_class):
    room = make_class(teacher)
    resp = client.get(f"/teacher/class/{room.id}", headers=teacher2.headers)
    assert resp.status_code == 404


def test_get_class_unknown_id_404(client, teacher):
    assert client.get(f"/teacher/class/{uuid.uuid4()}", headers=teacher.headers).status_code == 404


def test_get_class_malformed_id_422(client, teacher):
    assert client.get("/teacher/class/not-a-uuid", headers=teacher.headers).status_code == 422


def test_get_class_student_403(client, teacher, student, make_class, join_class):
    room = make_class(teacher)
    join_class(student, room)
    assert client.get(f"/teacher/class/{room.id}", headers=student.headers).status_code == 403


def test_get_class_no_token_401(client, teacher, make_class):
    room = make_class(teacher)
    assert client.get(f"/teacher/class/{room.id}").status_code == 401


def test_class_students_roster_shape_and_owner(client, teacher, student, make_class, join_class):
    room = make_class(teacher)
    join_class(student, room)
    resp = client.get(f"/teacher/class/{room.id}/students", headers=teacher.headers)
    assert resp.status_code == 200
    assert resp.json() == [{"id": student.id, "email": student.email}]
    assert "hashed_password" not in resp.text


def test_class_students_other_teacher_404(client, teacher, teacher2, student, make_class, join_class):
    room = make_class(teacher)
    join_class(student, room)
    assert client.get(f"/teacher/class/{room.id}/students", headers=teacher2.headers).status_code == 404


def test_class_students_malformed_id_422(client, teacher):
    assert client.get("/teacher/class/xyz/students", headers=teacher.headers).status_code == 422


def test_grade_not_changeable(client, teacher, make_class):
    # No route that can edit a class exists.
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        if path.startswith("/teacher/class"):
            assert not (methods & {"PUT", "PATCH", "DELETE"}), (path, methods)
    room = make_class(teacher, grade=6)
    for method in ("put", "patch"):
        resp = getattr(client, method)(
            f"/teacher/class/{room.id}", json={"grade": 7}, headers=teacher.headers
        )
        assert resp.status_code in (404, 405)
    assert client.get(f"/teacher/class/{room.id}", headers=teacher.headers).json()["grade"] == 6


# ===========================================================================
# UC 21: syllabus
# ===========================================================================
def test_syllabus_returns_subjects_chapters_topics_in_order(client, teacher, syllabus):
    resp = client.get("/syllabus/6", headers=teacher.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"grade", "subjects"}
    assert body["grade"] == 6
    assert [s["name"] for s in body["subjects"]] == ["Test Maths", "Test Science"]  # sort_order
    maths = body["subjects"][0]
    assert set(maths) == {"id", "name", "chapters"}
    assert [c["number"] for c in maths["chapters"]] == [1, 2]
    assert set(maths["chapters"][0]) == {"id", "number", "name", "topics"}
    assert [t["name"] for t in maths["chapters"][0]["topics"]] == ["M1 Alpha", "M1 Beta", "M1 Gamma"]
    assert set(maths["chapters"][0]["topics"][0]) == {"id", "name"}
    assert maths["chapters"][1]["topics"][0]["id"] == syllabus.topic["m2a"]
    science = body["subjects"][1]
    assert [c["name"] for c in science["chapters"]] == ["S-One"]


def test_syllabus_chapter_without_topics_has_empty_list(client, teacher, syllabus):
    body = client.get("/syllabus/8", headers=teacher.headers).json()
    assert body["subjects"][0]["chapters"][0]["topics"] == []


def test_syllabus_only_that_grade(client, teacher, syllabus):
    body = client.get("/syllabus/8", headers=teacher.headers).json()
    assert [s["name"] for s in body["subjects"]] == ["Test Science 8"]


def test_syllabus_grade_without_data_returns_empty(client, teacher, syllabus):
    resp = client.get("/syllabus/3", headers=teacher.headers)
    assert resp.status_code == 200
    assert resp.json() == {"grade": 3, "subjects": []}


@pytest.mark.parametrize("grade", [0, 13, -1, "abc"])
def test_syllabus_grade_out_of_range_422(client, teacher, grade):
    assert client.get(f"/syllabus/{grade}", headers=teacher.headers).status_code == 422


def test_syllabus_student_and_admin_403(client, student, admin):
    assert client.get("/syllabus/6", headers=student.headers).status_code == 403
    assert client.get("/syllabus/6", headers=admin.headers).status_code == 403


def test_syllabus_no_token_401(client):
    assert client.get("/syllabus/6").status_code == 401


# ===========================================================================
# UC 21: browse questions
# ===========================================================================
def test_browse_filters_by_chapter(client, teacher, syllabus, make_question):
    a = make_question(chapter=syllabus.m1)
    b = make_question(chapter=syllabus.m1)
    make_question(chapter=syllabus.m2)
    make_question(chapter=syllabus.s1)
    resp = browse(client, teacher, syllabus.maths, syllabus.m1)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"items", "total"}
    assert body["total"] == 2
    assert sorted(ids(resp)) == sorted([a.id, b.id])
    assert {q["chapter_id"] for q in body["items"]} == {syllabus.m1.id}
    assert {q["subject_id"] for q in body["items"]} == {syllabus.maths.id}


def test_browse_other_grade_chapter_not_mixed(client, teacher, syllabus, make_question):
    make_question(chapter=syllabus.c8)
    resp = browse(client, teacher, syllabus.maths, syllabus.m1)
    assert resp.json() == {"items": [], "total": 0}


def test_browse_chapter_with_no_questions_returns_empty(client, teacher, syllabus):
    # e.g. Class 8 chapters: names only, no questions
    resp = browse(client, teacher, syllabus.sci8, syllabus.c8)
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": 0}


def test_browse_topics_or_filter(client, teacher, syllabus, make_question):
    qa = make_question(topics=["m1a"])
    qb = make_question(topics=["m1b"])
    both = make_question(topics=["m1a", "m1b"])
    make_question(topics=["m1c"])
    make_question(topics=[])
    resp = browse(client, teacher, syllabus.maths, syllabus.m1,
                  topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]])
    assert resp.status_code == 200
    got = ids(resp)
    assert sorted(got) == sorted([qa.id, qb.id, both.id])
    assert len(got) == len(set(got)), "a question tagged with both topics must appear once"
    assert resp.json()["total"] == 3


def test_browse_single_topic_filter(client, teacher, syllabus, make_question):
    qa = make_question(topics=["m1a"])
    make_question(topics=["m1b"])
    resp = browse(client, teacher, syllabus.maths, syllabus.m1, topic_ids=[syllabus.topic["m1a"]])
    assert ids(resp) == [qa.id]


def test_browse_difficulty_filter(client, teacher, syllabus, make_question):
    hard = make_question(difficulty="hard")
    make_question(difficulty="easy")
    make_question(difficulty="medium")
    resp = browse(client, teacher, syllabus.maths, syllabus.m1, difficulty="hard")
    assert ids(resp) == [hard.id]
    assert resp.json()["items"][0]["difficulty"] == "hard"
    assert resp.json()["total"] == 1


def test_browse_difficulty_combined_with_topic(client, teacher, syllabus, make_question):
    target = make_question(topics=["m1a"], difficulty="hard")
    make_question(topics=["m1a"], difficulty="easy")
    make_question(topics=["m1b"], difficulty="hard")
    resp = browse(client, teacher, syllabus.maths, syllabus.m1,
                  topic_ids=[syllabus.topic["m1a"]], difficulty="hard")
    assert ids(resp) == [target.id]


def test_browse_invalid_difficulty_422(client, teacher, syllabus):
    assert browse(client, teacher, syllabus.maths, syllabus.m1, difficulty="extreme").status_code == 422


def test_browse_hides_other_teachers_private(client, teacher, teacher2, syllabus, make_question):
    shared = make_question()
    theirs = make_question(owner=teacher2)
    mine = make_question(owner=teacher)

    t1 = browse(client, teacher, syllabus.maths, syllabus.m1)
    assert sorted(ids(t1)) == sorted([shared.id, mine.id])
    assert theirs.id not in ids(t1)
    assert t1.json()["total"] == 2
    sources = {q["id"]: q["source"] for q in t1.json()["items"]}
    assert sources[mine.id] == "mine"
    assert sources[shared.id] == "bank"

    t2 = browse(client, teacher2, syllabus.maths, syllabus.m1)
    assert sorted(ids(t2)) == sorted([shared.id, theirs.id])
    assert {q["id"]: q["source"] for q in t2.json()["items"]}[theirs.id] == "mine"


def test_browse_hides_soft_deleted(client, teacher, syllabus, make_question):
    live = make_question()
    make_question(deleted=True)
    make_question(owner=teacher, deleted=True)
    resp = browse(client, teacher, syllabus.maths, syllabus.m1)
    assert ids(resp) == [live.id]
    assert resp.json()["total"] == 1


def test_browse_student_403(client, student, syllabus):
    assert browse(client, student, syllabus.maths, syllabus.m1).status_code == 403


def test_browse_admin_403(client, admin, syllabus):
    assert browse(client, admin, syllabus.maths, syllabus.m1).status_code == 403


def test_browse_student_403_even_for_mine_and_bad_ids(client, student):
    assert client.get("/questions", params={"mine": "true"}, headers=student.headers).status_code == 403
    assert client.get("/questions", headers=student.headers).status_code == 403


def test_browse_no_token_401(client, syllabus):
    resp = client.get("/questions", params={"subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id})
    assert resp.status_code == 401


def test_browse_unknown_chapter_422(client, teacher, syllabus):
    resp = client.get("/questions", params={"subject_id": syllabus.maths.id, "chapter_id": 999999},
                      headers=teacher.headers)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert isinstance(detail, str) and detail.strip()


def test_browse_unknown_subject_422(client, teacher, syllabus):
    resp = client.get("/questions", params={"subject_id": 999999, "chapter_id": syllabus.m1.id},
                      headers=teacher.headers)
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_browse_chapter_from_other_subject_422(client, teacher, syllabus):
    resp = browse(client, teacher, syllabus.maths, syllabus.s1)
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_browse_topic_from_other_chapter_422(client, teacher, syllabus):
    resp = browse(client, teacher, syllabus.maths, syllabus.m1, topic_ids=[syllabus.topic["m2a"]])
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_browse_one_bad_topic_among_good_422(client, teacher, syllabus):
    resp = browse(client, teacher, syllabus.maths, syllabus.m1,
                  topic_ids=[syllabus.topic["m1a"], 999999])
    assert resp.status_code == 422


def test_browse_missing_filters_422(client, teacher, syllabus):
    assert client.get("/questions", headers=teacher.headers).status_code == 422
    r = client.get("/questions", params={"subject_id": syllabus.maths.id}, headers=teacher.headers)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    r = client.get("/questions", params={"chapter_id": syllabus.m1.id}, headers=teacher.headers)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_browse_malformed_id_422_not_500(client, teacher, syllabus):
    assert browse(client, teacher, syllabus.maths, syllabus.m1, class_id="not-a-uuid").status_code == 422
    r = client.get("/questions", params={"subject_id": "abc", "chapter_id": syllabus.m1.id},
                   headers=teacher.headers)
    assert r.status_code == 422
    r = client.get("/questions", params={"subject_id": syllabus.maths.id, "chapter_id": "x"},
                   headers=teacher.headers)
    assert r.status_code == 422
    assert browse(client, teacher, syllabus.maths, syllabus.m1, topic_ids=["abc"]).status_code == 422


@pytest.mark.parametrize("param", ["subject_id", "chapter_id", "topic_ids"])
def test_browse_integer_overflow_id_is_4xx_not_500(client, teacher, syllabus, param):
    """An ID larger than a Postgres INTEGER must not become a DataError 500."""
    params = {"subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id}
    params[param] = 99999999999
    resp = client.get("/questions", params=params, headers=teacher.headers)
    assert 400 <= resp.status_code < 500, resp.status_code


def test_browse_class_id_other_teacher_404(client, teacher, teacher2, syllabus, make_class):
    room = make_class(teacher2)
    resp = browse(client, teacher, syllabus.maths, syllabus.m1, class_id=room.id)
    assert resp.status_code == 404


def test_browse_class_id_unknown_404(client, teacher, syllabus):
    assert browse(client, teacher, syllabus.maths, syllabus.m1, class_id=str(uuid.uuid4())).status_code == 404


def test_browse_class_id_own_class_ok(client, teacher, syllabus, make_class, make_question):
    q = make_question()
    room = make_class(teacher)
    resp = browse(client, teacher, syllabus.maths, syllabus.m1, class_id=room.id)
    assert resp.status_code == 200 and ids(resp) == [q.id]


def test_browse_mine_lists_only_own(client, teacher, teacher2, syllabus, make_question):
    mine1 = make_question(owner=teacher, chapter=syllabus.m1)
    mine2 = make_question(owner=teacher, chapter=syllabus.s1)
    make_question()  # shared
    make_question(owner=teacher2)
    make_question(owner=teacher, deleted=True)
    resp = client.get("/questions", params={"mine": "true"}, headers=teacher.headers)
    assert resp.status_code == 200
    assert sorted(ids(resp)) == sorted([mine1.id, mine2.id])
    assert {q["source"] for q in resp.json()["items"]} == {"mine"}
    assert resp.json()["total"] == 2


def test_browse_mine_with_filters(client, teacher, syllabus, make_question):
    keep = make_question(owner=teacher, chapter=syllabus.m1, topics=["m1a"], difficulty="hard")
    make_question(owner=teacher, chapter=syllabus.m1, topics=["m1b"], difficulty="hard")
    make_question(owner=teacher, chapter=syllabus.m2)
    # subject only
    r = client.get("/questions", params={"mine": "true", "subject_id": syllabus.science.id},
                   headers=teacher.headers)
    assert r.status_code == 200 and r.json()["total"] == 0
    # chapter + topic + difficulty
    r = client.get("/questions", params={
        "mine": "true", "chapter_id": syllabus.m1.id, "topic_ids": [syllabus.topic["m1a"]],
        "difficulty": "hard"}, headers=teacher.headers)
    assert ids(r) == [keep.id]


def test_browse_mine_topics_without_chapter_422(client, teacher, syllabus):
    resp = client.get("/questions", params={"mine": "true", "topic_ids": [syllabus.topic["m1a"]]},
                      headers=teacher.headers)
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_browse_mine_chapter_from_other_subject_422(client, teacher, syllabus):
    resp = client.get("/questions", params={
        "mine": "true", "subject_id": syllabus.maths.id, "chapter_id": syllabus.s1.id},
        headers=teacher.headers)
    assert resp.status_code == 422


def test_browse_mine_unknown_chapter_422(client, teacher):
    resp = client.get("/questions", params={"mine": "true", "chapter_id": 999999}, headers=teacher.headers)
    assert resp.status_code == 422


def test_browse_pagination(client, teacher, syllabus, make_question):
    created = [make_question().id for _ in range(5)]
    seen = []
    for offset, expected in [(0, 2), (2, 2), (4, 1), (6, 0)]:
        resp = browse(client, teacher, syllabus.maths, syllabus.m1, limit=2, offset=offset)
        assert resp.status_code == 200
        assert resp.json()["total"] == 5
        assert len(resp.json()["items"]) == expected
        seen += ids(resp)
    assert sorted(seen) == sorted(created)
    assert len(seen) == len(set(seen))
    # default limit returns everything here; same order as the pages
    assert ids(browse(client, teacher, syllabus.maths, syllabus.m1)) == seen


@pytest.mark.parametrize("limit", [0, 101, -1])
def test_browse_pagination_bad_limit_422(client, teacher, syllabus, limit):
    assert browse(client, teacher, syllabus.maths, syllabus.m1, limit=limit).status_code == 422


def test_browse_pagination_limit_100_ok_and_negative_offset_422(client, teacher, syllabus):
    assert browse(client, teacher, syllabus.maths, syllabus.m1, limit=100).status_code == 200
    assert browse(client, teacher, syllabus.maths, syllabus.m1, offset=-1).status_code == 422


def test_browse_item_shape(client, teacher, syllabus, make_question):
    make_question(owner=teacher, topics=["m1a", "m1b"], difficulty="easy", correct="C")
    make_question(topics=["m1c"], difficulty="hard", correct="A")
    resp = browse(client, teacher, syllabus.maths, syllabus.m1)
    items = resp.json()["items"]
    assert len(items) == 2
    for q in items:
        assert set(q) == QUESTION_FIELDS
        assert q["type"] == "mcq"
        assert len(q["options"]) == 4
        assert [o["key"] for o in q["options"]] == ["A", "B", "C", "D"]
        assert all(set(o) == {"key", "text"} and o["text"] for o in q["options"])
        assert q["correct_key"] in "ABCD" and len(q["correct_key"]) == 1
        assert isinstance(q["explanation"], str) and q["explanation"].strip()
        assert q["usage"] is None
        assert q["difficulty"] in ("easy", "medium", "hard")
        assert q["source"] in ("bank", "mine")
        assert q["subject_name"] == "Test Maths" and q["chapter_name"] == "M-One"
        assert all(set(t) == {"id", "name"} for t in q["topics"])
    mine = next(q for q in items if q["source"] == "mine")
    assert mine["correct_key"] == "C"
    assert [t["name"] for t in mine["topics"]] == ["M1 Alpha", "M1 Beta"]
    assert "hashed_password" not in resp.text


# ===========================================================================
# KNOWN_ISSUES #1 regression + temporary #18 check
# ===========================================================================
def test_list_tests_other_teacher_404(client, teacher, teacher2, make_class):
    room = make_class(teacher)
    assert client.get(f"/test/class/{room.id}", headers=teacher2.headers).status_code == 404
    own = client.get(f"/test/class/{room.id}", headers=teacher.headers)
    assert own.status_code == 200 and own.json() == []


def test_list_tests_malformed_id_422_and_student_403(client, teacher, student, make_class):
    assert client.get("/test/class/nope", headers=teacher.headers).status_code == 422
    room = make_class(teacher)
    assert client.get(f"/test/class/{room.id}", headers=student.headers).status_code == 403
    assert client.get(f"/test/class/{room.id}").status_code == 401


def test_create_test_works_or_4xx_not_500(client, teacher, make_class, syllabus, make_question):
    """Replaces the temporary #18 check: S-004 built create, so it's 201 or a 4xx, never 5xx."""
    room = make_class(teacher)
    old_body = client.post("/test/create", json={"title": "T", "class_id": room.id}, headers=teacher.headers)
    assert old_body.status_code == 422
    q = make_question()
    ok = client.post(
        "/test/create",
        json={"title": "T", "class_id": room.id, "subject_id": syllabus.maths.id, "question_ids": [q.id]},
        headers=teacher.headers,
    )
    assert ok.status_code == 201, ok.text
