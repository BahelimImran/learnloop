"""S-004 QA: build a test from selected questions (UC 15) and assign it (UC 16).

Adds to the builder's tests/test_s004_tests.py (not duplicated here). Organised by the
story's acceptance criteria (AC), business rules (BR) and "never a 500" probes.
"""
import uuid
from datetime import datetime, timezone

import pytest

from app import models
from app.database import SessionLocal


# ------------------------------- helpers ------------------------------------
def create_test(client, user, class_id, subject_id, question_ids, title="QA test"):
    return client.post(
        "/test/create",
        json={
            "class_id": str(class_id), "title": title, "subject_id": subject_id,
            "question_ids": [str(q) for q in question_ids],
        },
        headers=user.headers if user else {},
    )


def assign(client, user, test_id, student_ids):
    return client.post(
        "/test/assign",
        json={"test_id": str(test_id), "student_ids": [str(s) for s in student_ids]},
        headers=user.headers if user else {},
    )


def count(model, **filters):
    with SessionLocal() as s:
        return s.query(model).filter_by(**filters).count()


def ready(client, teacher, make_class, syllabus, make_question, n=2, **class_kwargs):
    room = make_class(teacher, **class_kwargs)
    qs = [make_question() for _ in range(n)]
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q.id for q in qs])
    assert resp.status_code == 201, resp.text
    return room, qs, resp.json()


def students(make_user, join_class, room, n):
    out = []
    for _ in range(n):
        st = make_user("student")
        join_class(st, room)
        out.append(st)
    return out


# =============================== UC 15: create ===============================
def test_ac_seven_of_ten_ticked_exactly_those_in_order_with_texts(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    pool = [make_question(text=f"Pool question number {i}?") for i in range(10)]
    order = [6, 3, 0, 9, 1, 8, 5]
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [pool[i].id for i in order])
    assert resp.status_code == 201, resp.text
    qs = resp.json()["questions"]
    assert [q["text"] for q in qs] == [pool[i].text for i in order]
    assert [q["position"] for q in qs] == [1, 2, 3, 4, 5, 6, 7]
    left_out = {str(pool[i].id) for i in (2, 4, 7)}
    assert not left_out & {q["source_question_id"] for q in qs}


def test_br1_exactly_one_and_exactly_fifty_questions_ok(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    one = make_question()
    assert create_test(client, teacher, room.id, syllabus.maths.id, [one.id]).status_code == 201
    fifty = [make_question() for _ in range(50)]
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q.id for q in fifty])
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["question_count"] == 50
    assert [q["position"] for q in body["questions"]] == list(range(1, 51))
    assert [q["source_question_id"] for q in body["questions"]] == [str(q.id) for q in fifty]


def test_br1_fifty_one_questions_422_and_nothing_saved(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    real = [make_question() for _ in range(51)]
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q.id for q in real])
    assert resp.status_code == 422
    assert count(models.Test) == 0 and count(models.TestQuestion) == 0


@pytest.mark.parametrize("title", ["", "   ", "\t\n", "x" * 201])
def test_bad_titles_422(client, teacher, make_class, syllabus, make_question, title):
    room = make_class(teacher)
    q = make_question()
    assert create_test(client, teacher, room.id, syllabus.maths.id, [q.id], title=title).status_code == 422
    assert count(models.Test) == 0


def test_title_200_chars_ok_and_inner_spaces_kept(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q.id], title="  " + "a" * 200 + "  ")
    assert resp.status_code == 201, resp.text
    assert resp.json()["title"] == "a" * 200
    q2 = make_question()
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q2.id], title="Unit 1:  Fractions हिंदी \U0001F600")
    assert resp.status_code == 201, resp.text
    assert resp.json()["title"] == "Unit 1:  Fractions हिंदी \U0001F600"


def test_nul_character_in_title_422_not_500(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [q.id], title="Bad\u0000title")
    assert resp.status_code == 422
    raw = client.post(
        "/test/create", headers={**teacher.headers, "Content-Type": "application/json"},
        content=('{"class_id": "%s", "title": "a\\u0000b", "subject_id": %d, "question_ids": ["%s"]}'
                 % (room.id, syllabus.maths.id, q.id)).encode(),
    )
    assert raw.status_code == 422
    assert count(models.Test) == 0


