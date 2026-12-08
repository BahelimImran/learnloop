"""S-006 QA: UC 19 Track progress (changed). Complements test_s006_dev.py (not duplicated here).

GET /test/{test_id}/results and GET /test/assignments/{assignment_id}/sheet.
"""
import json
import uuid

import pytest

from app import models
from app.database import SessionLocal

# Reuse the developer's helpers and the `setup` fixture (tests/ has no package, so this imports).
from test_s006_dev import (  # noqa: F401
    ROW_KEYS, RESULT_KEYS, _answers, _audit_count, _open, _results, _sheet, _status, _submit, _wrong,
    setup,
)

FORBIDDEN = ("hashed_password", "password", "access_token", "refresh_token", "mobile", "ip_address",
             "Traceback")


def _set_user(user_id, **fields):
    with SessionLocal() as s:
        u = s.get(models.User, user_id)
        for k, v in fields.items():
            setattr(u, k, v)
        s.commit()


# --------------------------- AC 1 / 2: counts on both endpoints -------------------------
def test_ac1_five_assigned_three_submitted_both_endpoints_agree(client, setup, teacher):
    s = setup(n=10, students=5)
    for st, aid, right in zip(s.students[:3], s.assignments[:3], (6, 8, 10)):
        _submit(client, st, aid, _answers(s.questions, right))
    from_results = _results(client, teacher, s.test["id"]).json()["test"]
    (from_list,) = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()
    for t in (from_results, from_list):
        assert (t["assigned_count"], t["attempted_count"], t["average_score"]) == (5, 3, 8.0)
        assert t["in_progress_count"] == 0 and t["total"] == 10


def test_ac2_no_submissions_average_null_both_endpoints(client, setup, teacher):
    s = setup(n=3, students=3)
    from_results = _results(client, teacher, s.test["id"]).json()["test"]
    (from_list,) = client.get(f"/test/class/{s.room.id}", headers=teacher.headers).json()
    assert from_results["average_score"] is None and from_list["average_score"] is None
    assert from_results["attempted_count"] == 0 and from_results["assigned_count"] == 3


def test_rule2_in_progress_counted_separately_not_attempted(client, setup, teacher):
    s = setup(n=2, students=3)
    _open(client, s.students[0], s.assignments[0])
    _open(client, s.students[1], s.assignments[1])
    _submit(client, s.students[1], s.assignments[1], _answers(s.questions, 2))
    t = _results(client, teacher, s.test["id"]).json()["test"]
    assert (t["assigned_count"], t["in_progress_count"], t["attempted_count"]) == (3, 1, 1)
    assert t["average_score"] == 2.0


def test_rule3_average_ignores_unsubmitted_even_with_zero_score_submission(client, setup, teacher):
    s = setup(n=4, students=3)
    _submit(client, s.students[0], s.assignments[0], {})  # 0/4, still counts
    _submit(client, s.students[1], s.assignments[1], _answers(s.questions, 4))
    _open(client, s.students[2], s.assignments[2])
    t = _results(client, teacher, s.test["id"]).json()["test"]
    assert t["attempted_count"] == 2 and t["average_score"] == 2.0


def test_all_zero_scores_average_is_zero_not_null(client, setup, teacher):
    s = setup(n=3, students=2)
    for st, aid in zip(s.students, s.assignments):
        _submit(client, st, aid, {})
    assert _results(client, teacher, s.test["id"]).json()["test"]["average_score"] == 0.0


# --------------------------------- AC 3: ownership -------------------------------------
def test_ac3_second_teacher_404_on_results_and_sheet_and_no_leak(client, setup, teacher2):
    s = setup(students=1)
    _submit(client, s.students[0], s.assignments[0], {})
    r = _results(client, teacher2, s.test["id"])
    sh = _sheet(client, teacher2, s.assignments[0])
    assert r.status_code == 404 and sh.status_code == 404
    for body in (r.text, sh.text):
        assert s.students[0].email not in body and s.test["title"] not in body


def test_other_teachers_class_same_teacher_second_class_isolated(client, setup, teacher):
    a = setup(n=2, students=1, title="Class A test")
    b = setup(n=2, students=2, title="Class B test")  # make_class gives a fresh class
    assert b.room.id != a.room.id
    ra = _results(client, teacher, a.test["id"]).json()
    rb = _results(client, teacher, b.test["id"]).json()
    assert {r["assignment_id"] for r in ra["students"]} == set(a.assignments)
    assert {r["assignment_id"] for r in rb["students"]} == set(b.assignments)
    assert not ({r["student_email"] for r in ra["students"]} & {r["student_email"] for r in rb["students"]})
    # A teacher's class list shows only that class's tests.
    (only_a,) = client.get(f"/test/class/{a.room.id}", headers=teacher.headers).json()
    assert only_a["id"] == a.test["id"] and only_a == ra["test"]


