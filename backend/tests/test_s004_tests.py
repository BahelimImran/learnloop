"""S-004: build a test from selected questions (UC 15) and assign it (UC 16).

POST /test/create, GET /test/class/{id}, GET /test/{id}, DELETE /test/{id}, POST /test/assign.
Named after the D-001 test plan; extra edge cases follow.
"""
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

from app import models
from app.database import SessionLocal


def create_test(client, teacher, room, subject_id, question_ids, title="Unit test"):
    return client.post(
        "/test/create",
        json={
            "class_id": str(room.id), "title": title, "subject_id": subject_id,
            "question_ids": [str(q) for q in question_ids],
        },
        headers=teacher.headers,
    )


def assign(client, teacher, test_id, student_ids):
    return client.post(
        "/test/assign",
        json={"test_id": str(test_id), "student_ids": [str(s) for s in student_ids]},
        headers=teacher.headers,
    )


def count(model, **filters):
    with SessionLocal() as s:
        return s.query(model).filter_by(**filters).count()


def get_locked_at(test_id):
    with SessionLocal() as s:
        return s.get(models.Test, test_id).locked_at


def ready_test(client, teacher, make_class, syllabus, make_question, n=2):
    """A grade-6 class owned by `teacher` plus a Maths test with n shared questions."""
    room = make_class(teacher)
    qs = [make_question() for _ in range(n)]
    resp = create_test(client, teacher, room, syllabus.maths.id, [q.id for q in qs])
    assert resp.status_code == 201, resp.text
    return room, resp.json()


def members(make_user, join_class, room, n):
    out = []
    for _ in range(n):
        st = make_user("student")
        join_class(st, room)
        out.append(st)
    return out


# --------------------------- D-001 test plan ---------------------------------
def test_create_test_keeps_selected_order(client, teacher, make_class, syllabus, make_question, audit_rows):
    room = make_class(teacher)
    generated = [make_question(topics=("m1b", "m1a")) for _ in range(10)]
    ticked = [generated[i].id for i in (7, 2, 9, 0, 4, 5, 1)]

    resp = create_test(client, teacher, room, syllabus.maths.id, ticked, title="  Fractions quiz  ")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["title"] == "Fractions quiz"
    assert body["class_id"] == str(room.id)
    assert body["subject_name"] == "Test Maths"
    assert body["question_count"] == 7 and body["total"] == 7
    assert body["locked"] is False and body["assigned_count"] == 0
    assert [q["source_question_id"] for q in body["questions"]] == [str(i) for i in ticked]
    assert [q["position"] for q in body["questions"]] == list(range(1, 8))

    first = body["questions"][0]
    src = generated[7]
    assert first["text"] == src.text
    assert first["correct_key"] == "B"
    assert [o["key"] for o in first["options"]] == ["A", "B", "C", "D"]
    assert first["chapter_name"] == "M-One" and first["difficulty"] == "medium"
    # Topics by sort_order: M1 Alpha (0) before M1 Beta (1).
    assert [t["name"] for t in first["topics"]] == ["M1 Alpha", "M1 Beta"]
    assert body["chapters"] == ["M-One"] and body["topics"] == ["M1 Alpha", "M1 Beta"]

    assert count(models.TestQuestion, test_id=body["id"]) == 7
    assert audit_rows("TEST_CREATED") == [(teacher.email, f"test={body['id']} questions=7")]


