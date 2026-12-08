"""S-005 QA suite (independent of test_s005_dev.py): attempt (UC 17), submit + score (UC 18),
my result (UC 24).

One test per acceptance criterion, then the edges: snapshot scoring, ownership, disabled
account, a real row-lock check with two database connections, payload edges, leak checks.
"""
import json
import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import models
from app.database import SessionLocal, engine
from app.main import app

SECRET_KEYS = {"correct_key", "correct", "explanation", "body", "is_correct", "chosen_key"}


# ------------------------------- helpers -------------------------------------
def wrong(key):
    return "A" if key != "A" else "B"


def all_keys(node):
    """Every dict key anywhere in a JSON value."""
    found = set()
    if isinstance(node, dict):
        for k, v in node.items():
            found.add(k)
            found |= all_keys(v)
    elif isinstance(node, list):
        for v in node:
            found |= all_keys(v)
    return found


def count_answers(**filters):
    with SessionLocal() as s:
        return s.query(models.AssignmentAnswer).filter_by(**filters).count()


def assignment_row(aid):
    with SessionLocal() as s:
        a = s.get(models.TestAssignment, aid)
        return a.status, a.score, a.total, a.submitted_at


def submit(client, student, aid, answers):
    return client.post(f"/test/submit/{aid}", json={"answers": answers}, headers=student.headers)


def open_attempt(client, student, aid):
    return client.get(f"/test/student/tests/{aid}", headers=student.headers)


def result(client, student, aid):
    return client.get(f"/test/student/results/{aid}", headers=student.headers)


