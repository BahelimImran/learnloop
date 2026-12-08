"""S-002: teacher writes their own MCQ (UC 22). POST/PUT/DELETE /questions.

Named after the D-001 test plan; extra edge cases at the end. Test creation is still
503 until S-004, so the snapshot tests insert a test + test_questions row directly,
the way S-004 will (ADR-002).
"""
import uuid

import pytest

from app import models
from app.database import SessionLocal


def payload(syllabus, **extra):
    body = {
        "chapter_id": syllabus.m1.id,
        "topic_ids": [syllabus.topic["m1a"]],
        "difficulty": "easy",
        "text": "What is 3 + 4?",
        "options": ["6", "7", "8", "9"],
        "correct_index": 1,
        "explanation": "3 + 4 = 7.",
        **extra,
    }
    return body


def create(client, user, syllabus, **extra):
    return client.post("/questions", json=payload(syllabus, **extra), headers=user.headers)


def list_mine(client, user, **params):
    return client.get("/questions", params={"mine": "true", **params}, headers=user.headers)


def snapshot_into_test(teacher, make_class, syllabus, question_id):
    """Copy a bank question into a new test, as S-004's POST /test/create will."""
    room = make_class(teacher)
    with SessionLocal() as s:
        q = s.get(models.Question, question_id)
        test = models.Test(title="Unit test", class_id=room.id, subject_id=syllabus.maths.id)
        s.add(test)
        s.flush()
        tq = models.TestQuestion(
            test_id=test.id, position=1, source_question_id=q.id, type=q.type,
            chapter_id=q.chapter_id, chapter_name=syllabus.m1.name,
            topics=[{"id": t.id, "name": t.name} for t in q.topics],
            difficulty=q.difficulty, text=q.text, body=q.body, explanation=q.explanation,
        )
        s.add(tq)
        s.commit()
        return tq.id


def snapshot(tq_id):
    with SessionLocal() as s:
        tq = s.get(models.TestQuestion, tq_id)
        return tq.text, tq.body, tq.explanation, tq.source_question_id


def count_questions():
    with SessionLocal() as s:
        return s.query(models.Question).count()


# --------------------------- D-001 test plan ---------------------------------
def test_create_own_mcq_listed_as_mine(client, teacher, syllabus, audit_rows):
    resp = create(client, teacher, syllabus)
    assert resp.status_code == 201, resp.text
    q = resp.json()
    assert q["source"] == "mine"
    assert q["grade"] == 6 and q["subject_id"] == syllabus.maths.id
    assert q["chapter_id"] == syllabus.m1.id and q["difficulty"] == "easy"
    assert [o["text"] for o in q["options"]] == ["6", "7", "8", "9"]
    assert [o["key"] for o in q["options"]] == ["A", "B", "C", "D"]
    assert q["correct_key"] == "B" and q["explanation"] == "3 + 4 = 7."
    assert [t["id"] for t in q["topics"]] == [syllabus.topic["m1a"]]

    listed = list_mine(client, teacher).json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == q["id"]
    assert listed["items"][0]["source"] == "mine"
    assert audit_rows("QUESTION_CREATED") == [(teacher.email, f"question={q['id']}")]


def test_create_mcq_three_options_422(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, options=["1", "2", "3"], correct_index=0)
    assert resp.status_code == 422
    assert "Exactly 4 options" in resp.text
    assert count_questions() == 0


def test_create_mcq_duplicate_options_422(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, options=["Seven", "8", " seven ", "9"])
    assert resp.status_code == 422
    assert "appears twice" in resp.text
    assert count_questions() == 0


def test_create_mcq_no_correct_422(client, teacher, syllabus):
    body = payload(syllabus)
    del body["correct_index"]
    resp = client.post("/questions", json=body, headers=teacher.headers)
    assert resp.status_code == 422
    assert count_questions() == 0


def test_edit_other_teachers_question_404(client, teacher, teacher2, syllabus, make_question):
    theirs = make_question(owner=teacher2)
    resp = client.put(f"/questions/{theirs.id}", json=payload(syllabus), headers=teacher.headers)
    assert resp.status_code == 404
    resp = client.delete(f"/questions/{theirs.id}", headers=teacher.headers)
    assert resp.status_code == 404
    with SessionLocal() as s:
        row = s.get(models.Question, theirs.id)
        assert row.text == theirs.text and row.deleted_at is None


