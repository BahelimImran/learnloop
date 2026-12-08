"""S-006 dev checks (backend-dev): UC 19 Track progress (changed).

GET /test/{test_id}/results and GET /test/assignments/{assignment_id}/sheet.
Named after the D-001 test plan row S-006; extra edge cases follow. QA adds its own suite.
"""
import uuid
from types import SimpleNamespace

import pytest

from app import models
from app.database import SessionLocal

ROW_KEYS = {"assignment_id", "student_id", "student_email", "status", "score", "total", "submitted_at"}
SUMMARY_KEYS = {
    "id", "title", "subject_name", "chapters", "topics", "created_at", "question_count", "locked",
    "assigned_count", "in_progress_count", "attempted_count", "average_score", "total",
}
RESULT_KEYS = {"assignment_id", "test_id", "title", "subject_name", "score", "total", "percent",
               "submitted_at", "questions"}


# ------------------------------- helpers -------------------------------------
def _wrong(key):
    return "A" if key != "A" else "B"


def _answers(questions, right):
    """The first `right` questions answered correctly, the rest wrong."""
    return {
        q["id"]: q["correct_key"] if i < right else _wrong(q["correct_key"])
        for i, q in enumerate(questions)
    }


def _submit(client, student, assignment_id, answers):
    resp = client.post(f"/test/submit/{assignment_id}", json={"answers": answers}, headers=student.headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _open(client, student, assignment_id):
    assert client.get(f"/test/student/tests/{assignment_id}", headers=student.headers).status_code == 200


def _results(client, user, test_id):
    return client.get(f"/test/{test_id}/results", headers=user.headers)


def _sheet(client, user, assignment_id):
    return client.get(f"/test/assignments/{assignment_id}/sheet", headers=user.headers)


def _status(assignment_id):
    with SessionLocal() as s:
        return s.get(models.TestAssignment, assignment_id).status


def _audit_count():
    with SessionLocal() as s:
        return s.query(models.AuditLog).count()


@pytest.fixture
def setup(client, teacher, make_user, make_class, join_class, syllabus, make_question):
    """setup(n=3, students=1, emails=None, room=None, title="Quiz") -> SimpleNamespace(room, test,
    questions, students, assignments). questions = the teacher's TestQuestionOut dicts in order.
    students=0 creates the test without assigning it.
    """

    def _setup(n=3, students=1, emails=None, room=None, title="Quiz"):
        room = room or make_class(teacher)
        bank = [make_question(correct="ABCD"[i % 4]) for i in range(n)]
        resp = client.post(
            "/test/create",
            json={"class_id": str(room.id), "title": title, "subject_id": syllabus.maths.id,
                  "question_ids": [str(q.id) for q in bank]},
            headers=teacher.headers,
        )
        assert resp.status_code == 201, resp.text
        test = resp.json()
        emails = emails or [None] * students
        studs = [make_user("student", email=e) for e in emails]
        assignments = []
        if studs:
            for st in studs:
                join_class(st, room)
            resp = client.post(
                "/test/assign",
                json={"test_id": test["id"], "student_ids": [str(st.id) for st in studs]},
                headers=teacher.headers,
            )
            assert resp.status_code == 200, resp.text
            by_student = {a["student_id"]: a["id"] for a in resp.json()["created"]}
            assignments = [by_student[str(st.id)] for st in studs]
        return SimpleNamespace(room=room, test=test, questions=test["questions"], students=studs,
                               assignments=assignments)

    return _setup


# ------------------------- D-001 test plan: S-006 ------------------------------
def test_summary_assigned5_attempted3_avg8(client, setup, teacher):
    s = setup(n=10, students=5)
    for st, aid, right in zip(s.students[:3], s.assignments[:3], (6, 8, 10)):
        assert _submit(client, st, aid, _answers(s.questions, right))["score"] == right
    _open(client, s.students[3], s.assignments[3])  # in progress, not attempted

    resp = _results(client, teacher, s.test["id"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"test", "students"}
    summary = body["test"]
    assert set(summary) == SUMMARY_KEYS
    assert summary["assigned_count"] == 5
    assert summary["attempted_count"] == 3
    assert summary["in_progress_count"] == 1
    assert summary["average_score"] == 8.0
    assert summary["total"] == 10 and summary["question_count"] == 10
    assert summary["id"] == s.test["id"] and summary["locked"] is True

    # Exactly the same numbers as the class Tests list.
    (listed,) = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()
    assert listed == summary

    by_aid = {r["assignment_id"]: r for r in body["students"]}
    assert len(by_aid) == 5
    for aid, right in zip(s.assignments[:3], (6, 8, 10)):
        row = by_aid[aid]
        assert (row["status"], row["score"], row["total"]) == ("completed", right, 10)
        assert row["submitted_at"]
    assert by_aid[s.assignments[3]]["status"] == "in_progress"
    assert by_aid[s.assignments[4]]["status"] == "assigned"
    for aid in s.assignments[3:]:
        row = by_aid[aid]
        assert (row["score"], row["total"], row["submitted_at"]) == (None, None, None)


def test_summary_no_submissions_avg_none(client, setup, teacher):
    s = setup(n=4, students=2)
    _open(client, s.students[0], s.assignments[0])
    summary = _results(client, teacher, s.test["id"]).json()["test"]
    assert summary["average_score"] is None
    assert (summary["assigned_count"], summary["in_progress_count"], summary["attempted_count"]) == (2, 1, 0)
    (listed,) = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()
    assert listed == summary


def test_results_other_teacher_404(client, setup, teacher2):
    s = setup(students=1)
    resp = _results(client, teacher2, s.test["id"])
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Test not found"}
    assert s.students[0].email not in resp.text


def test_sheet_other_teacher_404(client, setup, teacher2):
    s = setup(students=2)
    _submit(client, s.students[0], s.assignments[0], {})
    # Submitted or not, another teacher gets 404 (ownership is checked before the 409).
    for aid in s.assignments:
        resp = _sheet(client, teacher2, aid)
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Assignment not found"}


def test_sheet_shows_student_choices(client, setup, teacher):
    s = setup(n=4)
    (st,), (aid,) = s.students, s.assignments
    qs = s.questions
    answers = {qs[0]["id"]: qs[0]["correct_key"], qs[1]["id"]: _wrong(qs[1]["correct_key"]),
               qs[2]["id"]: None}  # qs[3] left out = blank
    _submit(client, st, aid, answers)

    resp = _sheet(client, teacher, aid)
    assert resp.status_code == 200, resp.text
    sheet = resp.json()
    assert set(sheet) == RESULT_KEYS | {"student_email"}
    assert sheet["student_email"] == st.email
    assert (sheet["score"], sheet["total"], sheet["percent"]) == (1, 4, 25)
    assert sheet["assignment_id"] == aid and sheet["test_id"] == s.test["id"]
    assert sheet["title"] == "Quiz" and sheet["subject_name"] == "Test Maths" and sheet["submitted_at"]
    got = sheet["questions"]
    assert [q["chosen_key"] for q in got] == [qs[0]["correct_key"], _wrong(qs[1]["correct_key"]), None, None]
    assert [q["is_correct"] for q in got] == [True, False, False, False]
    for g, tq in zip(got, qs):
        assert g["id"] == tq["id"] and g["position"] == tq["position"] and g["text"] == tq["text"]
        assert g["options"] == tq["options"]
        assert g["correct_key"] == tq["correct_key"]
        assert g["explanation"] == tq["explanation"]

    # Same view as UC 24: the student's own result plus whose sheet it is.
    own = client.get(f"/test/student/results/{aid}", headers=st.headers).json()
    assert {k: v for k, v in sheet.items() if k != "student_email"} == own


# ------------------------------- extra: results --------------------------------
def test_results_rows_ordered_by_email_with_every_status(client, setup, teacher):
    emails = ["zed-s006@example.com", "amy-s006@example.com", "mia-s006@example.com"]
    s = setup(n=2, emails=emails)
    zed, amy, mia = s.students
    _submit(client, zed, s.assignments[0], _answers(s.questions, 1))
    _open(client, mia, s.assignments[2])
    rows = _results(client, teacher, s.test["id"]).json()["students"]
    assert [r["student_email"] for r in rows] == sorted(emails)
    assert all(set(r) == ROW_KEYS for r in rows)
    by_email = {r["student_email"]: r for r in rows}
    assert by_email[amy.email]["status"] == "assigned"
    assert by_email[mia.email]["status"] == "in_progress"
    assert (by_email[zed.email]["status"], by_email[zed.email]["score"], by_email[zed.email]["total"]) == (
        "completed", 1, 2)
    assert by_email[zed.email]["student_id"] == str(zed.id)
    assert by_email[zed.email]["assignment_id"] == s.assignments[0]


def test_results_unassigned_test_has_no_students(client, setup, teacher):
    s = setup(n=2, students=0)
    body = _results(client, teacher, s.test["id"]).json()
    assert body["students"] == []
    t = body["test"]
    assert (t["assigned_count"], t["attempted_count"], t["average_score"], t["locked"]) == (0, 0, None, False)


def test_results_only_this_tests_assignments(client, setup, teacher):
    a = setup(n=2, students=1, title="A")
    b = setup(n=2, students=2, room=a.room, title="B")
    rows = _results(client, teacher, a.test["id"]).json()["students"]
    assert [r["assignment_id"] for r in rows] == a.assignments
    assert len(_results(client, teacher, b.test["id"]).json()["students"]) == 2


def test_results_average_one_decimal(client, setup, teacher):
    s = setup(n=3, students=3)
    for st, aid, right in zip(s.students, s.assignments, (1, 1, 2)):
        _submit(client, st, aid, _answers(s.questions, right))
    assert _results(client, teacher, s.test["id"]).json()["test"]["average_score"] == 1.3


def test_results_roles_random_and_malformed_ids(client, setup, teacher, admin):
    s = setup(students=1)
    (st,) = s.students
    assert _results(client, teacher, uuid.uuid4()).status_code == 404
    assert client.get("/test/not-a-uuid/results", headers=teacher.headers).status_code == 422
    assert _results(client, st, s.test["id"]).status_code == 403
    assert _results(client, admin, s.test["id"]).status_code == 403
    assert client.get(f"/test/{s.test['id']}/results").status_code == 401


# -------------------------------- extra: sheet ---------------------------------
def test_sheet_before_submit_409_and_status_unchanged(client, setup, teacher):
    s = setup(students=1)
    (st,), (aid,) = s.students, s.assignments
    resp = _sheet(client, teacher, aid)
    assert resp.status_code == 409 and resp.json() == {"detail": "Not submitted yet"}
    assert _status(aid) == models.SubmissionStatus.assigned
    _open(client, st, aid)
    resp = _sheet(client, teacher, aid)
    assert resp.status_code == 409 and resp.json() == {"detail": "Not submitted yet"}
    assert _status(aid) == models.SubmissionStatus.in_progress


def test_sheet_roles_random_and_malformed_ids(client, setup, teacher, admin):
    s = setup(students=1)
    (st,), (aid,) = s.students, s.assignments
    _submit(client, st, aid, {})
    assert _sheet(client, teacher, uuid.uuid4()).status_code == 404
    assert client.get("/test/assignments/nope/sheet", headers=teacher.headers).status_code == 422
    assert _sheet(client, st, aid).status_code == 403  # even the student who owns it
    assert _sheet(client, admin, aid).status_code == 403
    assert client.get(f"/test/assignments/{aid}/sheet").status_code == 401


def test_teacher_reads_write_no_audit_rows(client, setup, teacher):
    s = setup(students=1)
    _submit(client, s.students[0], s.assignments[0], {})
    before = _audit_count()
    assert _results(client, teacher, s.test["id"]).status_code == 200
    assert _sheet(client, teacher, s.assignments[0]).status_code == 200
    assert _audit_count() == before


def test_old_flat_results_route_removed(client, teacher):
    # Falls into GET /test/{test_id}, where "results" isn't a UUID.
    assert client.get("/test/results", headers=teacher.headers).status_code == 422
