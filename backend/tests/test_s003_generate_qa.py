"""S-003 QA gap tests (UC 23, POST /questions/generate).

Complements test_s003_generate.py (builder tests, not rewritten). Everything here is
about acceptance criteria / business rules the builder file does not pin down.
Random behaviour is only asserted through invariants (distinct, matching, within pool),
never through a specific order or pick, so nothing here is flaky.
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


def row_counts():
    with SessionLocal() as s:
        return {
            "questions": s.query(models.Question).count(),
            "question_topics": s.query(models.QuestionTopic).count(),
            "tests": s.query(models.Test).count(),
            "test_questions": s.query(models.TestQuestion).count(),
            "assignments": s.query(models.TestAssignment).count(),
            "audit": s.query(models.AuditLog).count(),
        }


# ---- Replace / exclude_ids -------------------------------------------------
def test_replace_ignores_unknown_and_foreign_exclude_ids(
    client, teacher, teacher2, syllabus, make_class, make_question
):
    room = make_class(teacher)
    pool = [make_question().id for _ in range(3)]
    theirs = make_question(owner=teacher2)  # teacher2's private question: not visible to us anyway
    junk = [str(uuid.uuid4()) for _ in range(5)]
    resp = gen(client, teacher, room, syllabus, count=3, exclude_ids=[theirs.id, *junk])
    assert resp.status_code == 200, resp.text
    assert set(ids(resp)) == set(pool)
    assert resp.json()["message"] is None


def test_replace_exclude_ids_exactly_50_ok_and_51_is_422(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question()
    fifty = [str(uuid.uuid4()) for _ in range(50)]
    assert gen(client, teacher, room, syllabus, count=1, exclude_ids=fifty).status_code == 200
    assert gen(client, teacher, room, syllabus, count=1, exclude_ids=fifty + [str(uuid.uuid4())]).status_code == 422


def test_replace_duplicate_exclude_ids_are_fine(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    a, b = make_question(), make_question()
    resp = gen(client, teacher, room, syllabus, count=1, exclude_ids=[a.id, a.id, a.id])
    assert resp.status_code == 200
    assert ids(resp) == [b.id]


def test_replace_result_matches_filters_and_never_repeats_current_set(
    client, teacher, syllabus, make_class, make_question
):
    room = make_class(teacher)
    hard = [make_question(difficulty="hard").id for _ in range(6)]
    for _ in range(4):
        make_question(difficulty="easy")
    current = hard[:3]
    for _ in range(5):  # repeat: the replacement is random, the invariants are not
        resp = gen(client, teacher, room, syllabus, difficulty="hard", count=1, exclude_ids=current)
        got = resp.json()["items"]
        assert len(got) == 1
        assert got[0]["id"] in hard[3:]
        assert got[0]["difficulty"] == "hard"


def test_replace_swaps_in_a_private_question_of_mine(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    shared = make_question()
    mine = make_question(owner=teacher)
    resp = gen(client, teacher, room, syllabus, count=1, exclude_ids=[shared.id])
    assert ids(resp) == [mine.id]
    assert resp.json()["items"][0]["source"] == "mine"


def test_replace_with_partial_result_uses_only_x_message_not_no_more(
    client, teacher, syllabus, make_class, make_question
):
    # exclude_ids non-empty but something comes back: it's the "short" message, not "No more"
    room = make_class(teacher)
    pool = [make_question().id for _ in range(3)]
    resp = gen(client, teacher, room, syllabus, count=5, exclude_ids=[pool[0]])
    body = resp.json()
    assert body["returned"] == 2
    assert body["message"] == "Only 2 questions match. Widen the filters or write your own."


def test_replace_with_mixed_respects_exclude(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {d: [make_question(difficulty=d).id for _ in range(2)] for d in ("easy", "medium", "hard")}
    current = pool["easy"] + pool["medium"]
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=1, exclude_ids=current)
    assert resp.json()["items"][0]["id"] in pool["hard"]


# ---- Message wording -------------------------------------------------------
def test_exact_message_texts(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    zero = gen(client, teacher, room, syllabus).json()
    assert zero["message"] == "No questions match. Widen the filters or write your own."

    make_question()
    one = gen(client, teacher, room, syllabus).json()  # singular wording
    assert one["message"] == "Only 1 question matches. Widen the filters or write your own."

    make_question()
    two = gen(client, teacher, room, syllabus).json()
    assert two["message"] == "Only 2 questions match. Widen the filters or write your own."

    exact = gen(client, teacher, room, syllabus, count=2).json()  # exactly as many as asked: no message
    assert exact["message"] is None and exact["returned"] == 2

    none_left = gen(client, teacher, room, syllabus, count=1, exclude_ids=[str(uuid.uuid4())]).json()
    assert none_left["message"] is None  # exclude of an unknown id still finds a question


def test_zero_matches_response_shape(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    body = gen(client, teacher, room, syllabus, count=7).json()
    assert body == {
        "items": [], "requested": 7, "returned": 0, "used_count": 0,
        "message": "No questions match. Widen the filters or write your own.",
    }


def test_no_more_matching_message_only_with_exclude_ids(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    only = make_question()
    body = gen(client, teacher, room, syllabus, count=1, exclude_ids=[only.id]).json()
    assert body["items"] == [] and body["message"] == "No more matching questions."
    # the same request without exclude_ids is not a "replace": it returns the question
    assert ids(gen(client, teacher, room, syllabus, count=1)) == [only.id]


# ---- Response shape --------------------------------------------------------
def test_items_carry_the_question_out_fields(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    q = make_question(topics=["m1a", "m1b"], correct="C", text="What is two plus two?")
    resp = gen(client, teacher, room, syllabus, count=1)
    assert resp.status_code == 200
    body = resp.json()
    assert (body["requested"], body["returned"], body["used_count"]) == (1, 1, 0)
    item = body["items"][0]
    assert set(item) == {
        "id", "type", "grade", "subject_id", "subject_name", "chapter_id", "chapter_name", "topics",
        "difficulty", "text", "options", "correct_key", "explanation", "source", "usage",
    }
    assert item["id"] == q.id and item["text"] == "What is two plus two?"
    assert item["type"] == "mcq" and item["difficulty"] == "medium"
    assert item["subject_id"] == syllabus.maths.id and item["subject_name"] == syllabus.maths.name
    assert item["chapter_id"] == syllabus.m1.id and item["chapter_name"] == syllabus.m1.name
    assert [o["key"] for o in item["options"]] == ["A", "B", "C", "D"]
    assert item["correct_key"] == "C"
    assert item["explanation"]
    assert {t["id"] for t in item["topics"]} == {syllabus.topic["m1a"], syllabus.topic["m1b"]}
    assert item["source"] == "bank" and item["usage"] is None


def test_response_has_no_secrets(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question()
    text = gen(client, teacher, room, syllabus).text.lower()
    for word in ("hashed_password", "access_token", "refresh_token", teacher.email.lower()):
        assert word not in text


# ---- Repeated "Generate again" --------------------------------------------
def test_generate_again_is_always_distinct_and_matching(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question(topics=["m1a"]).id for _ in range(15)}
    make_question(topics=["m1b"])              # wrong topic
    make_question(difficulty="hard", topics=["m1a"])  # wrong difficulty
    make_question(chapter=syllabus.m2)         # wrong chapter
    for _ in range(6):
        resp = gen(client, teacher, room, syllabus, count=8, topic_ids=[syllabus.topic["m1a"]])
        got = ids(resp)
        assert len(got) == 8 and len(set(got)) == 8
        assert set(got) <= pool
        assert {q["difficulty"] for q in resp.json()["items"]} == {"medium"}


def test_generate_again_never_returns_more_than_exist_or_duplicates_at_boundary(
    client, teacher, syllabus, make_class, make_question
):
    room = make_class(teacher)
    pool = {make_question().id for _ in range(12)}
    for _ in range(4):
        resp = gen(client, teacher, room, syllabus, count=50)
        got = ids(resp)
        assert sorted(got) == sorted(pool)  # all of them, each once
        assert resp.json()["message"].startswith("Only 12 questions match")


# ---- Topics (OR filter) ----------------------------------------------------
def test_topics_filter_is_or_across_chosen_topics(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    a = make_question(topics=["m1a"]).id
    b = make_question(topics=["m1b"]).id
    both = make_question(topics=["m1a", "m1b"]).id  # tagged with both: must appear once
    make_question(topics=["m1c"])
    make_question()  # untagged
    resp = gen(client, teacher, room, syllabus, topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]])
    got = ids(resp)
    assert sorted(got) == sorted([a, b, both])
    assert len(got) == len(set(got))


def test_topics_empty_list_means_no_topic_filter(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question(topics=["m1a"]).id, make_question().id, make_question(topics=["m1c"]).id}
    resp = gen(client, teacher, room, syllabus, topic_ids=[])
    assert set(ids(resp)) == pool


def test_topic_ids_with_duplicates_are_fine(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    want = make_question(topics=["m1a"]).id
    t = syllabus.topic["m1a"]
    resp = gen(client, teacher, room, syllabus, topic_ids=[t, t, t])
    assert resp.status_code == 200 and ids(resp) == [want]


@pytest.mark.parametrize("topic_key", ["m2a", "s1a"])
def test_topic_from_another_chapter_or_subject_is_422(client, teacher, syllabus, make_class, topic_key):
    room = make_class(teacher)
    resp = gen(client, teacher, room, syllabus, topic_ids=[syllabus.topic[topic_key]])
    assert resp.status_code == 422
    assert isinstance(resp.json()["detail"], str)


def test_one_good_topic_plus_one_foreign_topic_is_422(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question(topics=["m1a"])
    resp = gen(client, teacher, room, syllabus, topic_ids=[syllabus.topic["m1a"], syllabus.topic["m2a"]])
    assert resp.status_code == 422


@pytest.mark.parametrize("bad", [0, -5, 99999999, 99999999999])
def test_unknown_topic_ids_are_422_not_500(client, teacher, syllabus, make_class, bad):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, topic_ids=[bad]).status_code == 422


def test_topic_ids_wrong_type_is_422(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, topic_ids="1").status_code == 422
    assert gen(client, teacher, room, syllabus, topic_ids=["abc"]).status_code == 422


# ---- Mixed -----------------------------------------------------------------
@pytest.mark.parametrize("count", [1, 2, 3])
def test_mixed_small_counts(client, teacher, syllabus, make_class, make_question, count):
    room = make_class(teacher)
    for d in ("easy", "medium", "hard"):
        for _ in range(4):
            make_question(difficulty=d)
    for _ in range(3):  # random, so repeat
        resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=count)
        items = resp.json()["items"]
        assert len(items) == count and len({q["id"] for q in items}) == count
        spread = Counter(q["difficulty"] for q in items)
        assert max(spread.values()) == 1  # 1, 2 or 3 questions: all different difficulties


def test_mixed_when_only_one_difficulty_has_matches(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question(difficulty="easy").id for _ in range(5)}
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=8)
    body = resp.json()
    assert set(ids(resp)) == pool and body["returned"] == 5
    assert body["message"].startswith("Only 5 questions match")


def test_mixed_with_two_difficulties_only(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    for d in ("easy", "hard"):
        for _ in range(5):
            make_question(difficulty=d)
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=6)
    spread = Counter(q["difficulty"] for q in resp.json()["items"])
    assert spread == {"easy": 3, "hard": 3}


def test_mixed_returns_everything_when_fewer_than_asked(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = {make_question(difficulty=d).id for d in ("easy", "medium", "hard", "hard")}
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=10)
    assert set(ids(resp)) == pool and len(ids(resp)) == 4


def test_mixed_with_topic_filter_is_distinct(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    pool = set()
    for d in ("easy", "medium", "hard"):
        for _ in range(4):
            pool.add(make_question(difficulty=d, topics=["m1a", "m1b"]).id)
    make_question(difficulty="easy", topics=["m1c"])
    resp = gen(client, teacher, room, syllabus, difficulty="mixed", count=9,
               topic_ids=[syllabus.topic["m1a"], syllabus.topic["m1b"]])
    got = ids(resp)
    assert len(got) == 9 and len(set(got)) == 9 and set(got) <= pool


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_each_single_difficulty_returns_only_that_difficulty(
    client, teacher, syllabus, make_class, make_question, difficulty
):
    room = make_class(teacher)
    for d in ("easy", "medium", "hard"):
        for _ in range(3):
            make_question(difficulty=d)
    resp = gen(client, teacher, room, syllabus, difficulty=difficulty, count=10)
    assert {q["difficulty"] for q in resp.json()["items"]} == {difficulty}
    assert resp.json()["returned"] == 3


@pytest.mark.parametrize("difficulty", ["Hard", "MIXED", "", None, 1, "any"])
def test_difficulty_must_be_exact_lowercase_value(client, teacher, syllabus, make_class, difficulty):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, difficulty=difficulty).status_code == 422


# ---- Grade comes from the class -------------------------------------------
def test_grade_comes_from_the_class_for_a_higher_grade_class(client, teacher, syllabus, make_class, make_question):
    room8 = make_class(teacher, grade=8)
    q8 = make_question(chapter=syllabus.c8)
    make_question()  # grade 6 maths chapter question: must not leak into a class 8 request
    ok = client.post("/questions/generate", headers=teacher.headers, json={
        "class_id": str(room8.id), "subject_id": syllabus.sci8.id, "chapter_id": syllabus.c8.id,
        "difficulty": "medium", "count": 5})
    assert ok.status_code == 200 and ids(ok) == [q8.id]
    # the grade 6 subject, perfectly valid for a grade 6 class, is refused for the grade 8 class
    assert gen(client, teacher, room8, syllabus).status_code == 422
    assert gen(client, teacher, room8, syllabus, subject_id=syllabus.science.id,
               chapter_id=syllabus.s1.id).status_code == 422


def test_same_subject_works_for_grade6_class_but_not_grade8_class(
    client, teacher, syllabus, make_class, make_question
):
    make_question()
    room6 = make_class(teacher, grade=6)
    room8 = make_class(teacher, grade=8)
    assert gen(client, teacher, room6, syllabus).status_code == 200
    resp = gen(client, teacher, room8, syllabus)
    assert resp.status_code == 422
    assert "Class 6" in resp.json()["detail"] and "Class 8" in resp.json()["detail"]


def test_client_cannot_override_the_grade(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher, grade=6)
    make_question()
    # an extra "grade" field is not part of the contract and must not change anything
    resp = gen(client, teacher, room, syllabus, grade=8)
    assert resp.status_code == 200 and resp.json()["returned"] == 1
    resp = gen(client, teacher, room, syllabus, subject_id=syllabus.sci8.id, chapter_id=syllabus.c8.id, grade=8)
    assert resp.status_code == 422


@pytest.mark.parametrize("bad", [0, -1, 99999999, 99999999999])
def test_unknown_subject_and_chapter_ids_422(client, teacher, syllabus, make_class, bad):
    room = make_class(teacher)
    assert gen(client, teacher, room, syllabus, subject_id=bad).status_code == 422
    assert gen(client, teacher, room, syllabus, chapter_id=bad).status_code == 422


def test_chapter_of_another_subject_same_grade_is_422(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    make_question(chapter=syllabus.s1)
    # Science chapter with the Maths subject: both grade 6, but not a match
    assert gen(client, teacher, room, syllabus, chapter_id=syllabus.s1.id).status_code == 422


# ---- Visibility ------------------------------------------------------------
def test_own_soft_deleted_question_is_never_returned(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    live = make_question(owner=teacher)
    make_question(owner=teacher, deleted=True)
    make_question(deleted=True)
    for _ in range(3):
        assert ids(gen(client, teacher, room, syllabus)) == [live.id]


def test_other_teachers_private_questions_are_never_returned(
    client, teacher, teacher2, syllabus, make_class, make_question
):
    room = make_class(teacher)
    shared = make_question()
    for _ in range(5):
        make_question(owner=teacher2)
    for _ in range(3):
        assert ids(gen(client, teacher, room, syllabus)) == [shared.id]
    # and the other way round: teacher2 sees their own, not teacher's
    mine = make_question(owner=teacher)
    room2 = make_class(teacher2)
    got = set(ids(gen(client, teacher2, room2, syllabus, count=50)))
    assert mine.id not in got and shared.id in got and len(got) == 6


def test_a_private_question_is_not_generated_for_another_teachers_class_id(
    client, teacher, teacher2, syllabus, make_class, make_question
):
    make_question(owner=teacher)
    room2 = make_class(teacher2)
    # teacher cannot ask against teacher2's class to get a different view
    assert gen(client, teacher, room2, syllabus).status_code == 404


# ---- Class id handling -----------------------------------------------------
@pytest.mark.parametrize("bad", ["abc", "123", "", "00000000-0000-0000-0000-00000000000g", None, 5])
def test_malformed_class_id_is_422_not_500(client, teacher, syllabus, bad):
    resp = client.post("/questions/generate", headers=teacher.headers, json={
        "class_id": bad, "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
        "difficulty": "easy", "count": 5})
    assert resp.status_code == 422


def test_nil_and_unknown_class_uuid_are_404(client, teacher, syllabus):
    for cid in ("00000000-0000-0000-0000-000000000000", str(uuid.uuid4())):
        resp = client.post("/questions/generate", headers=teacher.headers, json={
            "class_id": cid, "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
            "difficulty": "easy", "count": 5})
        assert resp.status_code == 404


def test_students_class_id_and_membership_do_not_grant_access(
    client, teacher, student, syllabus, make_class, join_class
):
    room = make_class(teacher)
    join_class(student, room)
    assert gen(client, student, room, syllabus).status_code == 403


def test_other_teachers_class_404_body_does_not_reveal_class(client, teacher, teacher2, syllabus, make_class):
    room = make_class(teacher2, name="Secret Class Name")
    resp = gen(client, teacher, room, syllabus)
    assert resp.status_code == 404
    unknown = gen(client, teacher, type("R", (), {"id": uuid.uuid4()}), syllabus)
    assert resp.json() == unknown.json()  # same body: can't tell "exists" from "doesn't"
    assert "Secret" not in resp.text


# ---- Required fields / bad bodies -----------------------------------------
@pytest.mark.parametrize("missing", ["class_id", "subject_id", "chapter_id", "difficulty", "count"])
def test_missing_required_field_is_422(client, teacher, syllabus, make_class, missing):
    room = make_class(teacher)
    body = {
        "class_id": str(room.id), "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
        "difficulty": "easy", "count": 5,
    }
    del body[missing]
    resp = client.post("/questions/generate", json=body, headers=teacher.headers)
    assert resp.status_code == 422


def test_empty_body_and_non_json_are_422(client, teacher):
    assert client.post("/questions/generate", json={}, headers=teacher.headers).status_code == 422
    resp = client.post("/questions/generate", content=b"not json", headers={
        **teacher.headers, "Content-Type": "application/json"})
    assert resp.status_code == 422


@pytest.mark.parametrize("count", [5.5, 0.5, True, "", "5.5", 10**12])
def test_count_odd_values_are_not_500(client, teacher, syllabus, make_class, count):
    room = make_class(teacher)
    resp = gen(client, teacher, room, syllabus, count=count)
    assert resp.status_code in (200, 422)  # never 500
    if count in (5.5, 0.5, "", "5.5", 10**12):
        assert resp.status_code == 422


def test_get_on_generate_is_405_and_bad_token_is_401(client, teacher, syllabus, make_class):
    room = make_class(teacher)
    assert client.get("/questions/generate", headers=teacher.headers).status_code == 405
    resp = client.post("/questions/generate", headers={"Authorization": "Bearer nope"}, json={
        "class_id": str(room.id), "subject_id": syllabus.maths.id, "chapter_id": syllabus.m1.id,
        "difficulty": "easy", "count": 5})
    assert resp.status_code == 401


# ---- Rule 4: generating saves nothing -------------------------------------
def test_generate_writes_no_rows_anywhere(client, teacher, syllabus, make_class, make_question, join_class, student):
    room = make_class(teacher)
    join_class(student, room)
    for d in ("easy", "medium", "hard"):
        for _ in range(3):
            make_question(difficulty=d, topics=["m1a"])
    before = row_counts()
    for kwargs in (
        {}, {"difficulty": "mixed"}, {"count": 1, "exclude_ids": [str(uuid.uuid4())]},
        {"topic_ids": [syllabus.topic["m1a"]]}, {"count": 50},
    ):
        assert gen(client, teacher, room, syllabus, **kwargs).status_code == 200
    # failed requests write nothing either
    assert gen(client, teacher, room, syllabus, count=0).status_code == 422
    assert gen(client, student, room, syllabus).status_code == 403
    assert row_counts() == before


def test_generate_does_not_modify_questions(client, teacher, syllabus, make_class, make_question):
    room = make_class(teacher)
    q = make_question()
    with SessionLocal() as s:
        snap = s.query(models.Question).filter(models.Question.id == q.id).one()
        before = (snap.text, snap.body, snap.explanation, snap.difficulty, snap.deleted_at, snap.owner_id)
    gen(client, teacher, room, syllabus)
    with SessionLocal() as s:
        snap = s.query(models.Question).filter(models.Question.id == q.id).one()
        after = (snap.text, snap.body, snap.explanation, snap.difficulty, snap.deleted_at, snap.owner_id)
    assert before == after


# ---- Known gaps (documented, not bugs) -------------------------------------
def test_known_gap_used_count_is_always_zero_until_s010(client, teacher, syllabus, make_class, make_question):
    """KNOWN_ISSUES #26: no unused-first ordering yet. Update/remove when S-010 lands."""
    room = make_class(teacher)
    for _ in range(3):
        make_question()
    body = gen(client, teacher, room, syllabus).json()
    assert body["used_count"] == 0
    assert all(q["usage"] is None for q in body["items"])
