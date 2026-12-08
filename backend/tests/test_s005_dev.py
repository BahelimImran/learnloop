"""S-005 dev checks (backend-dev): attempt (UC 17), submit + auto score (UC 18), result (UC 24).

Named after the D-001 test plan row S-005; extra edge cases follow. QA adds its own suite.
"""
import threading
import time
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import models
from app.database import SessionLocal, engine
from app.main import app
from app.services import attempt as attempt_service
from app.services.attempt import percent
from app.services.scoring import AnswerRowSpec, score_submission

FORBIDDEN_KEYS = {"correct_key", "correct", "explanation", "body", "is_correct", "chosen_key"}


# ------------------------------- helpers -------------------------------------
def _wrong(key):
    return "A" if key != "A" else "B"


def _count(model, **filters):
    with SessionLocal() as s:
        return s.query(model).filter_by(**filters).count()


def _assignment(assignment_id):
    with SessionLocal() as s:
        return s.get(models.TestAssignment, assignment_id)


@pytest.fixture
def setup(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    """setup(n=3, chapters=None, students=1) -> SimpleNamespace(room, test, questions, students,
    assignments). questions = the teacher's TestQuestionOut dicts (id, correct_key, ...) in order.
    """

    def _setup(n=3, chapters=None, students=1, title="Quiz"):
        room = make_class(teacher)
        chapters = chapters or [syllabus.m1] * n
        corrects = "ABCD"
        bank = [make_question(chapter=ch, correct=corrects[i % 4]) for i, ch in enumerate(chapters)]
        resp = client.post(
            "/test/create",
            json={"class_id": str(room.id), "title": title, "subject_id": syllabus.maths.id,
                  "question_ids": [str(q.id) for q in bank]},
            headers=teacher.headers,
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
            headers=teacher.headers,
        )
        assert resp.status_code == 200, resp.text
        by_student = {a["student_id"]: a["id"] for a in resp.json()["created"]}
        return SimpleNamespace(
            room=room, test=test, questions=test["questions"], students=studs,
            assignments=[by_student[str(s.id)] for s in studs],
        )

    return _setup


def _submit(client, student, assignment_id, answers):
    return client.post(f"/test/submit/{assignment_id}", json={"answers": answers}, headers=student.headers)


# ------------------------- unit: score_submission ----------------------------
def _tq(correct):
    return SimpleNamespace(id=str(uuid.uuid4()), body={"correct": correct})


def test_score_submission_7_of_10_with_blank():
    qs = [_tq("ABCD"[i % 4]) for i in range(10)]
    answers = {q.id: q.body["correct"] for q in qs[:7]}
    answers.update({qs[7].id: _wrong(qs[7].body["correct"]), qs[8].id: _wrong(qs[8].body["correct"])})
    answers[qs[9].id] = None
    rows, score, total = score_submission(qs, answers)
    assert (score, total) == (7, 10)
    assert [r.test_question_id for r in rows] == [q.id for q in qs]
    assert rows[9] == AnswerRowSpec(qs[9].id, None, False)
    assert [r.is_correct for r in rows] == [True] * 7 + [False] * 3


def test_score_submission_missing_keys_are_blank():
    qs = [_tq("B"), _tq("C")]
    rows, score, total = score_submission(qs, {})
    assert (score, total) == (0, 2)
    assert all(r.chosen_key is None and r.is_correct is False for r in rows)


def test_score_submission_all_correct_no_negative():
    qs = [_tq("D"), _tq("A"), _tq("C")]
    rows, score, total = score_submission(qs, {q.id: q.body["correct"] for q in qs})
    assert (score, total) == (3, 3)
    wrong = {q.id: _wrong(q.body["correct"]) for q in qs}
    assert score_submission(qs, wrong)[1:] == (0, 3)  # never below 0


def test_score_submission_empty_test():
    assert score_submission([], {}) == ([], 0, 0)


@pytest.mark.parametrize("score,total,expected", [
    (1, 8, 13), (7, 10, 70), (1, 3, 33), (2, 3, 67), (0, 5, 0), (5, 5, 100), (1, 200, 1), (0, 0, 0),
])
def test_percent_rounds_half_up(score, total, expected):
    assert percent(score, total) == expected


# ------------------------------ UC 17: attempt --------------------------------
def test_attempt_has_no_answer_or_explanation_keys(client, setup, syllabus, audit_rows):
    s = setup(chapters=[syllabus.m1, syllabus.m2, syllabus.m1])
    (st,), (aid,) = s.students, s.assignments
    resp = client.get(f"/test/student/tests/{aid}", headers=st.headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"assignment_id", "test_id", "title", "subject_name", "chapters",
                         "question_count", "status", "questions"}
    assert body["status"] == "in_progress"
    assert body["chapters"] == ["M-One", "M-Two"]
    assert body["question_count"] == 3 and body["subject_name"] == "Test Maths"
    assert [q["position"] for q in body["questions"]] == [1, 2, 3]
    assert [q["id"] for q in body["questions"]] == [q["id"] for q in s.questions]
    for q in body["questions"]:
        assert set(q) == {"id", "position", "text", "options"}
        assert not FORBIDDEN_KEYS & set(q)
        assert [o["key"] for o in q["options"]] == list("ABCD")
        assert all(set(o) == {"key", "text"} for o in q["options"])
    # No explanation text anywhere in the response.
    for tq in s.questions:
        assert tq["explanation"] not in resp.text
    assert _assignment(aid).status == models.SubmissionStatus.in_progress
    assert audit_rows("TEST_STARTED") == [(st.email, f"assignment={aid}")]


def test_attempt_reopen_stays_in_progress_and_audits_once(client, setup, audit_rows):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    for _ in range(2):
        resp = client.get(f"/test/student/tests/{aid}", headers=st.headers)
        assert resp.status_code == 200 and resp.json()["status"] == "in_progress"
    assert len(audit_rows("TEST_STARTED")) == 1


def test_attempt_other_students_404(client, setup):
    s = setup(students=2)
    a, b = s.students
    resp = client.get(f"/test/student/tests/{s.assignments[0]}", headers=b.headers)
    assert resp.status_code == 404
    assert _assignment(s.assignments[0]).status == models.SubmissionStatus.assigned


def test_attempt_random_404_malformed_422_roles_403(client, setup, teacher, admin):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert client.get(f"/test/student/tests/{uuid.uuid4()}", headers=st.headers).status_code == 404
    assert client.get("/test/student/tests/not-a-uuid", headers=st.headers).status_code == 422
    assert client.get(f"/test/student/tests/{aid}", headers=teacher.headers).status_code == 403
    assert client.get(f"/test/student/tests/{aid}", headers=admin.headers).status_code == 403
    assert client.get(f"/test/student/tests/{aid}").status_code == 401


def test_attempt_after_submit_409(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    assert _submit(client, st, aid, {}).status_code == 200
    resp = client.get(f"/test/student/tests/{aid}", headers=st.headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Already submitted"
    assert _assignment(aid).status == models.SubmissionStatus.completed


# ------------------------------ UC 18: submit ---------------------------------
def test_submit_scores_7_of_10_with_blank(client, setup, audit_rows):
    s = setup(n=10)
    (st,), (aid,) = s.students, s.assignments
    client.get(f"/test/student/tests/{aid}", headers=st.headers)
    qs = s.questions
    answers = {q["id"]: q["correct_key"] for q in qs[:7]}
    answers.update({q["id"]: _wrong(q["correct_key"]) for q in qs[7:9]})
    # qs[9] left out entirely = blank
    resp = _submit(client, st, aid, answers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["score"], body["total"], body["percent"]) == (7, 10, 70)
    assert body["questions"][9]["chosen_key"] is None and body["questions"][9]["is_correct"] is False
    assert audit_rows("TEST_SUBMITTED") == [(st.email, f"assignment={aid} score=7/10")]


def test_submit_writes_row_per_question(client, setup):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    answers = {qs[0]["id"]: qs[0]["correct_key"], qs[1]["id"]: _wrong(qs[1]["correct_key"]),
               qs[2]["id"]: None}
    # Straight from assigned (never opened) is allowed.
    assert _submit(client, st, aid, answers).status_code == 200
    with SessionLocal() as db:
        rows = {
            r.test_question_id: (r.chosen_key, r.is_correct)
            for r in db.query(models.AssignmentAnswer).filter_by(assignment_id=aid)
        }
        a = db.get(models.TestAssignment, aid)
        assert a.status == models.SubmissionStatus.completed
        assert (a.score, a.total) == (1, 4)
        assert a.submitted_at is not None
        assert abs(a.submitted_at - datetime.utcnow()) < timedelta(minutes=1)  # naive UTC
    assert rows == {
        qs[0]["id"]: (qs[0]["correct_key"], True),
        qs[1]["id"]: (_wrong(qs[1]["correct_key"]), False),
        qs[2]["id"]: (None, False),
        qs[3]["id"]: (None, False),
    }


def test_submit_empty_answers_all_blank(client, setup):
    s = setup(n=3)
    (st,), (aid,) = s.students, s.assignments
    body = _submit(client, st, aid, {}).json()
    assert (body["score"], body["total"], body["percent"]) == (0, 3, 0)
    assert _count(models.AssignmentAnswer, assignment_id=aid) == 3


def test_submit_twice_409(client, setup, audit_rows):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[0]
    assert _submit(client, st, aid, {q["id"]: q["correct_key"]}).status_code == 200
    resp = _submit(client, st, aid, {q["id"]: _wrong(q["correct_key"])})
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Already submitted"
    assert _count(models.AssignmentAnswer, assignment_id=aid) == 3
    assert _assignment(aid).score == 1
    assert len(audit_rows("TEST_SUBMITTED")) == 1


def test_submit_concurrent_double_submit_one_wins(setup, monkeypatch):
    s = setup(n=5)
    (st,), (aid,) = s.students, s.assignments
    results, barrier = [], threading.Barrier(2)

    # Widen the window between the status check and the commit, so both requests would
    # pass the check without the row lock (then the second insert fails with a 500).
    def slow_score(*args, **kwargs):
        time.sleep(0.5)
        return score_submission(*args, **kwargs)

    monkeypatch.setattr(attempt_service, "score_submission", slow_score)
    # Open (and pool) two connections first: a fresh connection can take ~2 s on Windows,
    # which would serialise the two requests and hide the race.
    conns = [engine.connect() for _ in range(2)]
    for conn in conns:
        conn.close()

    def go():
        with TestClient(app) as c:
            barrier.wait()
            results.append(_submit(c, st, aid, {}).status_code)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == [200, 409]
    assert _count(models.AssignmentAnswer, assignment_id=aid) == 5


def test_submit_unknown_question_422_nothing_saved(client, setup, audit_rows):
    s = setup()
    other = setup()  # another test of the same teacher: its questions aren't in this test
    (st,), (aid,) = s.students, s.assignments
    client.get(f"/test/student/tests/{aid}", headers=st.headers)
    stranger, ghost = other.questions[0]["id"], str(uuid.uuid4())
    answers = {s.questions[0]["id"]: "A", stranger: "B", ghost: None}
    resp = _submit(client, st, aid, answers)
    assert resp.status_code == 422
    assert resp.json()["detail"] == f"These questions aren't in this test: {stranger}, {ghost}"
    a = _assignment(aid)
    assert a.status == models.SubmissionStatus.in_progress and a.score is None and a.total is None
    assert _count(models.AssignmentAnswer) == 0
    assert audit_rows("TEST_SUBMITTED") == []


@pytest.mark.parametrize("answers", [
    "bad-option", "malformed-key", "lowercase", "too-many", "not-a-dict",
])
def test_submit_invalid_payload_422_nothing_saved(client, setup, answers):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    qid = s.questions[0]["id"]
    payload = {
        "bad-option": {qid: "E"},
        "malformed-key": {"not-a-uuid": "A"},
        "lowercase": {qid: "a"},
        "too-many": {str(uuid.uuid4()): "A" for _ in range(51)},
        "not-a-dict": ["A"],
    }[answers]
    resp = _submit(client, st, aid, payload)
    assert resp.status_code == 422
    assert all("input" not in err for err in resp.json()["detail"])  # KNOWN_ISSUES #37 handler
    assert _count(models.AssignmentAnswer) == 0
    assert _assignment(aid).status == models.SubmissionStatus.assigned


def test_submit_missing_answers_field_422(client, setup):
    s = setup()
    resp = client.post(f"/test/submit/{s.assignments[0]}", json={}, headers=s.students[0].headers)
    assert resp.status_code == 422


def test_submit_ownership_and_roles(client, setup, teacher, admin):
    s = setup(students=2)
    a, b = s.students
    aid = s.assignments[0]
    assert _submit(client, b, aid, {}).status_code == 404
    assert _submit(client, a, str(uuid.uuid4()), {}).status_code == 404
    assert _submit(client, a, "nope", {}).status_code == 422
    assert _submit(client, teacher, aid, {}).status_code == 403
    assert _submit(client, admin, aid, {}).status_code == 403
    assert _count(models.AssignmentAnswer) == 0
    assert _assignment(aid).status == models.SubmissionStatus.assigned


# ------------------------------ UC 24: result ---------------------------------
def test_result_after_submit_shows_explanations(client, setup):
    s = setup(n=8)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    answers = {qs[0]["id"]: qs[0]["correct_key"], qs[1]["id"]: _wrong(qs[1]["correct_key"])}
    submitted = _submit(client, st, aid, answers).json()
    resp = client.get(f"/test/student/results/{aid}", headers=st.headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body == submitted  # the submit response is the same sheet
    assert (body["score"], body["total"], body["percent"]) == (1, 8, 13)
    assert body["title"] == "Quiz" and body["subject_name"] == "Test Maths"
    assert body["test_id"] == s.test["id"] and body["submitted_at"]
    for got, tq in zip(body["questions"], qs):
        assert got["id"] == tq["id"] and got["position"] == tq["position"]
        assert got["text"] == tq["text"] and got["options"] == tq["options"]
        assert got["correct_key"] == tq["correct_key"]
        assert got["explanation"] == tq["explanation"]
    assert body["questions"][0]["chosen_key"] == qs[0]["correct_key"]
    assert body["questions"][0]["is_correct"] is True
    assert body["questions"][1]["is_correct"] is False
    assert body["questions"][2]["chosen_key"] is None


def test_result_before_submit_409(client, setup):
    s = setup()
    (st,), (aid,) = s.students, s.assignments
    for _ in range(2):  # assigned, then in_progress
        resp = client.get(f"/test/student/results/{aid}", headers=st.headers)
        assert resp.status_code == 409
        assert resp.json()["detail"] == "Not submitted yet"
        client.get(f"/test/student/tests/{aid}", headers=st.headers)


def test_result_other_student_404(client, setup, teacher, admin):
    s = setup(students=2)
    a, b = s.students
    aid = s.assignments[0]
    assert _submit(client, a, aid, {}).status_code == 200
    assert client.get(f"/test/student/results/{aid}", headers=b.headers).status_code == 404
    assert client.get(f"/test/student/results/{uuid.uuid4()}", headers=a.headers).status_code == 404
    assert client.get("/test/student/results/xyz", headers=a.headers).status_code == 422
    assert client.get(f"/test/student/results/{aid}", headers=teacher.headers).status_code == 403
    assert client.get(f"/test/student/results/{aid}", headers=admin.headers).status_code == 403


# --------------------------- dashboard + teacher list --------------------------
def test_student_list_newest_first_with_scores(client, setup, teacher, make_class, join_class):
    old = setup(n=2, title="Older")
    st = old.students[0]
    new = setup(n=3, title="Newer")
    # Put the same student on the newer test too, assigned a minute later.
    join_class(st, new.room)
    resp = client.post("/test/assign", json={"test_id": new.test["id"], "student_ids": [str(st.id)]},
                       headers=teacher.headers)
    new_aid = resp.json()["created"][0]["id"]
    with SessionLocal() as db:
        db.get(models.TestAssignment, old.assignments[0]).assigned_at = datetime.utcnow() - timedelta(minutes=1)
        db.commit()
    q = old.questions[0]
    assert _submit(client, st, old.assignments[0], {q["id"]: q["correct_key"]}).status_code == 200

    rows = client.get("/test/student/tests", headers=st.headers).json()
    assert [r["title"] for r in rows] == ["Newer", "Older"]
    newer, older = rows
    assert newer["assignment_id"] == new_aid and newer["status"] == "assigned"
    assert newer["question_count"] == 3 and newer["score"] is None and newer["total"] is None
    assert newer["submitted_at"] is None and newer["assigned_at"]
    assert older["status"] == "completed" and (older["score"], older["total"]) == (1, 2)
    assert older["question_count"] == 2 and older["subject_name"] == "Test Maths"
    assert older["submitted_at"]
    assert set(newer) == {"assignment_id", "test_id", "title", "subject_name", "question_count",
                          "status", "score", "total", "assigned_at", "submitted_at"}


def test_teacher_progress_and_summary_show_score(client, setup, teacher):
    s = setup(n=2)
    (st,), (aid,) = s.students, s.assignments
    q = s.questions[1]
    _submit(client, st, aid, {q["id"]: q["correct_key"]})
    rows = client.get(f"/test/{s.test['id']}/results", headers=teacher.headers).json()["students"]
    assert [(r["status"], r["score"], r["total"]) for r in rows] == [("completed", 1, 2)]
    summary = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()[0]
    assert summary["attempted_count"] == 1 and summary["average_score"] == 1.0