def test_lone_surrogate_in_title_422_not_500(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    raw = client.post(
        "/test/create", headers={**teacher.headers, "Content-Type": "application/json"},
        content=('{"class_id": "%s", "title": "a\\ud800b", "subject_id": %d, "question_ids": ["%s"]}'
                 % (room.id, syllabus.maths.id, q.id)).encode(),
    )
    assert raw.status_code == 422
    assert count(models.Test) == 0


def test_duplicate_ids_differing_only_in_case_422(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    resp = client.post("/test/create", headers=teacher.headers, json={
        "class_id": str(room.id), "title": "t", "subject_id": syllabus.maths.id,
        "question_ids": [str(q.id), str(q.id).upper()],
    })
    assert resp.status_code == 422
    assert count(models.Test) == 0


def test_unusable_ids_do_not_leak_why(client, teacher, teacher2, make_class, syllabus, make_question):
    """Unknown, soft-deleted, another teacher's private and wrong-subject all answer identically."""
    room = make_class(teacher)
    cases = {
        "unknown": uuid.uuid4(),
        "deleted_own": make_question(owner=teacher, deleted=True).id,
        "deleted_shared": make_question(deleted=True).id,
        "foreign_private": make_question(owner=teacher2).id,
        "wrong_subject": make_question(chapter=syllabus.s1).id,
    }
    for name, qid in cases.items():
        resp = create_test(client, teacher, room.id, syllabus.maths.id, [qid])
        assert resp.status_code == 422, name
        assert resp.json()["detail"] == f"These questions can't be used: {qid}", name
    assert count(models.Test) == 0


def test_one_bad_id_rejects_whole_create_nothing_saved(client, teacher, make_class, syllabus, make_question, audit_rows):
    room = make_class(teacher)
    good = [make_question() for _ in range(3)]
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [good[0].id, uuid.uuid4(), good[1].id, good[2].id])
    assert resp.status_code == 422
    assert count(models.Test) == 0 and count(models.TestQuestion) == 0
    assert audit_rows("TEST_CREATED") == []


def test_question_with_corrupt_body_is_unusable_not_500(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    bad = make_question()
    with SessionLocal() as s:
        q = s.get(models.Question, bad.id)
        q.body = {"options": [{"key": "A", "text": "only one"}], "correct": "Z"}
        s.commit()
    resp = create_test(client, teacher, room.id, syllabus.maths.id, [bad.id])
    assert resp.status_code == 422
    assert resp.json()["detail"] == f"These questions can't be used: {bad.id}"


@pytest.mark.parametrize("bad_id", ["nope", "123", "", "0000", "g" * 36])
def test_malformed_question_uuid_422(client, teacher, make_class, syllabus, bad_id):
    room = make_class(teacher)
    resp = client.post("/test/create", headers=teacher.headers, json={
        "class_id": str(room.id), "title": "t", "subject_id": syllabus.maths.id, "question_ids": [bad_id],
    })
    assert resp.status_code == 422


def test_malformed_class_uuid_and_bad_bodies_422(client, teacher, syllabus, make_question):
    q = make_question()
    base = {"title": "t", "subject_id": syllabus.maths.id, "question_ids": [str(q.id)]}
    for body in (
        {**base, "class_id": "nope"},
        {**base},  # class_id missing
        {"class_id": str(uuid.uuid4()), "subject_id": syllabus.maths.id, "question_ids": [str(q.id)]},  # no title
        {"class_id": str(uuid.uuid4()), "title": "t", "question_ids": [str(q.id)]},  # no subject
        {"class_id": str(uuid.uuid4()), "title": "t", "subject_id": syllabus.maths.id},  # no questions
        {**base, "class_id": str(uuid.uuid4()), "question_ids": None},
        {**base, "class_id": str(uuid.uuid4()), "question_ids": str(q.id)},
        {**base, "class_id": str(uuid.uuid4()), "title": 123},
        {**base, "class_id": str(uuid.uuid4()), "title": None},
        {**base, "class_id": str(uuid.uuid4()), "subject_id": "maths"},
        {**base, "class_id": str(uuid.uuid4()), "subject_id": 1.5},
        {},
    ):
        resp = client.post("/test/create", headers=teacher.headers, json=body)
        assert resp.status_code == 422, body
    assert client.post("/test/create", headers=teacher.headers, content=b"not json").status_code == 422
    assert client.post("/test/create", headers=teacher.headers).status_code == 422


@pytest.mark.parametrize("subject_id", [0, -1, 2**31, 2**40, 2**70])
def test_odd_subject_ids_are_422_not_500(client, teacher, make_class, syllabus, make_question, subject_id):
    room = make_class(teacher)
    q = make_question()
    resp = create_test(client, teacher, room.id, subject_id, [q.id])
    assert resp.status_code == 422, resp.text
    assert count(models.Test) == 0


def test_create_unknown_and_nil_class_404(client, teacher, syllabus, make_question):
    q = make_question()
    assert create_test(client, teacher, uuid.uuid4(), syllabus.maths.id, [q.id]).status_code == 404
    assert create_test(client, teacher, uuid.UUID(int=0), syllabus.maths.id, [q.id]).status_code == 404


def test_create_other_teachers_class_404_same_body_as_unknown_class(client, teacher, teacher2, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    foreign = create_test(client, teacher2, room.id, syllabus.maths.id, [q.id])
    unknown = create_test(client, teacher2, uuid.uuid4(), syllabus.maths.id, [q.id])
    assert foreign.status_code == unknown.status_code == 404
    assert foreign.json() == unknown.json()


def test_br1_grade_comes_from_classroom(client, teacher, make_class, syllabus, make_question):
    room8 = make_class(teacher, grade=8, name="Eight")
    q8 = make_question(chapter=syllabus.c8)
    ok = create_test(client, teacher, room8.id, syllabus.sci8.id, [q8.id])
    assert ok.status_code == 201, ok.text
    assert ok.json()["subject_name"] == "Test Science 8"
    # a Class 6 subject in a Class 8 room is refused
    q6 = make_question()
    bad = create_test(client, teacher, room8.id, syllabus.maths.id, [q6.id])
    assert bad.status_code == 422 and bad.json()["detail"] == "This subject isn't for Class 8"
    # a client-sent grade can't override the classroom's grade
    extra = client.post("/test/create", headers=teacher.headers, json={
        "class_id": str(room8.id), "title": "t2", "subject_id": syllabus.maths.id,
        "question_ids": [str(q6.id)], "grade": 6,
    })
    assert extra.status_code == 422


def test_create_response_never_leaks_secrets(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    text = create_test(client, teacher, room.id, syllabus.maths.id, [q.id]).text.lower()
    for word in ("hashed_password", "access_token", "refresh_token", teacher.email.lower()):
        assert word not in text


def test_two_tests_may_reuse_the_same_question(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    a = create_test(client, teacher, room.id, syllabus.maths.id, [q.id], title="A")
    b = create_test(client, teacher, room.id, syllabus.maths.id, [q.id], title="B")
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] != b.json()["id"]
    assert a.json()["questions"][0]["id"] != b.json()["questions"][0]["id"]


def test_audit_written_only_for_successful_create(client, teacher, teacher2, make_class, syllabus, make_question, audit_rows):
    room = make_class(teacher)
    q = make_question()
    create_test(client, teacher, room.id, syllabus.maths.id, [])  # 422
    create_test(client, teacher2, room.id, syllabus.maths.id, [q.id])  # 404
    assert audit_rows("TEST_CREATED") == []
    ok = create_test(client, teacher, room.id, syllabus.maths.id, [q.id]).json()
    assert audit_rows("TEST_CREATED") == [(teacher.email, f"test={ok['id']} questions=1")]


# ------------------------------ snapshot (BR2) --------------------------------
def test_ac_snapshot_survives_shared_bank_edit_soft_delete_and_topic_rename(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    shared = make_question(topics=("m1a",), difficulty="easy", text="Original shared text?")
    test = create_test(client, teacher, room.id, syllabus.maths.id, [shared.id]).json()
    with SessionLocal() as s:  # an admin-style edit of the shared bank row, plus renames
        q = s.get(models.Question, shared.id)
        q.text = "Changed text?"
        q.explanation = "Changed explanation"
        q.difficulty = models.Difficulty.hard
        q.body = {"options": [{"key": k, "text": f"new {k}"} for k in "ABCD"], "correct": "D"}
        q.chapter_id = syllabus.m2.id
        s.get(models.Topic, syllabus.topic["m1a"]).name = "Renamed topic"
        s.get(models.Chapter, syllabus.m1.id).name = "Renamed chapter"
        s.commit()
    got = client.get(f"/test/{test['id']}", headers=teacher.headers).json()["questions"][0]
    assert got["text"] == "Original shared text?"
    assert got["correct_key"] == "B" and got["difficulty"] == "easy"
    assert got["explanation"].startswith("Because of Original shared")
    assert got["chapter_name"] == "M-One"
    assert [t["name"] for t in got["topics"]] == ["M1 Alpha"]
    assert all(o["text"].startswith("Original sha") for o in got["options"])


def test_snapshot_survives_soft_delete_and_hard_delete_of_source(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    a, b = make_question(), make_question()
    test = create_test(client, teacher, room.id, syllabus.maths.id, [a.id, b.id]).json()
    with SessionLocal() as s:
        s.get(models.Question, a.id).deleted_at = datetime.now(timezone.utc)
        s.commit()
    got = client.get(f"/test/{test['id']}", headers=teacher.headers)
    assert got.status_code == 200
    assert [q["text"] for q in got.json()["questions"]] == [a.text, b.text]
    with SessionLocal() as s:  # even a hard delete only nulls the back link
        s.delete(s.get(models.Question, b.id))
        s.commit()
    got = client.get(f"/test/{test['id']}", headers=teacher.headers)
    assert got.status_code == 200, got.text
    qs = got.json()["questions"]
    assert [q["text"] for q in qs] == [a.text, b.text]
    assert qs[1]["source_question_id"] is None


def test_snapshot_survives_own_question_edit_via_api_new_test_sees_new_version(client, teacher, make_class, syllabus):
    room = make_class(teacher)
    own = client.post("/questions", headers=teacher.headers, json={
        "chapter_id": syllabus.m1.id, "topic_ids": [], "difficulty": "easy",
        "text": "Old text?", "options": ["1", "2", "3", "4"], "correct_index": 0, "explanation": "old",
    }).json()
    old_test = create_test(client, teacher, room.id, syllabus.maths.id, [own["id"]], title="old").json()
    assert client.put(f"/questions/{own['id']}", headers=teacher.headers, json={
        "chapter_id": syllabus.m1.id, "topic_ids": [], "difficulty": "easy",
        "text": "New text?", "options": ["1", "2", "3", "4"], "correct_index": 3, "explanation": "new",
    }).status_code == 200
    new_test = create_test(client, teacher, room.id, syllabus.maths.id, [own["id"]], title="new").json()
    assert new_test["questions"][0]["text"] == "New text?" and new_test["questions"][0]["correct_key"] == "D"
    again = client.get(f"/test/{old_test['id']}", headers=teacher.headers).json()["questions"][0]
    assert again["text"] == "Old text?" and again["correct_key"] == "A"


# ======================= UC 15: listing and opening ==========================
def test_ac_other_teacher_cannot_list_open_or_delete_same_body_as_unknown(client, teacher, teacher2, make_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    for url in (f"/test/class/{room.id}", f"/test/{test['id']}"):
        foreign = client.get(url, headers=teacher2.headers)
        assert foreign.status_code == 404
    ghost_class = client.get(f"/test/class/{uuid.uuid4()}", headers=teacher2.headers)
    foreign_class = client.get(f"/test/class/{room.id}", headers=teacher2.headers)
    assert ghost_class.json() == foreign_class.json()
    ghost_test = client.get(f"/test/{uuid.uuid4()}", headers=teacher2.headers)
    foreign_test = client.get(f"/test/{test['id']}", headers=teacher2.headers)
    assert ghost_test.json() == foreign_test.json()


def test_owner_listing_is_empty_list_not_404_for_class_without_tests(client, teacher, make_class):
    room = make_class(teacher)
    resp = client.get(f"/test/class/{room.id}", headers=teacher.headers)
    assert resp.status_code == 200 and resp.json() == []


def test_listing_only_shows_that_classes_tests(client, teacher, teacher2, make_class, syllabus, make_question):
    room_a = make_class(teacher, name="A")
    room_b = make_class(teacher, name="B")
    other = make_class(teacher2, name="Other")
    q = make_question()
    create_test(client, teacher, room_a.id, syllabus.maths.id, [q.id], title="in A")
    create_test(client, teacher, room_b.id, syllabus.maths.id, [q.id], title="in B")
    create_test(client, teacher2, other.id, syllabus.maths.id, [q.id], title="theirs")
    assert [t["title"] for t in client.get(f"/test/class/{room_a.id}", headers=teacher.headers).json()] == ["in A"]
    assert [t["title"] for t in client.get(f"/test/class/{room_b.id}", headers=teacher.headers).json()] == ["in B"]
    assert [t["title"] for t in client.get(f"/test/class/{other.id}", headers=teacher2.headers).json()] == ["theirs"]


def test_listing_malformed_and_nil_class_id(client, teacher):
    assert client.get("/test/class/nope", headers=teacher.headers).status_code == 422
    assert client.get("/test/class/123", headers=teacher.headers).status_code == 422
    assert client.get(f"/test/class/{uuid.UUID(int=0)}", headers=teacher.headers).status_code == 404


def test_summary_counts_without_submissions_and_after_assign(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question, n=3)
    row = client.get(f"/test/class/{room.id}", headers=teacher.headers).json()[0]
    assert (row["question_count"], row["total"], row["assigned_count"]) == (3, 3, 0)
    assert row["locked"] is False
    assert row["average_score"] is None  # KNOWN #3: no scoring yet
    studs = students(make_user, join_class, room, 2)
    assert assign(client, teacher, test["id"], [s.id for s in studs]).status_code == 200
    row = client.get(f"/test/class/{room.id}", headers=teacher.headers).json()[0]
    assert row["locked"] is True
    assert (row["assigned_count"], row["in_progress_count"], row["attempted_count"]) == (2, 0, 0)
    assert row["average_score"] is None
    detail = client.get(f"/test/{test['id']}", headers=teacher.headers).json()
    assert detail["locked"] is True and detail["assigned_count"] == 2


def test_average_score_is_raw_mean_ignores_unscored_and_unfinished(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question, n=10)
    studs = students(make_user, join_class, room, 4)
    assert assign(client, teacher, test["id"], [s.id for s in studs]).status_code == 200
    with SessionLocal() as s:
        rows = {a.student_id: a for a in s.query(models.TestAssignment).filter_by(test_id=test["id"])}
        for st, score in ((studs[0], 7), (studs[1], 8)):
            rows[st.id].status = models.SubmissionStatus.completed
            rows[st.id].score = score
            rows[st.id].total = 10
        rows[studs[2].id].status = models.SubmissionStatus.completed  # completed, score NULL
        rows[studs[3].id].status = models.SubmissionStatus.in_progress
        rows[studs[3].id].score = 1  # stray score on unfinished attempt must not count
        s.commit()
    row = client.get(f"/test/class/{room.id}", headers=teacher.headers).json()[0]
    assert row["average_score"] == 7.5
    assert row["attempted_count"] == 3 and row["in_progress_count"] == 1 and row["assigned_count"] == 4
    assert row["total"] == 10


def test_summary_counts_are_per_test(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room = make_class(teacher)
    q1, q2 = make_question(), make_question()
    a = create_test(client, teacher, room.id, syllabus.maths.id, [q1.id], title="A").json()
    b = create_test(client, teacher, room.id, syllabus.maths.id, [q1.id, q2.id], title="B").json()
    (st,) = students(make_user, join_class, room, 1)
    assign(client, teacher, a["id"], [st.id])
    by_title = {t["title"]: t for t in client.get(f"/test/class/{room.id}", headers=teacher.headers).json()}
    assert (by_title["A"]["assigned_count"], by_title["A"]["locked"], by_title["A"]["question_count"]) == (1, True, 1)
    assert (by_title["B"]["assigned_count"], by_title["B"]["locked"], by_title["B"]["question_count"]) == (0, False, 2)


def test_get_detail_orders_by_position_and_has_answer_fields(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    qs = [make_question(correct=c) for c in "DCBA"]
    test = create_test(client, teacher, room.id, syllabus.maths.id, [q.id for q in qs]).json()
    got = client.get(f"/test/{test['id']}", headers=teacher.headers).json()
    assert [q["correct_key"] for q in got["questions"]] == list("DCBA")
    assert all(q["explanation"] for q in got["questions"])
    assert got["class_id"] == str(room.id)
    assert "hashed_password" not in client.get(f"/test/{test['id']}", headers=teacher.headers).text


# ------------------------------- roles / auth ---------------------------------
@pytest.mark.parametrize("user_fixture", ["student", "admin"])
def test_non_teachers_get_403_on_every_s004_endpoint(request, client, teacher, make_class, syllabus, make_question, user_fixture):
    user = request.getfixturevalue(user_fixture)
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert create_test(client, user, room.id, syllabus.maths.id, [uuid.uuid4()]).status_code == 403
    assert client.get(f"/test/class/{room.id}", headers=user.headers).status_code == 403
    assert client.get(f"/test/{test['id']}", headers=user.headers).status_code == 403
    assert client.delete(f"/test/{test['id']}", headers=user.headers).status_code == 403
    assert assign(client, user, test["id"], [user.id]).status_code == 403
    assert count(models.Test) == 1 and count(models.TestAssignment) == 0


def test_role_check_comes_before_validation(client, student):
    assert client.post("/test/create", headers=student.headers, json={}).status_code == 403
    assert client.post("/test/assign", headers=student.headers, json={}).status_code == 403


def test_unauthenticated_401_on_every_s004_endpoint(client, teacher, make_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert create_test(client, None, room.id, syllabus.maths.id, [uuid.uuid4()]).status_code == 401
    assert client.get(f"/test/class/{room.id}").status_code == 401
    assert client.get(f"/test/{test['id']}").status_code == 401
    assert client.delete(f"/test/{test['id']}").status_code == 401
    assert assign(client, None, test["id"], [uuid.uuid4()]).status_code == 401
    assert count(models.Test) == 1


def test_garbage_and_wrong_scheme_tokens_401(client, teacher, make_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    for headers in ({"Authorization": "Bearer garbage"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
        assert client.get(f"/test/{test['id']}", headers=headers).status_code == 401
        assert client.delete(f"/test/{test['id']}", headers=headers).status_code == 401
    assert count(models.Test) == 1


# =============================== UC 15: delete ================================
def test_ac_delete_unassigned_removes_snapshot_keeps_bank_and_class_listing(client, teacher, make_class, syllabus, make_question):
    room, qs, test = ready(client, teacher, make_class, syllabus, make_question)
    other = create_test(client, teacher, room.id, syllabus.maths.id, [qs[0].id], title="keep").json()
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 204
    assert [t["title"] for t in client.get(f"/test/class/{room.id}", headers=teacher.headers).json()] == ["keep"]
    assert client.get(f"/test/{other['id']}", headers=teacher.headers).status_code == 200
    assert count(models.TestQuestion, test_id=other["id"]) == 1
    assert count(models.Question) == 2


def test_delete_twice_second_is_404(client, teacher, make_class, syllabus, make_question):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 204
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 404


def test_delete_unknown_nil_and_malformed(client, teacher):
    assert client.delete(f"/test/{uuid.uuid4()}", headers=teacher.headers).status_code == 404
    assert client.delete(f"/test/{uuid.UUID(int=0)}", headers=teacher.headers).status_code == 404
    assert client.delete("/test/123", headers=teacher.headers).status_code == 422


def test_delete_not_owner_404_leaves_test_and_no_audit(client, teacher, teacher2, make_class, syllabus, make_question, audit_rows):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert client.delete(f"/test/{test['id']}", headers=teacher2.headers).status_code == 404
    assert count(models.Test) == 1 and count(models.TestQuestion) == 2
    assert audit_rows("TEST_DELETED") == []


def test_ac_assigned_delete_refused_4xx_keeps_everything(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    studs = students(make_user, join_class, room, 2)
    assert assign(client, teacher, test["id"], [s.id for s in studs]).status_code == 200
    resp = client.delete(f"/test/{test['id']}", headers=teacher.headers)
    assert 400 <= resp.status_code < 500
    assert count(models.Test) == 1 and count(models.TestQuestion, test_id=test["id"]) == 2
    assert count(models.TestAssignment, test_id=test["id"]) == 2
    assert client.get(f"/test/{test['id']}", headers=teacher.headers).status_code == 200


def test_delete_refused_when_assignment_row_exists_even_if_lock_flag_missing(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    with SessionLocal() as s:
        s.add(models.TestAssignment(test_id=test["id"], student_id=st.id))
        s.commit()
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 409
    assert count(models.Test) == 1


def test_delete_refused_when_locked_flag_set_without_assignments(client, teacher, make_class, syllabus, make_question):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    with SessionLocal() as s:
        s.get(models.Test, test["id"]).locked_at = datetime.now(timezone.utc)
        s.commit()
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 409


def test_repeat_assign_with_nothing_new_does_not_unlock_or_change_lock(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    assign(client, teacher, test["id"], [st.id])
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 409
    assign(client, teacher, test["id"], [st.id])
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 409


# ================================ UC 16: assign ===============================
def test_assign_happy_path_shape_status_200_and_rows(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    studs = students(make_user, join_class, room, 2)
    resp = assign(client, teacher, test["id"], [s.id for s in studs])
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"created", "already_assigned"}
    assert body["already_assigned"] == []
    for item in body["created"]:
        assert set(item) == {"id", "test_id", "student_id", "status", "score", "assigned_at", "submitted_at"}
        assert item["status"] == "assigned" and item["score"] is None and item["submitted_at"] is None
    assert "hashed_password" not in resp.text and "access_token" not in resp.text
    assert audit_rows("TEST_ASSIGNED") == [(teacher.email, f"test={test['id']} created=2 already=0")]


def test_ac_student_outside_class_rejected_naming_id_others_not_assigned(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    a, b = students(make_user, join_class, room, 2)
    never_joined = make_user("student")
    resp = assign(client, teacher, test["id"], [a.id, never_joined.id, b.id])
    assert 400 <= resp.status_code < 500
    assert str(never_joined.id) in resp.json()["detail"]
    assert str(a.id) not in resp.json()["detail"] and str(b.id) not in resp.json()["detail"]
    assert count(models.TestAssignment) == 0


def test_all_or_nothing_even_when_bad_id_is_first_or_last_and_audit_silent(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    good = students(make_user, join_class, room, 3)
    ghost = uuid.uuid4()
    assert assign(client, teacher, test["id"], [ghost] + [g.id for g in good]).status_code == 422
    assert assign(client, teacher, test["id"], [g.id for g in good] + [ghost]).status_code == 422
    assert count(models.TestAssignment) == 0
    assert audit_rows("TEST_ASSIGNED") == []
    # still deletable: the failed assign did not lock the test
    assert client.get(f"/test/{test['id']}", headers=teacher.headers).json()["locked"] is False
    assert client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code == 204


def test_all_or_nothing_when_bad_id_joins_a_partly_assigned_request(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    a, b = students(make_user, join_class, room, 2)
    assert assign(client, teacher, test["id"], [a.id]).status_code == 200
    assert assign(client, teacher, test["id"], [a.id, b.id, uuid.uuid4()]).status_code == 422
    assert count(models.TestAssignment) == 1


def test_non_student_ids_teacher_admin_and_other_teacher_rejected(client, teacher, teacher2, admin, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (inside,) = students(make_user, join_class, room, 1)
    for bad in (teacher.id, teacher2.id, admin.id):
        resp = assign(client, teacher, test["id"], [inside.id, bad])
        assert resp.status_code == 422, bad
        assert str(bad) in resp.json()["detail"]
    assert count(models.TestAssignment) == 0


def test_non_student_with_membership_row_still_rejected(client, teacher, teacher2, make_class, syllabus, make_question):
    """A teacher account that somehow has a membership row in the class is still not a student."""
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    with SessionLocal() as s:
        s.add(models.ClassMembership(student_id=teacher2.id, class_id=room.id))
        s.commit()
    resp = assign(client, teacher, test["id"], [teacher2.id])
    assert resp.status_code == 422
    assert count(models.TestAssignment) == 0


def test_student_of_another_teachers_class_is_rejected(client, teacher, teacher2, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    other_room = make_class(teacher2)
    (foreign,) = students(make_user, join_class, other_room, 1)
    resp = assign(client, teacher, test["id"], [foreign.id])
    assert resp.status_code == 422 and str(foreign.id) in resp.json()["detail"]


def test_random_nil_and_many_unknown_uuids_4xx_not_500(client, teacher, make_class, syllabus, make_question):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert assign(client, teacher, test["id"], [uuid.uuid4()]).status_code == 422
    assert assign(client, teacher, test["id"], [uuid.UUID(int=0)]).status_code == 422
    ids = [uuid.uuid4() for _ in range(200)]
    resp = assign(client, teacher, test["id"], ids)  # the maximum list size
    assert resp.status_code == 422
    assert str(ids[0]) in resp.json()["detail"] and str(ids[-1]) in resp.json()["detail"]
    assert count(models.TestAssignment) == 0


def test_assign_malformed_and_bad_bodies_422(client, teacher, make_class, syllabus, make_question):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    sid = str(uuid.uuid4())
    for body in (
        {}, {"test_id": test["id"]}, {"student_ids": [sid]},
        {"test_id": "nope", "student_ids": [sid]},
        {"test_id": test["id"], "student_ids": None},
        {"test_id": test["id"], "student_ids": sid},
        {"test_id": test["id"], "student_ids": [123]},
        {"test_id": test["id"], "student_ids": [None]},
        {"test_id": test["id"], "student_ids": ["' OR 1=1 --"]},
        {"test_id": test["id"], "student_ids": [sid, sid.upper()]},  # same id, different case
    ):
        assert client.post("/test/assign", headers=teacher.headers, json=body).status_code == 422, body
    assert client.post("/test/assign", headers=teacher.headers, content=b"{bad").status_code == 422


def test_assign_empty_list_422(client, teacher, make_class, syllabus, make_question):
    _, _, test = ready(client, teacher, make_class, syllabus, make_question)
    resp = assign(client, teacher, test["id"], [])
    assert resp.status_code == 422
    assert count(models.TestAssignment) == 0


def test_assign_unknown_nil_test_404_before_student_checks(client, teacher):
    assert assign(client, teacher, uuid.uuid4(), [uuid.uuid4()]).status_code == 404
    assert assign(client, teacher, uuid.UUID(int=0), [uuid.uuid4()]).status_code == 404


def test_assign_not_owner_404_same_body_as_unknown_and_no_audit(client, teacher, teacher2, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    foreign = assign(client, teacher2, test["id"], [st.id])
    ghost = assign(client, teacher2, uuid.uuid4(), [st.id])
    assert foreign.status_code == ghost.status_code == 404
    assert foreign.json() == ghost.json()
    assert count(models.TestAssignment) == 0
    assert audit_rows("TEST_ASSIGNED") == []
    # the failed attempt didn't lock the test
    assert client.get(f"/test/{test['id']}", headers=teacher.headers).json()["locked"] is False


def test_ac_three_students_one_already_assigned_two_created_one_reported_audit_says_two(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    a, b, c = students(make_user, join_class, room, 3)
    assert assign(client, teacher, test["id"], [a.id]).status_code == 200
    resp = assign(client, teacher, test["id"], [a.id, b.id, c.id])
    assert resp.status_code == 200
    body = resp.json()
    assert sorted(x["student_id"] for x in body["created"]) == sorted([b.id, c.id])
    assert body["already_assigned"] == [a.id]
    assert count(models.TestAssignment, test_id=test["id"]) == 3
    assert audit_rows("TEST_ASSIGNED")[-1] == (teacher.email, f"test={test['id']} created=2 already=1")


def test_one_attempt_per_student_reassign_creates_no_second_row_and_keeps_progress(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    first = assign(client, teacher, test["id"], [st.id]).json()["created"][0]
    with SessionLocal() as s:
        a = s.get(models.TestAssignment, first["id"])
        a.status = models.SubmissionStatus.completed
        a.score = 2
        s.commit()
    again = assign(client, teacher, test["id"], [st.id])
    assert again.status_code == 200
    assert again.json() == {"created": [], "already_assigned": [st.id]}
    with SessionLocal() as s:
        rows = s.query(models.TestAssignment).filter_by(test_id=test["id"]).all()
        assert len(rows) == 1 and rows[0].status == models.SubmissionStatus.completed and rows[0].score == 2


def test_same_student_can_have_two_different_tests(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, qs, t1 = ready(client, teacher, make_class, syllabus, make_question)
    t2 = create_test(client, teacher, room.id, syllabus.maths.id, [qs[0].id], title="second").json()
    (st,) = students(make_user, join_class, room, 1)
    assert assign(client, teacher, t1["id"], [st.id]).status_code == 200
    resp = assign(client, teacher, t2["id"], [st.id])
    assert resp.status_code == 200 and len(resp.json()["created"]) == 1
    assert count(models.TestAssignment, student_id=st.id) == 2


def test_assign_to_test_in_a_different_class_of_same_teacher_requires_that_classes_students(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    other_room = make_class(teacher, name="Second")
    (in_other,) = students(make_user, join_class, other_room, 1)
    assert assign(client, teacher, test["id"], [in_other.id]).status_code == 422


def test_student_in_two_classes_can_be_assigned_in_the_test_class(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    other_room = make_class(teacher, name="Second")
    st = make_user("student")
    join_class(st, room)
    join_class(st, other_room)
    assert assign(client, teacher, test["id"], [st.id]).status_code == 200


def test_assign_uppercase_uuids_are_accepted_and_returned_normalised(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    resp = client.post("/test/assign", headers=teacher.headers, json={
        "test_id": test["id"].upper(), "student_ids": [str(st.id).upper()],
    })
    assert resp.status_code == 200, resp.text
    assert [x["student_id"] for x in resp.json()["created"]] == [str(st.id)]


def test_br4_test_with_zero_questions_cannot_be_assigned_and_is_unreachable_via_api(client, teacher, make_user, make_class, join_class, syllabus):
    """The API can't make an empty test (create needs 1-50 questions), so seed one directly."""
    room = make_class(teacher)
    (st,) = students(make_user, join_class, room, 1)
    with SessionLocal() as s:
        empty = models.Test(title="Empty", class_id=room.id, subject_id=syllabus.maths.id)
        s.add(empty)
        s.commit()
        tid = empty.id
    resp = assign(client, teacher, tid, [st.id])
    assert resp.status_code == 409
    assert count(models.TestAssignment) == 0
    # not locked by the refused assign, so it can still be deleted
    assert client.delete(f"/test/{tid}", headers=teacher.headers).status_code == 204


def test_br4_zero_question_check_runs_before_student_validation(client, teacher, make_class, syllabus):
    room = make_class(teacher)
    with SessionLocal() as s:
        empty = models.Test(title="Empty", class_id=room.id, subject_id=syllabus.maths.id)
        s.add(empty)
        s.commit()
        tid = empty.id
    assert assign(client, teacher, tid, [uuid.uuid4()]).status_code == 409


def test_ac_assign_locks_test_then_delete_refused_and_questions_unchanged(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, qs, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    assert assign(client, teacher, test["id"], [st.id]).status_code == 200
    assert client.get(f"/test/{test['id']}", headers=teacher.headers).json()["locked"] is True
    assert 400 <= client.delete(f"/test/{test['id']}", headers=teacher.headers).status_code < 500
    got = client.get(f"/test/{test['id']}", headers=teacher.headers).json()
    assert [q["source_question_id"] for q in got["questions"]] == [str(q.id) for q in qs]


def test_assigned_student_sees_test_in_their_list_and_open_is_known_503(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    created = assign(client, teacher, test["id"], [st.id]).json()["created"][0]
    listed = client.get("/test/student/tests", headers=st.headers)
    assert listed.status_code == 200
    assert [(r["test_id"], r["assignment_id"], r["status"]) for r in listed.json()] == [
        (test["id"], created["id"], "assigned")
    ]
    # KNOWN #18: opening an attempt is 503 until S-005; just make sure it's not a 500.
    assert client.get(f"/test/student/tests/{created['id']}", headers=st.headers).status_code in (200, 503)


def test_unassigned_student_sees_nothing(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    a, b = students(make_user, join_class, room, 2)
    assign(client, teacher, test["id"], [a.id])
    assert client.get("/test/student/tests", headers=b.headers).json() == []


def test_progress_results_show_assigned_students_for_owner_only(client, teacher, teacher2, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    assign(client, teacher, test["id"], [st.id])
    mine = client.get(f"/test/{test['id']}/results", headers=teacher.headers).json()["students"]
    assert [r["student_email"] for r in mine] == [st.email]
    assert client.get(f"/test/{test['id']}/results", headers=teacher2.headers).status_code == 404


# ------------------------------ KNOWN ISSUES ---------------------------------
@pytest.mark.xfail(reason="KNOWN #32", strict=False)
def test_known_32(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    with SessionLocal() as s:
        s.get(models.User, st.id).is_active = False
        s.commit()
    resp = assign(client, teacher, test["id"], [st.id])
    assert 400 <= resp.status_code < 500
    assert count(models.TestAssignment) == 0


# ------------------------ route order / misc no-500 --------------------------
def test_static_paths_are_not_captured_by_test_id_route(client, teacher):
    results_path = f"/test/{uuid.uuid4()}/results"
    sheet_path = f"/test/assignments/{uuid.uuid4()}/sheet"
    for path in ("/test/create", "/test/assign", results_path, sheet_path, "/test/student/tests"):
        resp = client.get(path, headers=teacher.headers)
        assert resp.status_code != 500
    # S-006 routes reach their own handlers (their 404 detail, not the generic "Not Found").
    assert client.get(results_path, headers=teacher.headers).json()["detail"] == "Test not found"
    assert client.get(sheet_path, headers=teacher.headers).json()["detail"] == "Assignment not found"


def test_wrong_methods_are_405_not_500(client, teacher, make_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    assert client.get("/test/create", headers=teacher.headers).status_code in (405, 422)
    assert client.put(f"/test/{test['id']}", headers=teacher.headers, json={}).status_code == 405
    assert client.patch(f"/test/{test['id']}", headers=teacher.headers, json={}).status_code == 405
    assert client.post(f"/test/class/{room.id}", headers=teacher.headers, json={}).status_code == 405
    assert client.delete(f"/test/class/{room.id}", headers=teacher.headers).status_code == 405
    assert count(models.Test) == 1


def test_concurrent_style_double_assign_same_student_is_not_500(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    """Two quick sequential calls must not trip uq_test_student."""
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (st,) = students(make_user, join_class, room, 1)
    codes = [assign(client, teacher, test["id"], [st.id]).status_code for _ in range(3)]
    assert codes == [200, 200, 200]
    assert count(models.TestAssignment) == 1


def test_assign_and_delete_after_class_gets_a_new_member_after_creation(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, _, test = ready(client, teacher, make_class, syllabus, make_question)
    (late,) = students(make_user, join_class, room, 1)  # joined after the test was created
    assert assign(client, teacher, test["id"], [late.id]).status_code == 200