def test_edit_shared_question_404(client, teacher, syllabus, make_question):
    shared = make_question()
    resp = client.put(f"/questions/{shared.id}", json=payload(syllabus), headers=teacher.headers)
    assert resp.status_code == 404
    assert client.delete(f"/questions/{shared.id}", headers=teacher.headers).status_code == 404


def test_edit_does_not_change_existing_test(client, teacher, syllabus, make_class, audit_rows):
    qid = create(client, teacher, syllabus).json()["id"]
    tq_id = snapshot_into_test(teacher, make_class, syllabus, qid)
    before = snapshot(tq_id)

    resp = client.put(
        f"/questions/{qid}",
        json=payload(syllabus, text="What is 5 + 5?", options=["9", "10", "11", "12"],
                     explanation="5 + 5 = 10."),
        headers=teacher.headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["text"] == "What is 5 + 5?"
    assert snapshot(tq_id) == before
    assert before[0] == "What is 3 + 4?"
    assert audit_rows("QUESTION_UPDATED") == [(teacher.email, f"question={qid}")]


def test_delete_hides_from_bank_keeps_test(client, teacher, syllabus, make_class, audit_rows):
    qid = create(client, teacher, syllabus).json()["id"]
    tq_id = snapshot_into_test(teacher, make_class, syllabus, qid)
    before = snapshot(tq_id)

    resp = client.delete(f"/questions/{qid}", headers=teacher.headers)
    assert resp.status_code == 204 and resp.content == b""

    assert list_mine(client, teacher).json()["total"] == 0
    browse = client.get(
        "/questions",
        params={"subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id},
        headers=teacher.headers,
    ).json()
    assert qid not in {q["id"] for q in browse["items"]}
    assert snapshot(tq_id) == before and before[3] == qid  # link kept (soft delete)
    assert audit_rows("QUESTION_DELETED") == [(teacher.email, f"question={qid}")]


# --------------------------- edge cases --------------------------------------
@pytest.mark.parametrize("role", ["student", "admin"])
def test_write_endpoints_other_roles_403(client, make_user, make_question, syllabus, role):
    user = make_user(role)
    q = make_question()
    assert create(client, user, syllabus).status_code == 403
    assert client.put(f"/questions/{q.id}", json=payload(syllabus), headers=user.headers).status_code == 403
    assert client.delete(f"/questions/{q.id}", headers=user.headers).status_code == 403
    assert count_questions() == 1


def test_write_endpoints_need_login(client, syllabus, make_question):
    q = make_question()
    assert client.post("/questions", json=payload(syllabus)).status_code == 401
    assert client.put(f"/questions/{q.id}", json=payload(syllabus)).status_code == 401
    assert client.delete(f"/questions/{q.id}").status_code == 401


def test_own_question_private_to_owner(client, teacher, teacher2, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    params = {"subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id}
    theirs = client.get("/questions", params=params, headers=teacher2.headers).json()
    assert qid not in {q["id"] for q in theirs["items"]}
    assert list_mine(client, teacher2).json()["total"] == 0
    mine = client.get("/questions", params=params, headers=teacher.headers).json()
    assert qid in {q["id"] for q in mine["items"]}


def test_own_question_appears_in_generate(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    qid = create(client, teacher, syllabus).json()["id"]
    resp = client.post(
        "/questions/generate",
        json={"class_id": str(room.id), "subject_id": syllabus.maths.id,
              "chapter_id": syllabus.m1.id, "difficulty": "easy", "count": 5},
        headers=teacher.headers,
    )
    assert resp.status_code == 200
    assert [q["id"] for q in resp.json()["items"]] == [qid]


@pytest.mark.parametrize(
    "field, value",
    [
        ("text", "   "),
        ("text", "x" * 1001),
        ("explanation", ""),
        ("explanation", "  "),
        ("options", ["6", "", "8", "9"]),
        ("options", ["6", "   ", "8", "9"]),
        ("options", ["6", "7", "8", "9", "10"]),
        ("options", ["6", "x" * 301, "8", "9"]),
        ("correct_index", 4),
        ("correct_index", -1),
        ("difficulty", "mixed"),
        ("topic_ids", list(range(1, 12))),
    ],
)
def test_create_validation_422(client, teacher, syllabus, field, value):
    resp = create(client, teacher, syllabus, **{field: value})
    assert resp.status_code == 422, resp.text
    assert count_questions() == 0


def test_create_trims_whitespace(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, text="  Why?  ", options=[" a ", "b", "c", "d"],
                  explanation=" Because. ")
    q = resp.json()
    assert resp.status_code == 201
    assert q["text"] == "Why?" and q["explanation"] == "Because."
    assert q["options"][0]["text"] == "a"


def test_create_unknown_chapter_422(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, chapter_id=999999, topic_ids=[])
    assert resp.status_code == 422 and "doesn't exist" in resp.text
    assert count_questions() == 0


def test_create_topic_from_other_chapter_422(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, topic_ids=[syllabus.topic["m2a"]])
    assert resp.status_code == 422 and "isn't part of this chapter" in resp.text
    assert count_questions() == 0


def test_create_any_grade_chapter_without_topics(client, teacher, syllabus):
    resp = create(client, teacher, syllabus, chapter_id=syllabus.c8.id, topic_ids=[])
    assert resp.status_code == 201, resp.text
    q = resp.json()
    assert q["grade"] == 8 and q["subject_id"] == syllabus.sci8.id and q["topics"] == []


def test_create_duplicate_topic_ids_deduped(client, teacher, syllabus):
    t = syllabus.topic["m1a"]
    resp = create(client, teacher, syllabus, topic_ids=[t, t])
    assert resp.status_code == 201, resp.text
    assert [x["id"] for x in resp.json()["topics"]] == [t]


def test_edit_changes_chapter_topics_and_answer(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = client.put(
        f"/questions/{qid}",
        json=payload(syllabus, chapter_id=syllabus.m2.id, topic_ids=[syllabus.topic["m2a"]],
                     difficulty="hard", correct_index=3),
        headers=teacher.headers,
    )
    assert resp.status_code == 200, resp.text
    q = resp.json()
    assert q["id"] == qid and q["chapter_id"] == syllabus.m2.id and q["difficulty"] == "hard"
    assert [t["id"] for t in q["topics"]] == [syllabus.topic["m2a"]]
    assert q["correct_key"] == "D"
    with SessionLocal() as s:
        rows = s.query(models.QuestionTopic).filter_by(question_id=qid).all()
        assert [r.topic_id for r in rows] == [syllabus.topic["m2a"]]


def test_edit_invalid_body_changes_nothing(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    resp = client.put(
        f"/questions/{qid}", json=payload(syllabus, topic_ids=[syllabus.topic["s1a"]]),
        headers=teacher.headers,
    )
    assert resp.status_code == 422
    with SessionLocal() as s:
        row = s.get(models.Question, qid)
        assert row.text == "What is 3 + 4?" and [t.id for t in row.topics] == [syllabus.topic["m1a"]]


def test_edit_or_delete_deleted_question_404(client, teacher, syllabus):
    qid = create(client, teacher, syllabus).json()["id"]
    assert client.delete(f"/questions/{qid}", headers=teacher.headers).status_code == 204
    assert client.delete(f"/questions/{qid}", headers=teacher.headers).status_code == 404
    resp = client.put(f"/questions/{qid}", json=payload(syllabus), headers=teacher.headers)
    assert resp.status_code == 404


def test_my_questions_newest_first(client, teacher, syllabus):
    first = create(client, teacher, syllabus, text="First?").json()["id"]
    second = create(client, teacher, syllabus, text="Second?").json()["id"]
    assert [q["id"] for q in list_mine(client, teacher).json()["items"]] == [second, first]


def test_unknown_and_malformed_ids(client, teacher, syllabus):
    missing = uuid.uuid4()
    assert client.put(f"/questions/{missing}", json=payload(syllabus), headers=teacher.headers).status_code == 404
    assert client.delete(f"/questions/{missing}", headers=teacher.headers).status_code == 404
    assert client.put("/questions/not-a-uuid", json=payload(syllabus), headers=teacher.headers).status_code == 422
    assert client.delete("/questions/not-a-uuid", headers=teacher.headers).status_code == 422