@pytest.fixture
def setup(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    """setup(n=3, students=1, own=False, title="QA quiz") -> namespace-like dict.

    own=True builds the test from the teacher's private questions (so they can be edited).
    """
    from types import SimpleNamespace

    def _setup(n=3, students=1, own=False, title="QA quiz", teacher_user=None):
        t = teacher_user or teacher
        room = make_class(t)
        bank = [
            make_question(owner=t if own else None, chapter=syllabus.m1, correct="ABCD"[i % 4])
            for i in range(n)
        ]
        resp = client.post(
            "/test/create",
            json={"class_id": str(room.id), "title": title, "subject_id": syllabus.maths.id,
                  "question_ids": [str(q.id) for q in bank]},
            headers=t.headers,
        )
        assert resp.status_code == 201, resp.text
        test = resp.json()
        studs = []
        for _ in range(students):
            st = make_user("student")
            join_class(st, room)
            studs.append(st)
        resp = client.post(
            "/test/assign",
            json={"test_id": test["id"], "student_ids": [str(s.id) for s in studs]},
            headers=t.headers,
        )
        assert resp.status_code == 200, resp.text
        by_student = {a["student_id"]: a["id"] for a in resp.json()["created"]}
        return SimpleNamespace(
            room=room, test=test, bank=bank, questions=test["questions"], students=studs,
            assignments=[by_student[str(s.id)] for s in studs],
        )

    return _setup


# =========================== UC 17: attempt ====================================
def test_ac_open_has_questions_and_options_but_no_answer_or_explanation(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    resp = open_attempt(client, st, aid)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["questions"]) == 4
    assert not SECRET_KEYS & all_keys(body)
    for q in body["questions"]:
        assert len(q["options"]) == 4
    # No explanation or correct-key *value* either, anywhere in the raw text.
    for tq in s.questions:
        assert tq["explanation"] not in resp.text


def test_ac_open_shows_title_subject_chapter_and_count(client, setup):
    s = setup(n=3, title="Fractions quiz")
    (st,), (aid,) = s.students, s.assignments
    body = open_attempt(client, st, aid).json()
    assert body["title"] == "Fractions quiz"
    assert body["subject_name"] == "Test Maths"
    assert body["chapters"] == ["M-One"]
    assert body["question_count"] == 3


def test_ac_open_moves_assigned_to_in_progress(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned
    assert open_attempt(client, st, aid).status_code == 200
    assert assignment_row(aid)[0] == models.SubmissionStatus.in_progress


def test_ac_open_other_students_assignment_404(client, setup):
    s = setup(students=2)
    _, b = s.students
    assert open_attempt(client, b, s.assignments[0]).status_code == 404
    assert assignment_row(s.assignments[0])[0] == models.SubmissionStatus.assigned


def test_student_list_has_no_answer_keys(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    submit(client, st, aid, {})
    resp = client.get("/test/student/tests", headers=st.headers)
    assert resp.status_code == 200
    rows = resp.json()
    assert rows and not SECRET_KEYS & all_keys(rows)
    assert "questions" not in all_keys(rows)
    for tq in s.questions:
        assert tq["explanation"] not in resp.text


def test_student_list_only_shows_own_assignments(client, setup):
    s = setup(students=2)
    a, b = s.students
    rows = client.get("/test/student/tests", headers=a.headers).json()
    assert [r["assignment_id"] for r in rows] == [s.assignments[0]]
    rows_b = client.get("/test/student/tests", headers=b.headers).json()
    assert [r["assignment_id"] for r in rows_b] == [s.assignments[1]]


def test_student_list_empty_for_new_student(client, student):
    resp = client.get("/test/student/tests", headers=student.headers)
    assert resp.status_code == 200 and resp.json() == []


@pytest.mark.parametrize("path", [
    "/test/student/tests", "/test/student/tests/{aid}", "/test/student/results/{aid}",
])
def test_student_get_endpoints_auth_and_roles(client, setup, teacher, admin, path):
    s = setup()
    url = path.format(aid=s.assignments[0])
    assert client.get(url).status_code == 401
    assert client.get(url, headers=teacher.headers).status_code == 403
    assert client.get(url, headers=admin.headers).status_code == 403


def test_submit_auth_and_roles(client, setup, teacher, admin):
    s = setup()
    url = f"/test/submit/{s.assignments[0]}"
    assert client.post(url, json={"answers": {}}).status_code == 401
    assert client.post(url, json={"answers": {}}, headers=teacher.headers).status_code == 403
    assert client.post(url, json={"answers": {}}, headers=admin.headers).status_code == 403
    assert assignment_row(s.assignments[0])[0] == models.SubmissionStatus.assigned


def test_pending_teacher_cannot_use_student_endpoints(client, setup, make_user):
    s = setup()
    pending = make_user("teacher", approved=False)
    for url in (f"/test/student/tests/{s.assignments[0]}", f"/test/student/results/{s.assignments[0]}"):
        assert client.get(url, headers=pending.headers).status_code == 403


# =========================== UC 18: submit =====================================
def test_ac_ten_questions_7_correct_2_wrong_1_blank_scores_7_of_10(client, setup, audit_rows):
    s = setup(n=10)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    answers = {q["id"]: q["correct_key"] for q in qs[:7]}
    answers.update({q["id"]: wrong(q["correct_key"]) for q in qs[7:9]})
    answers[qs[9]["id"]] = None
    resp = submit(client, st, aid, answers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["score"], body["total"], body["percent"]) == (7, 10, 70)
    assert [q["is_correct"] for q in body["questions"]] == [True] * 7 + [False] * 3
    status, score, total, submitted_at = assignment_row(aid)
    assert (status, score, total) == (models.SubmissionStatus.completed, 7, 10)
    assert submitted_at is not None
    assert count_answers(assignment_id=aid) == 10
    assert audit_rows("TEST_SUBMITTED") == [(st.email, f"assignment={aid} score=7/10")]


def test_ac_second_submit_is_4xx_and_changes_nothing(client, setup, audit_rows):
    s = setup(n=3)
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[0]
    assert submit(client, st, aid, {q["id"]: q["correct_key"]}).status_code == 200
    before = assignment_row(aid)
    resp = submit(client, st, aid, {x["id"]: x["correct_key"] for x in s.questions})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Already submitted"
    assert assignment_row(aid) == before
    assert count_answers(assignment_id=aid) == 3
    assert len(audit_rows("TEST_SUBMITTED")) == 1


def test_ac_unknown_question_id_422_and_nothing_saved(client, setup, audit_rows):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    good = s.questions[0]
    resp = submit(client, st, aid, {good["id"]: good["correct_key"], str(uuid.uuid4()): "A"})
    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("These questions aren't in this test:")
    assert assignment_row(aid)[1:3] == (None, None)
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned
    assert count_answers() == 0
    assert audit_rows("TEST_SUBMITTED") == []


def test_ac_unknown_option_422_and_nothing_saved(client, setup, audit_rows):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    q0, q1 = s.questions[0], s.questions[1]
    for bad in ("E", "", "AB", "Z", 1, True, ["A"]):
        resp = submit(client, st, aid, {q0["id"]: q0["correct_key"], q1["id"]: bad})
        assert resp.status_code == 422, bad
    assert count_answers() == 0
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned
    assert audit_rows("TEST_SUBMITTED") == []


def test_question_id_from_another_test_422_and_nothing_saved(client, setup, audit_rows):
    mine = setup()
    other = setup(teacher_user=None)  # same teacher, a different test
    (st,), (aid,) = mine.students, mine.assignments
    foreign = other.questions[0]
    resp = submit(client, st, aid, {foreign["id"]: foreign["correct_key"]})
    assert resp.status_code == 422
    assert foreign["id"] in resp.json()["detail"]
    assert count_answers() == 0
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned
    assert audit_rows("TEST_SUBMITTED") == []


def test_one_bad_key_among_many_good_saves_nothing(client, setup):
    s = setup(n=5)
    (st,), (aid,) = s.students, s.assignments
    answers = {q["id"]: q["correct_key"] for q in s.questions}
    answers[str(uuid.uuid4())] = "A"
    assert submit(client, st, aid, answers).status_code == 422
    assert count_answers() == 0
    assert assignment_row(aid)[1:3] == (None, None)
    # The student can still submit properly afterwards.
    del answers[next(k for k in answers if k not in {q["id"] for q in s.questions})]
    assert submit(client, st, aid, answers).json()["score"] == 5


def test_submit_after_422_still_allowed_from_in_progress(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    open_attempt(client, st, aid)
    assert submit(client, st, aid, {"not-a-uuid": "A"}).status_code == 422
    assert assignment_row(aid)[0] == models.SubmissionStatus.in_progress
    assert submit(client, st, aid, {}).status_code == 200


def test_all_wrong_scores_zero_never_negative(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    body = submit(client, st, aid, {q["id"]: wrong(q["correct_key"]) for q in s.questions}).json()
    assert (body["score"], body["total"], body["percent"]) == (0, 4, 0)


def test_all_correct_scores_full_marks(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    body = submit(client, st, aid, {q["id"]: q["correct_key"] for q in s.questions}).json()
    assert (body["score"], body["total"], body["percent"]) == (4, 4, 100)


def test_every_question_gets_exactly_one_answer_row(client, setup):
    s = setup(n=6)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    submit(client, st, aid, {qs[0]["id"]: "A", qs[1]["id"]: None})
    with SessionLocal() as db:
        rows = db.query(models.AssignmentAnswer).filter_by(assignment_id=aid).all()
        ids = sorted(str(r.test_question_id) for r in rows)
        assert ids == sorted(q["id"] for q in qs)
        blanks = [r for r in rows if r.chosen_key is None]
        assert len(blanks) == 5 and all(r.is_correct is False for r in blanks)


def test_submit_response_never_includes_hashed_password_or_token(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    text_ = submit(client, st, aid, {}).text
    assert "hashed_password" not in text_ and "token" not in text_.lower()


# ---- payload edges ----
def test_payload_51_keys_422(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    resp = submit(client, st, aid, {str(uuid.uuid4()): "A" for _ in range(51)})
    assert resp.status_code == 422
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned


def test_payload_exactly_50_answers_on_a_50_question_test(client, setup):
    s = setup(n=50)
    (st,), (aid,) = s.students, s.assignments
    body = submit(client, st, aid, {q["id"]: q["correct_key"] for q in s.questions}).json()
    assert (body["score"], body["total"], body["percent"]) == (50, 50, 100)
    assert count_answers(assignment_id=aid) == 50


@pytest.mark.parametrize("body", [
    {}, {"answers": None}, {"answers": []}, {"answers": ["A", "B"]}, {"answers": "A"},
    {"answers": 5}, {"answer": {}},
])
def test_payload_bad_shape_422(client, setup, body):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    resp = client.post(f"/test/submit/{aid}", json=body, headers=st.headers)
    assert resp.status_code == 422
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned


def test_payload_not_json_422(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    resp = client.post(f"/test/submit/{aid}", content="nope", headers={**st.headers, "Content-Type": "application/json"})
    assert resp.status_code == 422


def test_payload_lowercase_option_422(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[0]
    assert submit(client, st, aid, {q["id"]: q["correct_key"].lower()}).status_code == 422


@pytest.mark.parametrize("key", ["", "not-a-uuid", "123", " ", "null", "../etc"])
def test_payload_malformed_question_key_422(client, setup, key):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert submit(client, st, aid, {key: "A"}).status_code == 422
    assert count_answers() == 0


def test_payload_null_bytes_in_option_never_500(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[0]
    resp = client.post(
        f"/test/submit/{aid}", content='{"answers": {"%s": "A\\u0000"}}' % q["id"],
        headers={**st.headers, "Content-Type": "application/json"},
    )
    assert resp.status_code == 422


def test_payload_null_bytes_in_key_never_500(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    resp = client.post(
        f"/test/submit/{aid}", content='{"answers": {"\\u0000": "A"}}',
        headers={**st.headers, "Content-Type": "application/json"},
    )
    assert resp.status_code == 422


def test_payload_uppercase_uuid_key_is_accepted(client, setup):
    s = setup(n=2)
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[0]
    body = submit(client, st, aid, {q["id"].upper(): q["correct_key"]}).json()
    assert body["score"] == 1


def test_422_bodies_do_not_echo_submitted_values(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    marker = "zz-marker-" + uuid.uuid4().hex
    # A bad dict key is named in the error's "loc" path (pydantic behaviour, the caller's own
    # text only), so only the `input` field is asserted absent for it. Values never come back.
    key_resp = client.post(f"/test/submit/{aid}", json={"answers": {marker: "A"}}, headers=st.headers)
    assert key_resp.status_code == 422
    assert all("input" not in e for e in key_resp.json()["detail"])
    for payload in ({"answers": {s.questions[0]["id"]: marker}}, {"answers": marker}):
        resp = client.post(f"/test/submit/{aid}", json=payload, headers=st.headers)
        assert resp.status_code == 422
        assert marker not in resp.text
        assert all("input" not in e for e in resp.json()["detail"])


def test_submit_unknown_assignment_404_malformed_422(client, setup):
    s = setup()
    (st,) = s.students
    assert submit(client, st, str(uuid.uuid4()), {}).status_code == 404
    assert submit(client, st, "nope", {}).status_code == 422


# =========================== UC 24: result =====================================
def test_ac_result_shows_score_choices_correct_options_and_explanations(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    answers = {qs[0]["id"]: qs[0]["correct_key"], qs[1]["id"]: wrong(qs[1]["correct_key"])}
    submit(client, st, aid, answers)
    resp = result(client, st, aid)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["score"], body["total"], body["percent"]) == (1, 4, 25)
    for got, tq in zip(body["questions"], qs):
        assert got["correct_key"] == tq["correct_key"]
        assert got["explanation"] == tq["explanation"]
    assert [q["chosen_key"] for q in body["questions"]] == [
        qs[0]["correct_key"], wrong(qs[1]["correct_key"]), None, None]
    assert [q["is_correct"] for q in body["questions"]] == [True, False, False, False]


def test_ac_result_before_submit_is_4xx(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert result(client, st, aid).status_code == 409
    open_attempt(client, st, aid)
    resp = result(client, st, aid)
    assert resp.status_code == 409
    assert not SECRET_KEYS & all_keys(resp.json())


def test_ac_result_other_students_assignment_404(client, setup):
    s = setup(students=2)
    a, b = s.students
    submit(client, a, s.assignments[0], {})
    assert result(client, b, s.assignments[0]).status_code == 404
    # B's own, unsubmitted assignment is 409 (not 404): it is B's.
    assert result(client, b, s.assignments[1]).status_code == 409


def test_result_unknown_404_malformed_422(client, student):
    assert result(client, student, str(uuid.uuid4())).status_code == 404
    assert result(client, student, "xyz").status_code == 422


def test_result_questions_are_in_test_order(client, setup):
    s = setup(n=6)
    (st,), (aid,) = s.students, s.assignments
    submit(client, st, aid, {})
    body = result(client, st, aid).json()
    assert [q["position"] for q in body["questions"]] == [1, 2, 3, 4, 5, 6]
    assert [q["id"] for q in body["questions"]] == [q["id"] for q in s.questions]


@pytest.mark.parametrize("score_of,expected", [(1, 13), (3, 38), (7, 88)])
def test_percent_half_up_end_to_end(client, setup, score_of, expected):
    s = setup(n=8)
    (st,), (aid,) = s.students, s.assignments
    answers = {q["id"]: q["correct_key"] for q in s.questions[:score_of]}
    body = submit(client, st, aid, answers).json()
    assert body["score"] == score_of and body["percent"] == expected


def test_result_is_stable_across_repeat_reads(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    first = submit(client, st, aid, {s.questions[0]["id"]: "A"}).json()
    assert result(client, st, aid).json() == first == result(client, st, aid).json()


# ===================== snapshot, teacher views, accounts =======================
def test_scoring_and_result_use_the_snapshot_not_the_edited_bank_question(client, setup, teacher, syllabus):
    s = setup(n=2, own=True)
    (st,), (aid,) = s.students, s.assignments
    q0, q1 = s.questions[0], s.questions[1]
    old_correct, old_text, old_expl = q0["correct_key"], q0["text"], q0["explanation"]
    new_index = ("ABCD".index(old_correct) + 1) % 4
    resp = client.put(
        f"/questions/{s.bank[0].id}",
        json={"chapter_id": syllabus.m1.id, "topic_ids": [syllabus.topic["m1a"]],
              "difficulty": "easy", "text": "EDITED text after test creation?",
              "options": ["w", "x", "y", "z"], "correct_index": new_index,
              "explanation": "EDITED explanation"},
        headers=teacher.headers,
    )
    assert resp.status_code == 200, resp.text
    attempt = open_attempt(client, st, aid)
    assert attempt.status_code == 200
    assert attempt.json()["questions"][0]["text"] == old_text
    assert "EDITED" not in attempt.text
    # Answering with the ORIGINAL correct key scores; the edited key would not.
    body = submit(client, st, aid, {q0["id"]: old_correct, q1["id"]: q1["correct_key"]}).json()
    assert body["score"] == 2
    first = body["questions"][0]
    assert first["correct_key"] == old_correct
    assert first["text"] == old_text and first["explanation"] == old_expl
    assert "EDITED" not in json.dumps(result(client, st, aid).json())


def test_scoring_survives_soft_deleting_the_bank_question(client, setup, teacher):
    s = setup(n=2, own=True)
    (st,), (aid,) = s.students, s.assignments
    assert client.delete(f"/questions/{s.bank[0].id}", headers=teacher.headers).status_code in (200, 204)
    body = submit(client, st, aid, {q["id"]: q["correct_key"] for q in s.questions}).json()
    assert (body["score"], body["total"]) == (2, 2)
    assert result(client, st, aid).status_code == 200


def test_teacher_sees_score_average_and_progress_after_submit(client, setup, teacher):
    s = setup(n=10, students=2)
    a, b = s.students
    qs = s.questions
    ans_a = {q["id"]: q["correct_key"] for q in qs[:7]}
    ans_a.update({q["id"]: wrong(q["correct_key"]) for q in qs[7:9]})
    ans_b = {q["id"]: q["correct_key"] for q in qs[:3]}
    assert submit(client, a, s.assignments[0], ans_a).status_code == 200
    assert submit(client, b, s.assignments[1], ans_b).status_code == 200
    summary = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()[0]
    assert summary["attempted_count"] == 2
    assert summary["average_score"] == 5.0
    rows = client.get(f"/test/{s.test['id']}/results", headers=teacher.headers).json()["students"]
    got = {(r["student_email"], r["status"], r["score"], r["total"]) for r in rows}
    assert got == {(a.email, "completed", 7, 10), (b.email, "completed", 3, 10)}


def test_teacher_progress_before_submit_has_no_score(client, setup, teacher):
    s = setup(n=2)
    rows = client.get(f"/test/{s.test['id']}/results", headers=teacher.headers).json()["students"]
    assert [(r["status"], r["score"]) for r in rows] == [("assigned", None)]


def test_dashboard_list_shows_score_after_submit(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    submit(client, st, aid, {s.questions[0]["id"]: s.questions[0]["correct_key"]})
    (row,) = client.get("/test/student/tests", headers=st.headers).json()
    assert (row["status"], row["score"], row["total"], row["question_count"]) == ("completed", 1, 4, 4)
    assert row["submitted_at"]


def test_other_students_submit_leaves_the_owners_assignment_untouched(client, setup):
    s = setup(students=2)
    a, b = s.students
    aid = s.assignments[0]
    before = assignment_row(aid)
    assert submit(client, b, aid, {q["id"]: q["correct_key"] for q in s.questions}).status_code == 404
    assert open_attempt(client, b, aid).status_code == 404
    assert assignment_row(aid) == before
    assert count_answers() == 0
    # A can still do the whole thing.
    assert submit(client, a, aid, {}).status_code == 200


def test_disabled_student_blocked_everywhere_and_nothing_saved(client, setup, admin):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    resp = client.patch(f"/admin/users/{st.id}", json={"is_active": False}, headers=admin.headers)
    assert resp.status_code == 200, resp.text
    # Today the existing access token is rejected by deps.get_current_user with 403.
    for r in (
        client.get("/test/student/tests", headers=st.headers),
        open_attempt(client, st, aid),
        submit(client, st, aid, {}),
        result(client, st, aid),
    ):
        assert r.status_code in (401, 403)
    assert count_answers() == 0
    assert assignment_row(aid)[0] == models.SubmissionStatus.assigned


def test_known_32_attempt(client, setup, admin):
    """KNOWN #32: documents current behaviour."""
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    client.patch(f"/admin/users/{st.id}", json={"is_active": False}, headers=admin.headers)
    assert open_attempt(client, st, aid).status_code in (401, 403)


# ===================== open vs submit ordering =================================
def test_open_after_submit_does_not_reset_status(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    submit(client, st, aid, {})
    for _ in range(2):
        assert open_attempt(client, st, aid).status_code == 409
    assert assignment_row(aid)[0] == models.SubmissionStatus.completed


def test_start_is_audited_once_and_not_for_failed_opens(client, setup, audit_rows):
    s = setup(students=2)
    a, b = s.students
    open_attempt(client, b, s.assignments[0])  # 404
    open_attempt(client, a, s.assignments[0])
    open_attempt(client, a, s.assignments[0])
    assert audit_rows("TEST_STARTED") == [(a.email, f"assignment={s.assignments[0]}")]


def test_submit_from_assigned_without_opening_is_allowed(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert submit(client, st, aid, {}).status_code == 200


# ===================== row lock, proven with two connections ===================
def _hold_lock_then(aid, finish):
    """Open a raw connection, lock the assignment row (FOR UPDATE), return (conn, tx)."""
    conn = engine.connect()
    tx = conn.begin()
    row = conn.execute(
        text("SELECT status FROM test_assignments WHERE id = :i FOR UPDATE"), {"i": aid}
    ).first()
    assert row is not None
    return conn, tx


def _run_in_thread(fn):
    out = {}

    def go():
        try:
            out["value"] = fn()
        except Exception as exc:  # pragma: no cover
            out["error"] = exc

    t = threading.Thread(target=go)
    t.start()
    return t, out


def _complete_like_a_submit(conn, aid, test_question_ids):
    for tq_id in test_question_ids:
        conn.execute(
            text("INSERT INTO assignment_answers (id, assignment_id, test_question_id, chosen_key, is_correct) "
                 "VALUES (:id, :a, :q, NULL, false)"),
            {"id": str(uuid.uuid4()), "a": aid, "q": tq_id},
        )
    conn.execute(
        text("UPDATE test_assignments SET status = 'completed', score = 0, total = :t, "
             "submitted_at = now() WHERE id = :i"),
        {"t": len(test_question_ids), "i": aid},
    )


def test_known_40_submit_waits_for_the_row_lock_then_gets_409(setup):
    s = setup(n=3)
    (st,), (aid,) = s.students, s.assignments
    warm = [engine.connect() for _ in range(3)]  # pool warm-up: fresh connections are slow on Windows
    for c in warm:
        c.close()
    conn, tx = _hold_lock_then(aid, None)
    try:
        def call():
            with TestClient(app) as c:
                return submit(c, st, aid, {}).status_code

        t, out = _run_in_thread(call)
        time.sleep(0.8)
        # Blocked: the lock holder has not committed, so the submit cannot have answered.
        assert t.is_alive(), "submit returned while another transaction held the row lock"
        _complete_like_a_submit(conn, aid, [q["id"] for q in s.questions])
        tx.commit()
        t.join(timeout=20)
        assert not t.is_alive()
        assert "error" not in out, out.get("error")
        assert out["value"] == 409
        assert count_answers(assignment_id=aid) == 3  # the second submit wrote nothing
    finally:
        if tx.is_active:
            tx.rollback()
        conn.close()


def test_known_40_open_attempt_cannot_undo_a_concurrent_submit(setup):
    s = setup(n=2)
    (st,), (aid,) = s.students, s.assignments
    warm = [engine.connect() for _ in range(3)]
    for c in warm:
        c.close()
    conn, tx = _hold_lock_then(aid, None)
    try:
        def call():
            with TestClient(app) as c:
                return open_attempt(c, st, aid).status_code

        t, out = _run_in_thread(call)
        time.sleep(0.8)
        assert t.is_alive(), "open returned while a submit held the row lock"
        _complete_like_a_submit(conn, aid, [q["id"] for q in s.questions])
        tx.commit()
        t.join(timeout=20)
        assert "error" not in out, out.get("error")
        assert out["value"] == 409
        assert assignment_row(aid)[0] == models.SubmissionStatus.completed
    finally:
        if tx.is_active:
            tx.rollback()
        conn.close()


def test_two_simultaneous_submits_exactly_one_wins(setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    warm = [engine.connect() for _ in range(3)]
    for c in warm:
        c.close()
    barrier, codes = threading.Barrier(2), []

    def go():
        with TestClient(app) as c:
            barrier.wait()
            codes.append(submit(c, st, aid, {q["id"]: q["correct_key"] for q in s.questions}).status_code)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(codes) == [200, 409]
    assert count_answers(assignment_id=aid) == 4
    assert assignment_row(aid)[1:3] == (4, 4)
