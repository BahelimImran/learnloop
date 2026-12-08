"""Scoring (D-001, services/scoring.py, S-005).

A pure function: no DB access, no I/O, so it can be unit-tested on its own.
Business rules (S-005, UC 18): 1 mark per correct answer, no negative marking,
a blank answer is not correct. Total = number of questions in the test.
"""
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence


# Use case 18: SUBMIT TEST - one assignment_answers row to write (ADR-003)
@dataclass(frozen=True)
class AnswerRowSpec:
    test_question_id: str
    chosen_key: Optional[str]  # None = left blank
    is_correct: bool


# ---------------------------------------------------------------------------
# Use case 18: SUBMIT TEST - score a submission against the test snapshot.
# test_questions: objects with .id and .body (the snapshot MCQ body, {"correct": "B", ...}).
# answers: test_question_id (str) -> "A".."D" or None. A question missing from answers is
# blank. Keys that aren't questions of this test are ignored here; the caller rejects
# them (422) before scoring.
# Returns (one row per test question, in the given order; score; total).
# ---------------------------------------------------------------------------
def score_submission(
    test_questions: Sequence[Any], answers: Mapping[str, Optional[str]]
) -> tuple[list[AnswerRowSpec], int, int]:
    rows: list[AnswerRowSpec] = []
    for tq in test_questions:
        qid = str(tq.id)
        chosen = answers.get(qid)
        is_correct = chosen is not None and chosen == tq.body["correct"]
        rows.append(AnswerRowSpec(test_question_id=qid, chosen_key=chosen, is_correct=is_correct))
    score = sum(1 for row in rows if row.is_correct)
    return rows, score, len(rows)