def test_sheet_of_assignment_in_another_class_of_same_teacher_still_owner_ok(client, setup, teacher):
    # The owner may open any of their own classes' sheets (ownership via the assignment's class).
    s = setup(n=2, students=1)
    _submit(client, s.students[0], s.assignments[0], _answers(s.questions, 1))
    assert _sheet(client, teacher, s.assignments[0]).status_code == 200


def test_results_for_a_test_whose_class_belongs_to_teacher2_is_404_for_teacher1(client, setup, teacher, make_user, make_class, syllabus, make_question):
    t2 = make_user("teacher")
    room = make_class(t2)
    q = make_question()
    resp = client.post("/test/create", json={"class_id": str(room.id), "title": "T2 test",
                                             "subject_id": syllabus.maths.id,
                                             "question_ids": [str(q.id)]}, headers=t2.headers)
    assert resp.status_code == 201, resp.text
    assert _results(client, teacher, resp.json()["id"]).status_code == 404
    assert _results(client, t2, resp.json()["id"]).status_code == 200


# --------------------------------- AC 4: sheet content ---------------------------------
def test_ac4_sheet_shows_that_students_choices_not_another_students(client, setup, teacher):
    s = setup(n=3, students=2)
    q = s.questions
    _submit(client, s.students[0], s.assignments[0], {x["id"]: x["correct_key"] for x in q})
    _submit(client, s.students[1], s.assignments[1], {x["id"]: _wrong(x["correct_key"]) for x in q})
    good = _sheet(client, teacher, s.assignments[0]).json()
    bad = _sheet(client, teacher, s.assignments[1]).json()
    assert (good["score"], good["student_email"]) == (3, s.students[0].email)
    assert (bad["score"], bad["student_email"]) == (0, s.students[1].email)
    assert [x["chosen_key"] for x in good["questions"]] == [x["correct_key"] for x in q]
    assert [x["chosen_key"] for x in bad["questions"]] == [_wrong(x["correct_key"]) for x in q]
    assert s.students[1].email not in json.dumps(good) and s.students[0].email not in json.dumps(bad)


def test_sheet_equals_student_own_result_with_blank_answer_and_explanations(client, setup, teacher):
    s = setup(n=3, students=1)
    q = s.questions
    st, aid = s.students[0], s.assignments[0]
    _submit(client, st, aid, {q[0]["id"]: q[0]["correct_key"], q[1]["id"]: _wrong(q[1]["correct_key"])})
    sheet = _sheet(client, teacher, aid).json()
    own = client.get(f"/test/student/results/{aid}", headers=st.headers).json()
    assert {k: v for k, v in sheet.items() if k != "student_email"} == own
    blank = sheet["questions"][2]
    assert blank["chosen_key"] is None and blank["is_correct"] is False
    assert all(x["explanation"] for x in sheet["questions"])
    assert set(sheet) == RESULT_KEYS | {"student_email"}


def test_sheet_409_becomes_200_after_student_submits(client, setup, teacher):
    s = setup(n=2, students=1)
    st, aid = s.students[0], s.assignments[0]
    _open(client, st, aid)
    assert _sheet(client, teacher, aid).status_code == 409
    assert _status(aid) == models.SubmissionStatus.in_progress
    _submit(client, st, aid, _answers(s.questions, 2))
    resp = _sheet(client, teacher, aid)
    assert resp.status_code == 200 and resp.json()["score"] == 2
    # results row flips too
    (row,) = _results(client, teacher, s.test["id"]).json()["students"]
    assert row["status"] == "completed" and row["score"] == 2


def test_sheet_for_assigned_never_opened_is_409_and_does_not_start_it(client, setup, teacher):
    s = setup(students=1)
    assert _sheet(client, teacher, s.assignments[0]).status_code == 409
    assert _status(s.assignments[0]) == models.SubmissionStatus.assigned
    # and the student's own start still audits normally afterwards (teacher read had no side effect)
    _open(client, s.students[0], s.assignments[0])
    assert _status(s.assignments[0]) == models.SubmissionStatus.in_progress


# ------------------------------- roles, pending, deleted -------------------------------
def test_pending_teacher_403_on_both(client, setup, teacher):
    s = setup(students=1)
    _submit(client, s.students[0], s.assignments[0], {})
    _set_user(teacher.id, approved_at=None)
    for resp in (_results(client, teacher, s.test["id"]), _sheet(client, teacher, s.assignments[0])):
        assert resp.status_code == 403
        assert resp.json()["detail"] == "Teacher account awaiting approval"


def test_results_after_test_deleted_is_404(client, setup, teacher):
    s = setup(n=2, students=0)
    assert client.delete(f"/test/{s.test['id']}", headers=teacher.headers).status_code == 204
    assert _results(client, teacher, s.test["id"]).status_code == 404


def test_assigned_test_cannot_be_deleted_so_results_stay_reachable(client, setup, teacher):
    s = setup(n=2, students=1)
    assert client.delete(f"/test/{s.test['id']}", headers=teacher.headers).status_code == 409
    assert _results(client, teacher, s.test["id"]).status_code == 200