def test_create_test_zero_questions_422(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    assert create_test(client, teacher, room, syllabus.maths.id, []).status_code == 422
    many = [uuid.uuid4() for _ in range(51)]
    assert create_test(client, teacher, room, syllabus.maths.id, many).status_code == 422
    q = make_question()
    assert create_test(client, teacher, room, syllabus.maths.id, [q.id], title="   ").status_code == 422
    assert create_test(client, teacher, room, syllabus.maths.id, [q.id], title="x" * 201).status_code == 422
    assert count(models.Test) == 0


def test_list_tests_other_teacher_404(client, teacher, teacher2, make_class, syllabus, make_question):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    assert client.get(f"/test/class/{room.id}", headers=teacher2.headers).status_code == 404
    assert client.get(f"/test/{test['id']}", headers=teacher2.headers).status_code == 404
    assert client.delete(f"/test/{test['id']}", headers=teacher2.headers).status_code == 404
    assert count(models.Test) == 1


def test_snapshot_survives_bank_edit(client, teacher, make_class, syllabus):
    room = make_class(teacher)
    own = client.post("/questions", headers=teacher.headers, json={
        "chapter_id": syllabus.m1.id, "topic_ids": [syllabus.topic["m1a"]], "difficulty": "easy",
        "text": "What is 3 + 4?", "options": ["6", "7", "8", "9"], "correct_index": 1,
        "explanation": "3 + 4 = 7.",
    })
    assert own.status_code == 201, own.text
    qid = own.json()["id"]
    test = create_test(client, teacher, room, syllabus.maths.id, [qid]).json()

    edited = client.put(f"/questions/{qid}", headers=teacher.headers, json={
        "chapter_id": syllabus.m2.id, "topic_ids": [], "difficulty": "hard",
        "text": "What is 5 + 5?", "options": ["9", "10", "11", "12"], "correct_index": 1,
        "explanation": "5 + 5 = 10.",
    })
    assert edited.status_code == 200, edited.text
    assert client.delete(f"/questions/{qid}", headers=teacher.headers).status_code == 204

    detail = client.get(f"/test/{test['id']}", headers=teacher.headers)
    assert detail.status_code == 200, detail.text
    q = detail.json()["questions"][0]
    assert q["text"] == "What is 3 + 4?"
    assert [o["text"] for o in q["options"]] == ["6", "7", "8", "9"]
    assert q["correct_key"] == "B" and q["explanation"] == "3 + 4 = 7."
    assert q["chapter_name"] == "M-One" and q["difficulty"] == "easy"
    assert [t["name"] for t in q["topics"]] == ["M1 Alpha"]
    assert q["source_question_id"] == qid


def test_delete_unassigned_ok(client, teacher, make_class, syllabus, make_question, audit_rows):
    _, test = ready_test(client, teacher, make_class, syllabus, make_question)
    resp = client.delete(f"/test/{test['id']}", headers=teacher.headers)
    assert resp.status_code == 204 and resp.content == b""
    assert client.get(f"/test/{test['id']}", headers=teacher.headers).status_code == 404
    assert count(models.Test) == 0 and count(models.TestQuestion) == 0
    assert count(models.Question) == 2  # the bank is untouched
    assert audit_rows("TEST_DELETED") == [(teacher.email, f"test={test['id']}")]


def test_delete_assigned_409(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    (st,) = members(make_user, join_class, room, 1)
    assert assign(client, teacher, test["id"], [st.id]).status_code == 200
    resp = client.delete(f"/test/{test['id']}", headers=teacher.headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Assigned tests can't be deleted"
    assert count(models.Test) == 1 and count(models.TestQuestion, test_id=test["id"]) == 2
    assert audit_rows("TEST_DELETED") == []


def test_assign_non_member_422_nothing_created(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    (inside,) = members(make_user, join_class, room, 1)
    outsider = make_user("student")
    other_room = make_class(teacher, name="Other")
    join_class(outsider, other_room)  # a member of a different class is still rejected

    resp = assign(client, teacher, test["id"], [inside.id, outsider.id])
    assert resp.status_code == 422
    assert resp.json()["detail"] == f"These aren't students in this class: {outsider.id}"
    assert count(models.TestAssignment) == 0
    assert get_locked_at(test["id"]) is None
    assert audit_rows("TEST_ASSIGNED") == []


def test_assign_random_uuid_422_not_500(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    (inside,) = members(make_user, join_class, room, 1)
    ghost = str(uuid.uuid4())
    resp = assign(client, teacher, test["id"], [ghost, inside.id, teacher.id])
    assert resp.status_code == 422
    # Unknown and non-student ids are treated the same, listed in request order.
    assert resp.json()["detail"] == f"These aren't students in this class: {ghost}, {teacher.id}"
    assert count(models.TestAssignment) == 0
    # Malformed ids are a schema 422 too.
    bad = client.post("/test/assign", json={"test_id": test["id"], "student_ids": ["nope"]},
                      headers=teacher.headers)
    assert bad.status_code == 422


def test_assign_reports_already_assigned_and_audit_counts(client, teacher, make_user, make_class, join_class, syllabus, make_question, audit_rows):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    a, b, c = members(make_user, join_class, room, 3)

    first = assign(client, teacher, test["id"], [b.id])
    assert first.status_code == 200, first.text
    assert [x["student_id"] for x in first.json()["created"]] == [b.id]
    locked_at = get_locked_at(test["id"])
    assert locked_at is not None

    resp = assign(client, teacher, test["id"], [a.id, b.id, c.id])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [x["student_id"] for x in body["created"]] == [a.id, c.id]
    assert all(x["status"] == "assigned" and x["test_id"] == test["id"] for x in body["created"])
    assert body["already_assigned"] == [b.id]
    assert get_locked_at(test["id"]) == locked_at  # set only the first time

    again = assign(client, teacher, test["id"], [c.id, a.id])
    assert again.status_code == 200
    assert again.json() == {"created": [], "already_assigned": [c.id, a.id]}

    assert count(models.TestAssignment, test_id=test["id"]) == 3
    tid = test["id"]
    assert [d for _, d in audit_rows("TEST_ASSIGNED")] == [
        f"test={tid} created=1 already=0",
        f"test={tid} created=2 already=1",
        f"test={tid} created=0 already=2",
    ]


def test_assign_not_owner_404(client, teacher, teacher2, make_user, make_class, join_class, syllabus, make_question):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    (st,) = members(make_user, join_class, room, 1)
    resp = assign(client, teacher2, test["id"], [st.id])
    assert resp.status_code == 404
    assert assign(client, teacher, uuid.uuid4(), [st.id]).status_code == 404
    assert count(models.TestAssignment) == 0


# --------------------------- extra edge cases --------------------------------
def test_create_unusable_questions_422_same_message(client, teacher, teacher2, make_class, syllabus, make_question):
    room = make_class(teacher)
    good = make_question()
    private_other = make_question(owner=teacher2)
    deleted = make_question(owner=teacher, deleted=True)
    wrong_subject = make_question(chapter=syllabus.s1)
    ghost = uuid.uuid4()
    ids = [good.id, private_other.id, ghost, deleted.id, wrong_subject.id]

    resp = create_test(client, teacher, room, syllabus.maths.id, ids)
    assert resp.status_code == 422
    expected = ", ".join(str(i) for i in [private_other.id, ghost, deleted.id, wrong_subject.id])
    assert resp.json()["detail"] == f"These questions can't be used: {expected}"
    # Another teacher's private question alone looks exactly like an unknown id.
    alone = create_test(client, teacher, room, syllabus.maths.id, [private_other.id])
    assert alone.json()["detail"] == f"These questions can't be used: {private_other.id}"
    assert count(models.Test) == 0 and count(models.TestQuestion) == 0


def test_create_own_private_question_ok(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher)
    mine = make_question(owner=teacher)
    resp = create_test(client, teacher, room, syllabus.maths.id, [mine.id])
    assert resp.status_code == 201, resp.text


def test_create_wrong_grade_subject_422(client, teacher, make_class, syllabus, make_question):
    room = make_class(teacher, grade=6)
    q = make_question(chapter=syllabus.c8)
    resp = create_test(client, teacher, room, syllabus.sci8.id, [q.id])
    assert resp.status_code == 422
    assert resp.json()["detail"] == "This subject isn't for Class 6"
    unknown = create_test(client, teacher, room, 999999, [q.id])
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == "Subject 999999 doesn't exist"
    assert count(models.Test) == 0


def test_create_other_teachers_class_404(client, teacher, teacher2, make_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    # 404 comes before the subject/question checks, so nothing is revealed about the class.
    assert create_test(client, teacher2, room, 999999, [q.id]).status_code == 404
    assert create_test(client, teacher2, room, syllabus.maths.id, [q.id]).status_code == 404
    unknown_room = SimpleNamespace(id=uuid.uuid4())
    assert create_test(client, teacher, unknown_room, syllabus.maths.id, [q.id]).status_code == 404
    assert count(models.Test) == 0


def test_duplicate_ids_422(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room = make_class(teacher)
    q = make_question()
    dup = create_test(client, teacher, room, syllabus.maths.id, [q.id, q.id])
    assert dup.status_code == 422
    assert "only once" in str(dup.json()["detail"])

    test_room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    (st,) = members(make_user, join_class, test_room, 1)
    resp = assign(client, teacher, test["id"], [st.id, st.id])
    assert resp.status_code == 422
    assert "only once" in str(resp.json()["detail"])
    assert count(models.TestAssignment) == 0
    too_many = assign(client, teacher, test["id"], [uuid.uuid4() for _ in range(201)])
    assert too_many.status_code == 422
    assert assign(client, teacher, test["id"], []).status_code == 422


def test_assign_zero_questions_409(client, teacher, make_user, make_class, join_class, syllabus):
    room = make_class(teacher)
    (st,) = members(make_user, join_class, room, 1)
    with SessionLocal() as s:
        empty = models.Test(title="Empty", class_id=room.id, subject_id=syllabus.maths.id)
        s.add(empty)
        s.commit()
        empty_id = empty.id
    resp = assign(client, teacher, empty_id, [st.id])
    assert resp.status_code == 409
    assert resp.json()["detail"] == "This test has no questions"
    assert count(models.TestAssignment) == 0


def test_summary_counts(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    room = make_class(teacher)
    q1 = make_question(chapter=syllabus.m2, topics=("m2a",))
    q2 = make_question(topics=("m1b",))
    q3 = make_question(topics=("m1a", "m1b"))
    q4 = make_question()
    older = create_test(client, teacher, room, syllabus.maths.id, [q1.id, q2.id, q3.id, q4.id],
                        title="Older").json()
    newer = create_test(client, teacher, room, syllabus.maths.id, [q4.id], title="Newer").json()
    with SessionLocal() as s:  # make the order deterministic
        s.get(models.Test, older["id"]).created_at = datetime.utcnow() - timedelta(days=1)
        s.commit()

    studs = members(make_user, join_class, room, 5)
    assert assign(client, teacher, older["id"], [x.id for x in studs]).status_code == 200
    with SessionLocal() as s:
        rows = {a.student_id: a for a in s.query(models.TestAssignment).filter_by(test_id=older["id"])}
        rows[studs[0].id].status = models.SubmissionStatus.in_progress
        for st, score in ((studs[1], 2), (studs[2], 3), (studs[3], 3)):
            rows[st.id].status = models.SubmissionStatus.completed
            rows[st.id].score = score
            rows[st.id].total = 4
        s.commit()

    resp = client.get(f"/test/class/{room.id}", headers=teacher.headers)
    assert resp.status_code == 200, resp.text
    listed = resp.json()
    assert [t["title"] for t in listed] == ["Newer", "Older"]
    new, old = listed
    assert old["question_count"] == 4 and old["total"] == 4
    assert old["chapters"] == ["M-Two", "M-One"]
    assert old["topics"] == ["M2 Alpha", "M1 Beta", "M1 Alpha"]
    assert old["locked"] is True
    assert (old["assigned_count"], old["in_progress_count"], old["attempted_count"]) == (5, 1, 3)
    assert old["average_score"] == 2.7
    assert old["subject_name"] == "Test Maths"
    assert new["question_count"] == 1 and new["locked"] is False
    assert (new["assigned_count"], new["in_progress_count"], new["attempted_count"]) == (0, 0, 0)
    assert new["average_score"] is None and new["topics"] == []
    assert set(new) == {
        "id", "title", "subject_name", "chapters", "topics", "created_at", "question_count",
        "locked", "assigned_count", "in_progress_count", "attempted_count", "average_score", "total",
    }

    detail = client.get(f"/test/{older['id']}", headers=teacher.headers).json()
    assert detail["assigned_count"] == 5 and detail["average_score"] == 2.7
    assert set(detail["questions"][0]) == {
        "id", "position", "text", "options", "correct_key", "explanation", "difficulty",
        "chapter_name", "topics", "source_question_id",
    }


def test_roles_and_malformed_ids(client, teacher, student, admin, make_class, syllabus, make_question):
    room, test = ready_test(client, teacher, make_class, syllabus, make_question)
    for user in (student, admin):
        assert client.get(f"/test/{test['id']}", headers=user.headers).status_code == 403
        assert client.delete(f"/test/{test['id']}", headers=user.headers).status_code == 403
        assert create_test(client, user, room, syllabus.maths.id, [uuid.uuid4()]).status_code == 403
        assert assign(client, user, test["id"], [uuid.uuid4()]).status_code == 403
    assert client.get("/test/nope", headers=teacher.headers).status_code == 422
    assert client.delete("/test/nope", headers=teacher.headers).status_code == 422
    assert client.get(f"/test/{uuid.uuid4()}", headers=teacher.headers).status_code == 404
    assert client.get(f"/test/{test['id']}").status_code == 401


def test_static_paths_not_swallowed_by_test_id(client, teacher, student):
    # S-006: the old flat GET /test/results is gone; the per-test results and the sheet
    # reach their own handlers (their 404 detail, not the router's generic "Not Found").
    resp = client.get(f"/test/{uuid.uuid4()}/results", headers=teacher.headers)
    assert resp.status_code == 404 and resp.json()["detail"] == "Test not found"
    resp = client.get(f"/test/assignments/{uuid.uuid4()}/sheet", headers=teacher.headers)
    assert resp.status_code == 404 and resp.json()["detail"] == "Assignment not found"
    assert client.get("/test/student/tests", headers=student.headers).status_code == 200
