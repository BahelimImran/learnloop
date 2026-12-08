"""S-002 QA gap tests: teacher writes their own MCQ (UC 22).

Complements the developer file test_s002_own_questions.py (not duplicated here). Focus: odd
input never gives a 500, audit rows (exact action/detail, none on failure, no question text),
soft delete keeps the row, edits keep owner/type/created_at, other teachers' rows stay
untouched, exact QuestionOut shape, snapshot rule (ADR-002) beyond the text, auth order.

`raw` is a TestClient that returns a real 500 response instead of re-raising the server
exception, so "never 500" is asserted on the status code.
"""
import re
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal
from app.main import app

QUESTION_OUT_KEYS = {
    "id", "type", "grade", "subject_id", "subject_name", "chapter_id", "chapter_name",
    "topics", "difficulty", "text", "options", "correct_key", "explanation", "source", "usage",
}
FORBIDDEN_KEYS = {"owner_id", "deleted_at", "created_at", "updated_at", "body", "hashed_password"}
QUESTION_DETAIL = re.compile(r"^question=[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@pytest.fixture
def raw():
    return TestClient(app, raise_server_exceptions=False)


def payload(syllabus, **extra):
    return {
        "chapter_id": syllabus.m1.id,
        "topic_ids": [syllabus.topic["m1a"]],
        "difficulty": "easy",
        "text": "What is 3 + 4?",
        "options": ["6", "7", "8", "9"],
        "correct_index": 1,
        "explanation": "3 + 4 = 7.",
        **extra,
    }


def create(client, user, syllabus, **extra):
    return client.post("/questions", json=payload(syllabus, **extra), headers=user.headers)


def put(client, user, syllabus, qid, **extra):
    return client.put(f"/questions/{qid}", json=payload(syllabus, **extra), headers=user.headers)


def list_mine(client, user, **params):
    return client.get("/questions", params={"mine": "true", **params}, headers=user.headers)


def db_question(qid):
    with SessionLocal() as s:
        q = s.get(models.Question, qid)
        if q is None:
            return None
        return {
            "owner_id": str(q.owner_id) if q.owner_id else None,
            "type": q.type, "chapter_id": q.chapter_id, "difficulty": q.difficulty,
            "text": q.text, "body": q.body, "explanation": q.explanation,
            "topics": sorted(t.id for t in q.topics),
            "created_at": q.created_at, "updated_at": q.updated_at, "deleted_at": q.deleted_at,
        }


def count(model):
    with SessionLocal() as s:
        return s.query(model).count()


def all_audit():
    with SessionLocal() as s:
        return [(r.action, r.user_email, r.detail) for r in s.query(models.AuditLog)]


def question_audit():
    return [r for r in all_audit() if r[0].startswith("QUESTION_")]


def snapshot_into_test(teacher, make_class, syllabus, question_id):
    room = make_class(teacher)
    with SessionLocal() as s:
        q = s.get(models.Question, question_id)
        test = models.Test(title="Unit test", class_id=room.id, subject_id=syllabus.maths.id)
        s.add(test)
        s.flush()
        tq = models.TestQuestion(
            test_id=test.id, position=1, source_question_id=q.id, type=q.type,
            chapter_id=q.chapter_id, chapter_name=q.chapter.name,
            topics=[{"id": t.id, "name": t.name} for t in q.topics],
            difficulty=q.difficulty, text=q.text, body=q.body, explanation=q.explanation,
        )
        s.add(tq)
        s.commit()
        return tq.id


def snapshot_full(tq_id):
    with SessionLocal() as s:
        t = s.get(models.TestQuestion, tq_id)
        return {
            "text": t.text, "body": t.body, "explanation": t.explanation, "topics": t.topics,
            "difficulty": t.difficulty, "chapter_id": t.chapter_id, "chapter_name": t.chapter_name,
            "source": t.source_question_id, "position": t.position,
        }


# =============================== response shape ===================================
def test_post_response_has_exactly_the_question_out_keys(client, teacher, syllabus):
    resp = create(client, teacher, syllabus)
    assert resp.status_code == 201
    body = resp.json()
    assert set(body) == QUESTION_OUT_KEYS
    assert not FORBIDDEN_KEYS & set(body)
    assert body["type"] == "mcq" and body["usage"] is None
    assert body["subject_name"] == "Test Maths" and body["chapter_name"] == "M-One"
    assert uuid.UUID(body["id"])
    assert set(body["options"][0]) == {"key", "text"}
    assert set(body["topics"][0]) == {"id", "name"}


def test_put_response_has_exactly_the_question_out_keys_and_source_mine(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = put(client, teacher, syllabus, qid, text="Changed?")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == QUESTION_OUT_KEYS and body["source"] == "mine" and body["id"] == qid


def test_post_response_equals_the_listed_item(client, teacher, syllabus):
    created = create(client, teacher, syllabus).json()
    assert list_mine(client, teacher).json()["items"] == [created]


def test_put_response_equals_the_listed_item(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    updated = put(client, teacher, syllabus, qid, difficulty="hard", correct_index=0).json()
    assert list_mine(client, teacher).json()["items"] == [updated]


def test_responses_do_not_leak_secrets(client, teacher, syllabus):
    text = create(client, teacher, syllabus).text + list_mine(client, teacher).text
    for needle in ("hashed_password", "password", "access_token", "owner_id", "deleted_at"):
        assert needle not in text


# ================================ audit =========================================
def test_each_write_creates_exactly_one_audit_row_with_exact_detail(client, teacher, syllabus):
    qid = create(client, teacher, syllabus, text="Secret student name Asha?").json()["id"]
    put(client, teacher, syllabus, qid, text="Another secret question text?")
    client.delete(f"/questions/{qid}", headers=teacher.headers)
    rows = question_audit()
    assert rows == [
        ("QUESTION_CREATED", teacher.email, f"question={qid}"),
        ("QUESTION_UPDATED", teacher.email, f"question={qid}"),
        ("QUESTION_DELETED", teacher.email, f"question={qid}"),
    ]


def test_audit_detail_has_no_question_text_or_options(client, teacher, syllabus):
    qid = create(client, teacher, syllabus, text="Asha Verma scored well?",
                 options=["Asha", "Ravi", "Meena", "Kiran"], explanation="Because Asha.").json()["id"]
    put(client, teacher, syllabus, qid, text="Edited Ravi text?")
    client.delete(f"/questions/{qid}", headers=teacher.headers)
    for action, _email, detail in question_audit():
        assert QUESTION_DETAIL.match(detail), (action, detail)
        assert "Asha" not in detail and "Ravi" not in detail


def test_failed_create_writes_no_audit_row(client, teacher, syllabus):
    assert create(client, teacher, syllabus, options=["1", "2", "3"]).status_code == 422
    assert create(client, teacher, syllabus, chapter_id=999999).status_code == 422
    assert create(client, teacher, syllabus, topic_ids=[syllabus.topic["s1a"]]).status_code == 422
    assert question_audit() == []


def test_failed_edit_writes_no_audit_row_and_changes_nothing(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    audit_before = question_audit()
    assert put(client, teacher, syllabus, qid, options=["a", "A", "c", "d"]).status_code == 422
    assert put(client, teacher, syllabus, qid, chapter_id=999999).status_code == 422
    assert put(client, teacher, syllabus, uuid.uuid4()).status_code == 404
    assert question_audit() == audit_before
    assert db_question(qid) == before


def test_failed_edit_with_bad_topic_keeps_old_topics_and_text(client, teacher, syllabus):
    qid = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]]
                 ).json()["id"]
    before = db_question(qid)
    resp = put(client, teacher, syllabus, qid, text="Should not be saved?",
               topic_ids=[syllabus.topic["m1a"], syllabus.topic["m2a"]])
    assert resp.status_code == 422
    assert db_question(qid) == before


def test_other_teachers_and_role_failures_write_no_audit_row(
    client, teacher, teacher2, student, admin, syllabus, make_question
):
    theirs = make_question(owner=teacher2)
    shared = make_question()
    client.put(f"/questions/{theirs.id}", json=payload(syllabus), headers=teacher.headers)
    client.delete(f"/questions/{theirs.id}", headers=teacher.headers)
    client.delete(f"/questions/{shared.id}", headers=teacher.headers)
    create(client, student, syllabus)
    create(client, admin, syllabus)
    client.post("/questions", json=payload(syllabus))
    assert question_audit() == []


def test_audit_rows_of_two_teachers_are_attributed_correctly(client, teacher, teacher2, syllabus):
    a = create(client, teacher, syllabus).json()["id"]
    b = create(client, teacher2, syllabus).json()["id"]
    rows = sorted(question_audit(), key=lambda r: r[2])
    assert sorted(rows) == sorted([
        ("QUESTION_CREATED", teacher.email, f"question={a}"),
        ("QUESTION_CREATED", teacher2.email, f"question={b}"),
    ])


# ============================ soft delete ========================================
def test_delete_keeps_row_with_deleted_at_and_content(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    assert before["deleted_at"] is None
    assert client.delete(f"/questions/{qid}", headers=teacher.headers).status_code == 204
    after = db_question(qid)
    assert after is not None and isinstance(after["deleted_at"], datetime)
    for key in ("owner_id", "text", "body", "explanation", "topics", "chapter_id", "created_at"):
        assert after[key] == before[key]


def test_deleted_question_vanishes_from_mine_browse_generate_and_filters(
    client, teacher, syllabus, make_class
):
    room = make_class(teacher)
    keep = create(client, teacher, syllabus, text="Keep?").json()["id"]
    gone = create(client, teacher, syllabus, text="Gone?").json()["id"]
    assert client.delete(f"/questions/{gone}", headers=teacher.headers).status_code == 204

    mine = list_mine(client, teacher).json()
    assert mine["total"] == 1 and [q["id"] for q in mine["items"]] == [keep]
    filtered = list_mine(client, teacher, chapter_id=syllabus.m1.id,
                         topic_ids=syllabus.topic["m1a"], difficulty="easy").json()
    assert [q["id"] for q in filtered["items"]] == [keep]
    browse = client.get("/questions", params={"subject_id": syllabus.maths.id,
                                              "chapter_id": syllabus.m1.id},
                        headers=teacher.headers).json()
    assert gone not in {q["id"] for q in browse["items"]} and browse["total"] == 1
    for _ in range(5):  # generate is random: the deleted one must never show up
        gen = client.post("/questions/generate", headers=teacher.headers, json={
            "class_id": str(room.id), "subject_id": syllabus.maths.id,
            "chapter_id": syllabus.m1.id, "difficulty": "mixed", "count": 10}).json()
        assert [q["id"] for q in gen["items"]] == [keep]


def test_delete_returns_empty_body_and_no_content_type_json(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = client.delete(f"/questions/{qid}", headers=teacher.headers)
    assert resp.status_code == 204 and resp.content == b""


def test_deleting_does_not_touch_other_questions(client, teacher, syllabus):
    a = create(client, teacher, syllabus, text="A?").json()["id"]
    b = create(client, teacher, syllabus, text="B?").json()["id"]
    before_b = db_question(b)
    client.delete(f"/questions/{a}", headers=teacher.headers)
    assert db_question(b) == before_b
    assert [q["id"] for q in list_mine(client, teacher).json()["items"]] == [b]


def test_can_recreate_the_same_question_after_delete(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    client.delete(f"/questions/{qid}", headers=teacher.headers)
    again = create(client, teacher, syllabus)
    assert again.status_code == 201 and again.json()["id"] != qid
    assert list_mine(client, teacher).json()["total"] == 1


# ============================ edit keeps identity =================================
def test_edit_keeps_owner_type_created_at_and_deleted_at_null(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    resp = put(client, teacher, syllabus, qid, text="New text?", difficulty="hard")
    assert resp.status_code == 200
    after = db_question(qid)
    assert after["owner_id"] == before["owner_id"] == str(teacher.id)
    assert after["type"] == before["type"]
    assert after["created_at"] == before["created_at"]
    assert after["deleted_at"] is None
    assert after["updated_at"] >= before["updated_at"]
    assert after["text"] == "New text?"


def test_edit_cannot_hijack_owner_or_flags_through_extra_fields(client, teacher, teacher2, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = client.put(
        f"/questions/{qid}",
        json=payload(syllabus, owner_id=str(teacher2.id), source="bank", id=str(uuid.uuid4()),
                     deleted_at="2020-01-01T00:00:00Z", type="mcq", is_shared=True),
        headers=teacher.headers,
    )
    assert resp.status_code == 200
    assert resp.json()["id"] == qid and resp.json()["source"] == "mine"
    row = db_question(qid)
    assert row["owner_id"] == str(teacher.id) and row["deleted_at"] is None
    assert list_mine(client, teacher2).json()["total"] == 0


def test_create_ignores_owner_and_id_in_body(client, teacher, teacher2, syllabus):
    forced = str(uuid.uuid4())
    resp = create(client, teacher, syllabus, owner_id=str(teacher2.id), id=forced, source="bank")
    assert resp.status_code == 201
    body = resp.json()
    assert body["id"] != forced and body["source"] == "mine"
    assert db_question(body["id"])["owner_id"] == str(teacher.id)
    assert list_mine(client, teacher2).json()["total"] == 0


def test_edit_does_not_reorder_my_questions(client, teacher, syllabus):
    first = create(client, teacher, syllabus, text="First?").json()["id"]
    second = create(client, teacher, syllabus, text="Second?").json()["id"]
    put(client, teacher, syllabus, first, text="First edited?")
    assert [q["id"] for q in list_mine(client, teacher).json()["items"]] == [second, first]


def test_edit_with_identical_body_is_ok_and_idempotent(client, teacher, syllabus):
    created = create(client, teacher, syllabus).json()
    again = put(client, teacher, syllabus, created["id"])
    assert again.status_code == 200 and again.json() == created


def test_edit_move_to_other_subject_and_grade_updates_derived_fields(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = put(client, teacher, syllabus, qid, chapter_id=syllabus.c8.id, topic_ids=[])
    assert resp.status_code == 200
    q = resp.json()
    assert q["grade"] == 8 and q["subject_id"] == syllabus.sci8.id
    assert q["subject_name"] == "Test Science 8" and q["chapter_name"] == "Eight-One"
    assert q["topics"] == []
    assert db_question(qid)["topics"] == []
    assert count(models.QuestionTopic) == 0


def test_edit_replaces_topics_and_leaves_other_questions_topics_alone(client, teacher, syllabus):
    a = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1a"]]).json()["id"]
    b = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]]
               ).json()["id"]
    put(client, teacher, syllabus, a, topic_ids=[syllabus.topic["m1c"]])
    assert db_question(a)["topics"] == [syllabus.topic["m1c"]]
    assert db_question(b)["topics"] == sorted([syllabus.topic["m1a"], syllabus.topic["m1b"]])


def test_edit_can_clear_all_topics(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    assert put(client, teacher, syllabus, qid, topic_ids=[]).json()["topics"] == []
    assert db_question(qid)["topics"] == []


def test_edit_correct_index_each_value_maps_to_key(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    for idx, key in enumerate("ABCD"):
        q = put(client, teacher, syllabus, qid, correct_index=idx).json()
        assert q["correct_key"] == key
        assert db_question(qid)["body"]["correct"] == key


# ============================ other teacher untouched =============================
def test_other_teachers_put_leaves_row_completely_unchanged(
    client, teacher, teacher2, syllabus
):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    audit_before = question_audit()
    resp = put(client, teacher2, syllabus, qid, text="Hijacked?", options=["w", "x", "y", "z"],
               explanation="hijack", difficulty="hard", chapter_id=syllabus.m2.id, topic_ids=[])
    assert resp.status_code == 404
    assert db_question(qid) == before
    assert question_audit() == audit_before


def test_other_teachers_delete_leaves_row_alive_and_listed(client, teacher, teacher2, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    assert client.delete(f"/questions/{qid}", headers=teacher2.headers).status_code == 404
    assert db_question(qid)["deleted_at"] is None
    assert list_mine(client, teacher).json()["total"] == 1


def test_404_body_is_identical_for_shared_other_deleted_and_unknown(
    client, teacher, teacher2, syllabus, make_question
):
    shared = make_question().id
    theirs = make_question(owner=teacher2).id
    deleted = create(client, teacher, syllabus).json()["id"]
    client.delete(f"/questions/{deleted}", headers=teacher.headers)
    bodies = set()
    for qid in (shared, theirs, deleted, uuid.uuid4()):
        r1 = client.put(f"/questions/{qid}", json=payload(syllabus), headers=teacher.headers)
        r2 = client.delete(f"/questions/{qid}", headers=teacher.headers)
        assert r1.status_code == 404 and r2.status_code == 404
        bodies.add((r1.text, r2.text))
    assert len(bodies) == 1
    assert bodies == {('{"detail":"Question not found"}', '{"detail":"Question not found"}')}


def test_shared_bank_question_unchanged_after_failed_teacher_edit_and_delete(
    client, teacher, syllabus, make_question
):
    shared = make_question()
    before = db_question(shared.id)
    client.put(f"/questions/{shared.id}", json=payload(syllabus), headers=teacher.headers)
    client.delete(f"/questions/{shared.id}", headers=teacher.headers)
    assert db_question(shared.id) == before
    assert before["owner_id"] is None and before["deleted_at"] is None


def test_other_teacher_cannot_see_own_question_in_any_listing(
    client, teacher, teacher2, syllabus, make_class
):
    room2 = make_class(teacher2)
    qid = create(client, teacher, syllabus).json()["id"]
    assert list_mine(client, teacher2).json() == {"items": [], "total": 0}
    for diff in ("easy", "mixed"):
        gen = client.post("/questions/generate", headers=teacher2.headers, json={
            "class_id": str(room2.id), "subject_id": syllabus.maths.id,
            "chapter_id": syllabus.m1.id, "difficulty": diff, "count": 50}).json()
        assert qid not in {q["id"] for q in gen["items"]}
    browse = client.get("/questions", params={"subject_id": syllabus.maths.id,
                                              "chapter_id": syllabus.m1.id},
                        headers=teacher2.headers).json()
    assert browse["total"] == 0


def test_shared_question_shows_as_bank_and_own_as_mine_in_same_browse(
    client, teacher, syllabus, make_question
):
    shared = make_question()
    own = create(client, teacher, syllabus).json()["id"]
    browse = client.get("/questions", params={"subject_id": syllabus.maths.id,
                                              "chapter_id": syllabus.m1.id},
                        headers=teacher.headers).json()
    assert {q["id"]: q["source"] for q in browse["items"]} == {str(shared.id): "bank", own: "mine"}
    assert list_mine(client, teacher).json()["total"] == 1  # mine excludes the shared one


# ============================ snapshot rule (ADR-002) =============================
def test_edit_of_every_field_leaves_snapshot_row_identical(client, teacher, syllabus, make_class):
    qid = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]]
                 ).json()["id"]
    tq = snapshot_into_test(teacher, make_class, syllabus, qid)
    before = snapshot_full(tq)
    resp = put(client, teacher, syllabus, qid, chapter_id=syllabus.m2.id,
               topic_ids=[syllabus.topic["m2a"]], difficulty="hard", text="Totally new?",
               options=["p", "q", "r", "s"], correct_index=3, explanation="Totally new.")
    assert resp.status_code == 200
    assert snapshot_full(tq) == before
    assert before["chapter_name"] == "M-One" and len(before["topics"]) == 2


def test_delete_leaves_snapshot_and_link_and_row_counts(client, teacher, syllabus, make_class):
    qid = create(client, teacher, syllabus).json()["id"]
    tq = snapshot_into_test(teacher, make_class, syllabus, qid)
    before = snapshot_full(tq)
    tests_before = count(models.Test)
    client.delete(f"/questions/{qid}", headers=teacher.headers)
    assert snapshot_full(tq) == before and before["source"] == qid
    assert count(models.TestQuestion) == 1 and count(models.Test) == tests_before


def test_snapshot_survives_edit_then_delete_and_other_questions_snapshots_untouched(
    client, teacher, syllabus, make_class
):
    a = create(client, teacher, syllabus, text="A?").json()["id"]
    b = create(client, teacher, syllabus, text="B?").json()["id"]
    tq_a = snapshot_into_test(teacher, make_class, syllabus, a)
    tq_b = snapshot_into_test(teacher, make_class, syllabus, b)
    before_a, before_b = snapshot_full(tq_a), snapshot_full(tq_b)
    put(client, teacher, syllabus, a, text="A edited?")
    client.delete(f"/questions/{a}", headers=teacher.headers)
    assert snapshot_full(tq_a) == before_a
    assert snapshot_full(tq_b) == before_b


def test_snapshot_unchanged_by_failed_edit_by_other_teacher(
    client, teacher, teacher2, syllabus, make_class
):
    qid = create(client, teacher, syllabus).json()["id"]
    tq = snapshot_into_test(teacher, make_class, syllabus, qid)
    before = snapshot_full(tq)
    put(client, teacher2, syllabus, qid, text="Hijack?")
    client.delete(f"/questions/{qid}", headers=teacher2.headers)
    assert snapshot_full(tq) == before and db_question(qid)["deleted_at"] is None


# ============================ auth order =========================================
def test_no_token_beats_invalid_body_401(client, syllabus, make_question):
    q = make_question()
    assert client.post("/questions", json={}).status_code == 401
    assert client.put(f"/questions/{q.id}", json={}).status_code == 401
    assert client.put("/questions/not-a-uuid", json={}).status_code == 401


def test_garbage_token_is_401(client, syllabus, make_question):
    q = make_question()
    bad = {"Authorization": "Bearer not.a.token"}
    assert client.post("/questions", json=payload(syllabus), headers=bad).status_code == 401
    assert client.put(f"/questions/{q.id}", json=payload(syllabus), headers=bad).status_code == 401
    assert client.delete(f"/questions/{q.id}", headers=bad).status_code == 401


@pytest.mark.parametrize("role", ["student", "admin"])
def test_wrong_role_with_invalid_body_is_403_not_422(client, make_user, make_question, role):
    user = make_user(role)
    q = make_question()
    assert client.post("/questions", json={}, headers=user.headers).status_code == 403
    assert client.put(f"/questions/{q.id}", json={}, headers=user.headers).status_code == 403


@pytest.mark.parametrize("role", ["student", "admin"])
def test_wrong_role_cannot_list_mine(client, make_user, role):
    user = make_user(role)
    assert client.get("/questions", params={"mine": "true"}, headers=user.headers).status_code == 403


def test_wrong_role_does_not_learn_whether_a_question_exists(client, student, make_question):
    q = make_question()
    known = client.delete(f"/questions/{q.id}", headers=student.headers)
    unknown = client.delete(f"/questions/{uuid.uuid4()}", headers=student.headers)
    assert known.status_code == unknown.status_code == 403 and known.text == unknown.text


def test_unsupported_methods_are_405(client, teacher, syllabus, make_question):
    q = make_question()
    assert client.patch(f"/questions/{q.id}", json=payload(syllabus), headers=teacher.headers).status_code == 405
    assert client.post(f"/questions/{q.id}", json=payload(syllabus), headers=teacher.headers).status_code == 405
    assert client.get(f"/questions/{q.id}", headers=teacher.headers).status_code == 405


# ============================ boundaries ==========================================
def test_max_length_fields_are_accepted(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, text="t" * 1000, explanation="e" * 2000,
                  options=["a" * 300, "b" * 300, "c" * 300, "d" * 300])
    assert resp.status_code == 201, resp.text
    q = resp.json()
    assert len(q["text"]) == 1000 and len(q["explanation"]) == 2000
    assert all(len(o["text"]) == 300 for o in q["options"])


def test_length_is_measured_after_trimming(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, text="  " + "t" * 1000 + "  ",
                  options=[" " + "a" * 300 + " ", "b", "c", "d"])
    assert resp.status_code == 201, resp.text


def test_ten_topics_accepted_eleven_rejected(client, teacher, syllabus):
    with SessionLocal() as s:
        for i in range(10):
            s.add(models.Topic(chapter_id=syllabus.m1.id, name=f"Extra {i}", sort_order=10 + i))
        s.commit()
        ids = [t.id for t in s.query(models.Topic).filter_by(chapter_id=syllabus.m1.id)]
    assert len(ids) == 13
    ok = create(client, teacher, syllabus, topic_ids=ids[:10])
    assert ok.status_code == 201 and len(ok.json()["topics"]) == 10
    assert create(client, teacher, syllabus, topic_ids=ids[:11]).status_code == 422


def test_ten_duplicate_topic_ids_count_toward_the_cap_but_eleven_is_422(client, teacher, syllabus):
    t = syllabus.topic["m1a"]
    assert create(client, teacher, syllabus, topic_ids=[t] * 10).status_code == 201
    assert create(client, teacher, syllabus, topic_ids=[t] * 11).status_code == 422


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_each_difficulty_round_trips(client, teacher, syllabus, difficulty):
    q = create(client, teacher, syllabus, difficulty=difficulty).json()
    assert q["difficulty"] == difficulty
    assert list_mine(client, teacher, difficulty=difficulty).json()["total"] == 1


@pytest.mark.parametrize("difficulty", ["any", "mixed", "", "EASY", "Easy", "extreme"])
def test_bad_difficulty_422(client, teacher, syllabus, difficulty):
    assert create(client, teacher, syllabus, difficulty=difficulty).status_code == 422
    assert count(models.Question) == 0


@pytest.mark.parametrize("idx", [0, 1, 2, 3])
def test_each_correct_index_maps_to_a_to_d(client, teacher, syllabus, idx):
    q = create(client, teacher, syllabus, correct_index=idx).json()
    assert q["correct_key"] == "ABCD"[idx]


# ============================ duplicate-option rules ==============================
@pytest.mark.parametrize(
    "options",
    [
        ["Seven", "SEVEN", "8", "9"],
        ["a", "b", "c", "A"],
        ["  a", "a  ", "b", "c"],
        ["a", "b", "\tc\t", "c"],
        ["Straße", "STRASSE", "x", "y"],  # casefold: ß == ss
        ["Éclair", "éclair", "x", "y"],
        ["1", "2", "3", "3"],
    ],
)
def test_options_differing_only_by_case_or_whitespace_are_duplicates(client, teacher, syllabus, options):
    resp = create(client, teacher, syllabus, options=options)
    assert resp.status_code == 422, resp.text
    assert count(models.Question) == 0


@pytest.mark.parametrize(
    "options",
    [
        ["a b", "ab", "a  b", "a\tb"],  # inner whitespace is significant (only trimmed at the ends)
        ["1", "01", "1.0", "one"],
        ["x", "y", "z", "xx"],
        ["Yes", "No", "Yes.", "No."],
    ],
)
def test_options_that_look_similar_but_differ_are_accepted(client, teacher, syllabus, options):
    resp = create(client, teacher, syllabus, options=options)
    assert resp.status_code == 201, resp.text


def test_edit_duplicate_options_rejected_and_row_unchanged(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    assert put(client, teacher, syllabus, qid, options=["x", "X", "y", "z"]).status_code == 422
    assert db_question(qid) == before


def test_edit_keeping_the_same_option_texts_is_not_flagged_as_duplicate_of_itself(
    client, teacher, syllabus
):
    qid = create(client, teacher, syllabus).json()["id"]
    assert put(client, teacher, syllabus, qid, options=["7", "6", "8", "9"], correct_index=0
               ).status_code == 200


# ============================ odd input: never a 500 ==============================
@pytest.mark.parametrize(
    "field",
    ["chapter_id", "topic_ids", "difficulty", "text", "options", "correct_index", "explanation"],
)
def test_null_field_is_422(raw, teacher, syllabus, field):
    resp = raw.post("/questions", json=payload(syllabus, **{field: None}), headers=teacher.headers)
    assert resp.status_code == 422, resp.text
    assert count(models.Question) == 0


@pytest.mark.parametrize(
    "field, value",
    [
        ("chapter_id", "abc"), ("chapter_id", [1]), ("chapter_id", {"a": 1}), ("chapter_id", 1.5),
        ("topic_ids", "1"), ("topic_ids", ["a"]), ("topic_ids", [None]), ("topic_ids", [[1]]),
        ("topic_ids", {"a": 1}), ("difficulty", 1), ("difficulty", ["easy"]),
        ("text", 123), ("text", ["x"]), ("text", {"a": "b"}), ("text", True),
        ("options", "abcd"), ("options", 4), ("options", {"a": 1}), ("options", [1, 2, 3, 4]),
        ("options", [None, "b", "c", "d"]), ("options", [["a"], "b", "c", "d"]),
        ("options", []), ("options", ["a", "b", "c", "d", "e", "f", "g", "h"]),
        ("correct_index", "abc"), ("correct_index", [1]), ("correct_index", 1.5),
        ("correct_index", {"a": 1}), ("explanation", 5), ("explanation", ["x"]),
    ],
)
def test_wrong_types_are_422_not_500(raw, teacher, syllabus, field, value):
    resp = raw.post("/questions", json=payload(syllabus, **{field: value}), headers=teacher.headers)
    assert resp.status_code == 422, (field, value, resp.status_code, resp.text[:200])
    assert count(models.Question) == 0


@pytest.mark.parametrize("value", [True, False, "2", "1", 1.0, 2.0])
def test_correct_index_coercions_are_never_500(raw, teacher, syllabus, value):
    resp = raw.post("/questions", json=payload(syllabus, correct_index=value), headers=teacher.headers)
    assert resp.status_code in (201, 422), resp.status_code
    if resp.status_code == 201:
        assert resp.json()["correct_key"] in "ABCD"


@pytest.mark.parametrize("chapter_id", [0, -1, 2**31, 2**63, 2**70, 10**30])
def test_extreme_chapter_ids_are_4xx_not_500(raw, teacher, syllabus, chapter_id):
    resp = raw.post("/questions", json=payload(syllabus, chapter_id=chapter_id, topic_ids=[]),
                    headers=teacher.headers)
    assert 400 <= resp.status_code < 500, (chapter_id, resp.status_code, resp.text[:200])
    assert count(models.Question) == 0


@pytest.mark.parametrize("topic_id", [0, -1, 2**31, 2**63, 2**70])
def test_extreme_topic_ids_are_4xx_not_500(raw, teacher, syllabus, topic_id):
    resp = raw.post("/questions", json=payload(syllabus, topic_ids=[topic_id]), headers=teacher.headers)
    assert 400 <= resp.status_code < 500, (topic_id, resp.status_code, resp.text[:200])
    assert count(models.Question) == 0


def test_huge_topic_list_is_422(raw, teacher, syllabus):
    resp = raw.post("/questions", json=payload(syllabus, topic_ids=list(range(1, 5001))),
                    headers=teacher.headers)
    assert resp.status_code == 422


def test_huge_options_list_is_422(raw, teacher, syllabus):
    resp = raw.post("/questions", json=payload(syllabus, options=["x%d" % i for i in range(5000)]),
                    headers=teacher.headers)
    assert resp.status_code == 422


def test_very_long_text_is_422_not_500(raw, teacher, syllabus):
    resp = raw.post("/questions", json=payload(syllabus, text="x" * 1_000_000), headers=teacher.headers)
    assert resp.status_code == 422


@pytest.mark.parametrize("content", [b"", b"{", b"null", b"[]", b'"text"', b"123", b"{'a': 1}"])
def test_non_object_or_broken_json_body_is_422(raw, teacher, content):
    resp = raw.post("/questions", content=content,
                    headers={**teacher.headers, "Content-Type": "application/json"})
    assert resp.status_code == 422, resp.text[:200]


def test_non_json_content_type_is_422(raw, teacher, syllabus):
    resp = raw.post("/questions", content="chapter_id=1",
                    headers={**teacher.headers, "Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 422


def test_missing_every_field_lists_each_missing_field(client, teacher):
    resp = client.post("/questions", json={}, headers=teacher.headers)
    assert resp.status_code == 422
    missing = {e["loc"][-1] for e in resp.json()["detail"]}
    assert {"chapter_id", "difficulty", "text", "options", "correct_index", "explanation"} <= missing
    assert "topic_ids" not in missing  # optional


def test_topic_ids_is_optional(client, teacher, syllabus):
    body = payload(syllabus)
    del body["topic_ids"]
    resp = client.post("/questions", json=body, headers=teacher.headers)
    assert resp.status_code == 201 and resp.json()["topics"] == []


def test_unknown_extra_fields_are_ignored_not_500(raw, teacher, syllabus):
    resp = raw.post("/questions", headers=teacher.headers,
                    json=payload(syllabus, foo="bar", nested={"a": [1, 2]}, usage={"count": 9}))
    assert resp.status_code == 201
    assert resp.json()["usage"] is None


@pytest.mark.parametrize(
    "text",
    [
        "What is 😀 + 🎉?",
        "संख्या कितनी है? १२३",
        "日本語のテスト",
        "العربية؟",
        "é combining mark",
        "Zero​width space",
        "<script>alert(1)</script>",
        "'; DROP TABLE questions; --",
        "line1\nline2\r\nline3\ttab",
        "100% {braces} %s %(x)s $1 \\ backslash",
        '"quotes" and \'single\'',
    ],
)
def test_unicode_and_special_characters_round_trip(client, teacher, syllabus, text):
    resp = create(client, teacher, syllabus, text=text, options=[text + "1", "b", "c", "d"],
                  explanation=text)
    assert resp.status_code == 201, resp.text
    q = resp.json()
    assert q["text"] == text.strip() and q["explanation"] == text.strip()
    assert q["options"][0]["text"] == (text + "1").strip()
    assert list_mine(client, teacher).json()["items"][0]["text"] == text.strip()
    assert count(models.Question) == 1  # the table survived the SQL-looking text


def test_emoji_only_options_that_differ_are_accepted(client, teacher, syllabus):
    assert create(client, teacher, syllabus, options=["😀", "😃", "😄", "😁"]).status_code == 201


def test_nul_character_in_text_is_not_a_500(raw, teacher, syllabus):
    # Postgres text/JSONB cannot hold U+0000; the API must reject it (or strip it), not crash.
    resp = raw.post("/questions", headers=teacher.headers, json=payload(syllabus, text="bad\u0000text"))
    assert resp.status_code < 500, f"got {resp.status_code}: {resp.text[:200]}"


@pytest.mark.parametrize("field", ["explanation", "options"])
def test_nul_character_in_other_fields_is_not_a_500(raw, teacher, syllabus, field):
    value = "bad\u0000" if field == "explanation" else ["a\u0000", "b", "c", "d"]
    resp = raw.post("/questions", headers=teacher.headers, json=payload(syllabus, **{field: value}))
    assert resp.status_code < 500, f"got {resp.status_code}: {resp.text[:200]}"


def test_lone_surrogate_is_not_a_500(raw, teacher, syllabus):
    body = ('{"chapter_id": %d, "topic_ids": [], "difficulty": "easy", "text": "bad \\ud800 text", '
            '"options": ["a","b","c","d"], "correct_index": 0, "explanation": "x"}' % syllabus.m1.id)
    resp = raw.post("/questions", content=body,
                    headers={**teacher.headers, "Content-Type": "application/json"})
    assert resp.status_code < 500, f"got {resp.status_code}: {resp.text[:200]}"


def test_nul_in_edit_is_not_a_500_and_leaves_row_unchanged(raw, client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    before = db_question(qid)
    resp = raw.put(f"/questions/{qid}", headers=teacher.headers,
                   json=payload(syllabus, text="bad\u0000text"))
    assert resp.status_code < 500, f"got {resp.status_code}: {resp.text[:200]}"
    if resp.status_code >= 400:
        assert db_question(qid) == before


def test_failed_write_does_not_poison_the_next_request(raw, teacher, syllabus):
    raw.post("/questions", headers=teacher.headers, json=payload(syllabus, text="bad\u0000"))
    ok = raw.post("/questions", headers=teacher.headers, json=payload(syllabus))
    assert ok.status_code == 201


@pytest.mark.parametrize("qid", ["", " ", "0", "1", "null", "undefined", "%00",
                                 "00000000-0000-0000-0000-00000000000g", "a" * 200])
def test_odd_path_ids_are_4xx(raw, teacher, syllabus, qid):
    r1 = raw.put(f"/questions/{qid}", json=payload(syllabus), headers=teacher.headers)
    r2 = raw.delete(f"/questions/{qid}", headers=teacher.headers)
    assert r1.status_code < 500 and r2.status_code < 500, (qid, r1.status_code, r2.status_code)


def test_nil_uuid_is_404(client, teacher, syllabus):
    nil = uuid.UUID(int=0)
    assert put(client, teacher, syllabus, nil).status_code == 404
    assert client.delete(f"/questions/{nil}", headers=teacher.headers).status_code == 404


def test_uuid_without_dashes_and_uppercase_resolve_to_the_question(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    assert put(client, teacher, syllabus, qid.upper(), text="Upper?").status_code == 200
    assert client.delete(f"/questions/{qid.replace('-', '')}", headers=teacher.headers).status_code == 204


# ============================ syllabus rules ======================================
def test_topic_from_other_subject_422_and_nothing_saved(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, topic_ids=[syllabus.topic["s1a"]])
    assert resp.status_code == 422 and count(models.Question) == 0 and count(models.QuestionTopic) == 0


def test_one_good_one_bad_topic_saves_nothing(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1a"], 999999])
    assert resp.status_code == 422
    assert count(models.Question) == 0 and count(models.QuestionTopic) == 0


def test_422_detail_for_syllabus_errors_is_readable_text(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, chapter_id=999999, topic_ids=[])
    assert isinstance(resp.json()["detail"], str)
    resp = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m2a"]])
    assert isinstance(resp.json()["detail"], str)


def test_chapter_of_any_grade_is_allowed_for_own_questions(client, teacher, syllabus):
    # rule 5 only requires the chapter to exist in the syllabus lists, not a particular grade
    assert create(client, teacher, syllabus, chapter_id=syllabus.c8.id, topic_ids=[]).status_code == 201


# ============================ listing: mine ======================================
def test_mine_pagination_total_and_beyond_last_page(client, teacher, syllabus):
    ids = [create(client, teacher, syllabus, text=f"Q{i}?").json()["id"] for i in range(3)]
    newest_first = list(reversed(ids))
    p1 = list_mine(client, teacher, limit=2, offset=0).json()
    p2 = list_mine(client, teacher, limit=2, offset=2).json()
    p3 = list_mine(client, teacher, limit=2, offset=4).json()
    assert [q["id"] for q in p1["items"]] == newest_first[:2] and p1["total"] == 3
    assert [q["id"] for q in p2["items"]] == newest_first[2:] and p2["total"] == 3
    assert p3 == {"items": [], "total": 3}


def test_deleting_last_item_of_page_two_leaves_empty_page_with_total_for_step_back(
    client, teacher, syllabus
):
    """The UI steps back a page when items == [] and total > 0 (QuestionBank MyQuestionsTab)."""
    ids = [create(client, teacher, syllabus, text=f"Q{i}?").json()["id"] for i in range(3)]
    oldest = ids[0]  # newest first, so the oldest is alone on page 2 (limit=2)
    assert [q["id"] for q in list_mine(client, teacher, limit=2, offset=2).json()["items"]] == [oldest]
    client.delete(f"/questions/{oldest}", headers=teacher.headers)
    page2 = list_mine(client, teacher, limit=2, offset=2).json()
    assert page2["items"] == [] and page2["total"] == 2
    assert len(list_mine(client, teacher, limit=2, offset=0).json()["items"]) == 2


def test_mine_limit_and_offset_bounds(client, teacher):
    assert list_mine(client, teacher, limit=0).status_code == 422
    assert list_mine(client, teacher, limit=101).status_code == 422
    assert list_mine(client, teacher, offset=-1).status_code == 422
    assert list_mine(client, teacher, limit=100, offset=10**9).json() == {"items": [], "total": 0}


def test_mine_pages_do_not_overlap_or_skip(client, teacher, syllabus):
    ids = {create(client, teacher, syllabus, text=f"Q{i}?").json()["id"] for i in range(5)}
    seen = []
    for offset in (0, 2, 4):
        seen += [q["id"] for q in list_mine(client, teacher, limit=2, offset=offset).json()["items"]]
    assert len(seen) == 5 and set(seen) == ids


def test_mine_filters_chapter_topic_difficulty_and_subject(client, teacher, syllabus):
    a = create(client, teacher, syllabus, difficulty="easy").json()["id"]
    b = create(client, teacher, syllabus, chapter_id=syllabus.m2.id, topic_ids=[syllabus.topic["m2a"]],
               difficulty="hard").json()["id"]
    c = create(client, teacher, syllabus, chapter_id=syllabus.s1.id, topic_ids=[],
               difficulty="easy").json()["id"]

    def ids(**params):
        return {q["id"] for q in list_mine(client, teacher, **params).json()["items"]}

    assert ids() == {a, b, c}
    assert ids(difficulty="easy") == {a, c}
    assert ids(chapter_id=syllabus.m2.id) == {b}
    assert ids(subject_id=syllabus.maths.id) == {a, b}
    assert ids(subject_id=syllabus.science.id, chapter_id=syllabus.s1.id) == {c}
    assert ids(chapter_id=syllabus.m1.id, topic_ids=syllabus.topic["m1a"]) == {a}
    assert ids(chapter_id=syllabus.m1.id, topic_ids=syllabus.topic["m1b"]) == set()


def test_mine_with_bad_filters_is_4xx(client, teacher, syllabus):
    assert list_mine(client, teacher, chapter_id=999999).status_code == 422
    assert list_mine(client, teacher, subject_id=999999).status_code == 422
    assert list_mine(client, teacher, topic_ids=syllabus.topic["m1a"]).status_code == 422  # no chapter
    assert list_mine(client, teacher, difficulty="any").status_code == 422
    assert list_mine(client, teacher, mine="maybe").status_code == 422


def test_mine_empty_state_shape(client, teacher):
    assert list_mine(client, teacher).json() == {"items": [], "total": 0}


# ============================ generate / browse integration =======================
def test_edited_question_is_what_generate_returns(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    qid = create(client, teacher, syllabus, difficulty="easy").json()["id"]
    put(client, teacher, syllabus, qid, difficulty="hard", text="Edited hard?")
    base = {"class_id": str(room.id), "subject_id": syllabus.maths.id,
            "chapter_id": syllabus.m1.id, "count": 5}
    easy = client.post("/questions/generate", headers=teacher.headers, json={**base, "difficulty": "easy"})
    hard = client.post("/questions/generate", headers=teacher.headers, json={**base, "difficulty": "hard"})
    assert easy.json()["items"] == []
    assert [q["text"] for q in hard.json()["items"]] == ["Edited hard?"]
    assert hard.json()["items"][0]["source"] == "mine"


def test_edit_moving_chapter_moves_it_out_of_the_old_chapter_in_generate(
    client, teacher, syllabus, make_class
):
    room = make_class(teacher)
    qid = create(client, teacher, syllabus).json()["id"]
    put(client, teacher, syllabus, qid, chapter_id=syllabus.m2.id, topic_ids=[])
    base = {"class_id": str(room.id), "subject_id": syllabus.maths.id, "difficulty": "mixed", "count": 5}
    old = client.post("/questions/generate", headers=teacher.headers, json={**base, "chapter_id": syllabus.m1.id})
    new = client.post("/questions/generate", headers=teacher.headers, json={**base, "chapter_id": syllabus.m2.id})
    assert old.json()["items"] == []
    assert [q["id"] for q in new.json()["items"]] == [qid]


def test_own_question_in_browse_by_topic_filter(client, teacher, syllabus):
    qid = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m1b"]]).json()["id"]
    resp = client.get("/questions", headers=teacher.headers, params={
        "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id, "topic_ids": syllabus.topic["m1b"]})
    assert [q["id"] for q in resp.json()["items"]] == [qid]
    resp = client.get("/questions", headers=teacher.headers, params={
        "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id, "topic_ids": syllabus.topic["m1a"]})
    assert resp.json()["items"] == []


# ============================ bulk / isolation ====================================
def test_many_questions_by_two_teachers_stay_separate(client, teacher, teacher2, syllabus):
    a = {create(client, teacher, syllabus, text=f"A{i}?").json()["id"] for i in range(4)}
    b = {create(client, teacher2, syllabus, text=f"B{i}?").json()["id"] for i in range(4)}
    assert {q["id"] for q in list_mine(client, teacher).json()["items"]} == a
    assert {q["id"] for q in list_mine(client, teacher2).json()["items"]} == b
    for qid in a:
        assert client.delete(f"/questions/{qid}", headers=teacher2.headers).status_code == 404
    assert list_mine(client, teacher).json()["total"] == 4


def test_creating_requires_no_class_or_membership(client, teacher, syllabus):
    assert create(client, teacher, syllabus).status_code == 201
    assert count(models.ClassRoom) == 0


def test_write_endpoints_do_not_touch_tests_or_assignments(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    put(client, teacher, syllabus, qid, text="x?")
    client.delete(f"/questions/{qid}", headers=teacher.headers)
    assert count(models.Test) == 0 and count(models.TestQuestion) == 0