def test_other_student_cannot_read_sheet_or_results(client, setup, make_user):
    s = setup(students=1)
    _submit(client, s.students[0], s.assignments[0], {})
    other = make_user("student")
    assert _sheet(client, other, s.assignments[0]).status_code == 403
    assert _results(client, other, s.test["id"]).status_code == 403


def test_disabled_student_still_listed_in_results_documents_behaviour(client, setup, teacher):
    # KNOWN #32 area: an admin-disabled student keeps their assignment row, so it still shows.
    s = setup(n=2, students=2)
    _submit(client, s.students[0], s.assignments[0], _answers(s.questions, 1))
    _set_user(s.students[0].id, is_active=False)
    body = _results(client, teacher, s.test["id"]).json()
    assert len(body["students"]) == 2 and body["test"]["assigned_count"] == 2
    assert _sheet(client, teacher, s.assignments[0]).status_code == 200


# ------------------------------- bad ids, no 500, no leaks -----------------------------
@pytest.mark.parametrize("bad", ["not-a-uuid", "1", "0" * 5000, "%00", "..%2F..%2Fetc", "null",
                                 "00000000-0000-0000-0000-00000000000g"])
def test_malformed_ids_never_500(client, teacher, bad):
    for path in (f"/test/{bad}/results", f"/test/assignments/{bad}/sheet"):
        resp = client.get(path, headers=teacher.headers)
        assert resp.status_code in (404, 422), (path[:60], resp.status_code)
        assert "Traceback" not in resp.text


def test_nil_and_random_uuid_404(client, teacher):
    for u in ("00000000-0000-0000-0000-000000000000", str(uuid.uuid4())):
        assert client.get(f"/test/{u}/results", headers=teacher.headers).status_code == 404
        assert client.get(f"/test/assignments/{u}/sheet", headers=teacher.headers).status_code == 404


def test_no_token_and_garbage_token_401(client, setup):
    s = setup(students=1)
    bad = {"Authorization": "Bearer garbage"}
    for path in (f"/test/{s.test['id']}/results", f"/test/assignments/{s.assignments[0]}/sheet"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=bad).status_code == 401


def test_bodies_have_no_secrets_or_extra_user_data(client, setup, teacher):
    s = setup(n=2, students=2)
    _submit(client, s.students[0], s.assignments[0], _answers(s.questions, 1))
    results = _results(client, teacher, s.test["id"])
    sheet = _sheet(client, teacher, s.assignments[0])
    for resp in (results, sheet):
        assert resp.status_code == 200
        low = resp.text.lower()
        for word in FORBIDDEN:
            assert word.lower() not in low, word
    assert all(set(r) == ROW_KEYS for r in results.json()["students"])


def test_rows_tie_break_stable_and_results_order_stable_across_calls(client, setup, teacher):
    s = setup(n=2, emails=["b-s6qa@example.com", "a-s6qa@example.com", "c-s6qa@example.com"])
    first = [r["student_email"] for r in _results(client, teacher, s.test["id"]).json()["students"]]
    again = [r["student_email"] for r in _results(client, teacher, s.test["id"]).json()["students"]]
    assert first == again == sorted(first)


def test_reads_do_not_change_state_or_audit(client, setup, teacher):
    s = setup(n=2, students=2)
    _submit(client, s.students[0], s.assignments[0], _answers(s.questions, 1))
    _open(client, s.students[1], s.assignments[1])
    before = (_audit_count(), _status(s.assignments[0]), _status(s.assignments[1]))
    for _ in range(2):
        _results(client, teacher, s.test["id"])
        _sheet(client, teacher, s.assignments[0])
        _sheet(client, teacher, s.assignments[1])  # 409
    assert (_audit_count(), _status(s.assignments[0]), _status(s.assignments[1])) == before


def test_old_flat_results_route_is_422_for_every_role_not_200_or_500(client, teacher, student, admin):
    assert client.get("/test/results", headers=teacher.headers).status_code == 422
    assert client.get("/test/results", headers=student.headers).status_code in (403, 422)
    assert client.get("/test/results", headers=admin.headers).status_code in (403, 422)
    assert client.get("/test/results").status_code == 401


def test_results_rows_total_matches_snapshot_count_after_bank_question_deleted(client, setup, teacher):
    s = setup(n=3, students=1)
    _submit(client, s.students[0], s.assignments[0], _answers(s.questions, 2))
    with SessionLocal() as db:
        from datetime import datetime, timezone
        for q in db.query(models.Question).all():
            q.deleted_at = datetime.now(timezone.utc)
        db.commit()
    body = _results(client, teacher, s.test["id"]).json()
    assert body["students"][0]["total"] == 3 and body["test"]["question_count"] == 3
    assert _sheet(client, teacher, s.assignments[0]).json()["score"] == 2
