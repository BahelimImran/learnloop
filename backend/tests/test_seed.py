"""Seed loader tests (D-001, ADR-004) against the REAL backend/seed/*.json files.

Each test starts from an empty test database (conftest truncates after every test),
and the `seeded` fixture runs the loader, so other test files stay deterministic.
"""
import json
from collections import Counter

import pytest
from sqlalchemy import func

from app import models, seed
from app.database import SessionLocal

pytestmark = pytest.mark.seed


@pytest.fixture
def seeded(capsys):
    assert seed.main([]) == 0
    capsys.readouterr()  # drop the loader's output


def counts(db):
    return {
        "subjects": db.query(models.Subject).count(),
        "chapters": db.query(models.Chapter).count(),
        "topics": db.query(models.Topic).count(),
        "questions": db.query(models.Question).count(),
        "question_topics": db.query(models.QuestionTopic).count(),
    }


def class6_questions(db):
    return (
        db.query(models.Question)
        .join(models.Chapter).join(models.Subject)
        .filter(models.Subject.grade == 6)
    )


def test_seed_class6_counts(seeded, db):
    subjects = db.query(models.Subject).filter(models.Subject.grade == 6).all()
    assert sorted(s.slug for s in subjects) == ["maths", "science"]
    chapters = (
        db.query(models.Chapter).join(models.Subject).filter(models.Subject.grade == 6).count()
    )
    assert chapters == 22
    assert class6_questions(db).count() == 242
    # all seeded questions are shared bank questions
    assert db.query(models.Question).filter(models.Question.owner_id.isnot(None)).count() == 0
    assert db.query(models.Question).filter(models.Question.deleted_at.isnot(None)).count() == 0


def test_seed_every_class6_chapter_has_10_questions_and_3_topics(seeded, db):
    chapters = (
        db.query(models.Chapter).join(models.Subject).filter(models.Subject.grade == 6).all()
    )
    q_per_chapter = dict(
        db.query(models.Question.chapter_id, func.count()).group_by(models.Question.chapter_id).all()
    )
    short = []
    for ch in chapters:
        n_topics = db.query(models.Topic).filter(models.Topic.chapter_id == ch.id).count()
        n_q = q_per_chapter.get(ch.id, 0)
        if n_q < 10 or n_topics < 3:
            short.append((ch.subject.slug, ch.number, ch.name, f"questions={n_q}", f"topics={n_topics}"))
    assert not short, short


def test_seed_class7_to_10_have_chapters_but_no_questions(seeded, db):
    for grade in (7, 8, 9, 10):
        subjects = db.query(models.Subject).filter(models.Subject.grade == grade).all()
        assert sorted(s.slug for s in subjects) == ["maths", "science"], grade
        for s in subjects:
            assert db.query(models.Chapter).filter(models.Chapter.subject_id == s.id).count() > 0, (grade, s.slug)
        n_q = (
            db.query(models.Question).join(models.Chapter).join(models.Subject)
            .filter(models.Subject.grade == grade).count()
        )
        assert n_q == 0, grade
    # grades with no seed file stay empty
    assert db.query(models.Subject).filter(models.Subject.grade.in_([1, 2, 3, 4, 5, 11, 12])).count() == 0


def test_seed_second_run_inserts_nothing(seeded, db, capsys):
    before = counts(db)
    assert seed.main([]) == 0
    out = capsys.readouterr().out
    assert "questions inserted=0" in out
    assert "inserted=0, updated=0" in out
    assert counts(db) == before
    assert before["questions"] == 242


def test_seed_syllabus_endpoint_serves_seeded_class6(seeded, client, teacher):
    resp = client.get("/syllabus/6", headers=teacher.headers)
    assert resp.status_code == 200
    subjects = resp.json()["subjects"]
    assert len(subjects) == 2
    assert sum(len(s["chapters"]) for s in subjects) == 22
    # a Class 8 chapter exists with no topics
    c8 = client.get("/syllabus/8", headers=teacher.headers).json()
    assert len(c8["subjects"]) == 2


def test_seed_questions_are_well_formed(seeded, db):
    bad = []
    rows = db.query(models.Question).all()
    assert rows
    for q in rows:
        body = q.body
        opts = body.get("options", [])
        texts = [o["text"].strip().casefold() for o in opts]
        if (
            [o["key"] for o in opts] != ["A", "B", "C", "D"]
            or len(set(texts)) != 4
            or any(not t for t in texts)
            or body.get("correct") not in ("A", "B", "C", "D")
            or not q.explanation.strip()
            or not q.text.strip()
        ):
            bad.append(str(q.id))
    assert not bad, f"{len(bad)} malformed questions, e.g. {bad[:3]}"


def test_seed_every_question_topic_belongs_to_its_chapter(seeded, db):
    mismatched = (
        db.query(models.QuestionTopic)
        .join(models.Question, models.Question.id == models.QuestionTopic.question_id)
        .join(models.Topic, models.Topic.id == models.QuestionTopic.topic_id)
        .filter(models.Topic.chapter_id != models.Question.chapter_id)
        .count()
    )
    assert mismatched == 0


def test_seed_correct_letter_distribution_per_subject(seeded, db):
    per_subject = {}
    for q in class6_questions(db).all():
        per_subject.setdefault(q.chapter.subject.slug, Counter())[q.body["correct"]] += 1
    assert set(per_subject) == {"maths", "science"}
    problems = []
    for slug, dist in per_subject.items():
        total = sum(dist.values())
        for letter in "ABCD":
            share = dist[letter] / total
            if not 0.15 <= share <= 0.35:
                problems.append(f"{slug} {letter}: {share:.0%} ({dict(dist)})")
    assert not problems, problems


def test_seed_correct_option_is_not_usually_the_longest(seeded, db):
    """Guards against a test-wise pattern: students could pick the longest option.
    By chance the longest option is correct ~25% of the time; fail above 40%."""
    stats = {}
    for q in class6_questions(db).all():
        lengths = [len(o["text"]) for o in q.body["options"]]
        longest_key = "ABCD"[lengths.index(max(lengths))]
        total, hits = stats.get(q.chapter.subject.slug, (0, 0))
        stats[q.chapter.subject.slug] = (total + 1, hits + (longest_key == q.body["correct"]))
    over = {s: f"{h}/{t} = {h / t:.0%}" for s, (t, h) in stats.items() if h / t > 0.40}
    assert not over, over


def test_seed_difficulty_mix_has_all_levels_per_chapter(seeded, db):
    """About 4 Easy / 4 Medium / 2 Hard per chapter (design). Each level must appear."""
    rows = (
        db.query(models.Question.chapter_id, models.Question.difficulty, func.count())
        .group_by(models.Question.chapter_id, models.Question.difficulty).all()
    )
    by_chapter = {}
    for chapter_id, diff, n in rows:
        by_chapter.setdefault(chapter_id, {})[diff.value] = n
    missing = {c: d for c, d in by_chapter.items() if set(d) != {"easy", "medium", "hard"}}
    assert not missing, missing


def test_seed_no_duplicate_question_text_within_a_chapter(seeded, db):
    dupes = (
        db.query(models.Question.chapter_id, models.Question.text)
        .group_by(models.Question.chapter_id, models.Question.text)
        .having(func.count() > 1).count()
    )
    assert dupes == 0


# ---------------------------------------------------------------------------
# The loader rejects bad files and writes nothing
# ---------------------------------------------------------------------------
def good_question(**over):
    q = {"difficulty": "easy", "topics": ["T1"], "text": "What is 1+1?",
         "options": ["1", "2", "3", "4"], "correct": "B", "explanation": "Because 1+1=2."}
    q.update(over)
    return q


def seed_file(questions, grade=6, slug="tmp", number=1):
    return {
        "grade": grade, "subject": {"slug": slug, "name": "Tmp", "sort_order": 1},
        "source": "test", "chapters": [
            {"number": number, "name": "Ch", "topics": ["T1"], "questions": questions}
        ],
    }


BAD_QUESTIONS = {
    "duplicate_options": good_question(options=["1", "2", "2", "4"]),
    "duplicate_options_ignoring_case": good_question(options=["Yes", "yes ", "3", "4"]),
    "correct_E": good_question(correct="E"),
    "correct_lowercase_missing": good_question(correct=""),
    "unlisted_topic": good_question(topics=["Not listed"]),
    "three_options": good_question(options=["1", "2", "3"]),
    "five_options": good_question(options=["1", "2", "3", "4", "5"]),
    "empty_option": good_question(options=["1", "", "3", "4"]),
    "missing_explanation": {k: v for k, v in good_question().items() if k != "explanation"},
    "empty_text": good_question(text="  "),
    "bad_difficulty": good_question(difficulty="impossible"),
}


@pytest.mark.parametrize("name", sorted(BAD_QUESTIONS))
def test_loader_rejects_bad_question_and_writes_nothing(name, tmp_path, db, capsys):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(seed_file([BAD_QUESTIONS[name]])), encoding="utf-8")
    assert seed.main([str(path)]) == 1
    err = capsys.readouterr().err
    assert "bad.json" in err
    assert counts(db) == {k: 0 for k in counts(db)}


def test_loader_rejects_duplicate_text_in_chapter(tmp_path, db):
    path = tmp_path / "dup.json"
    path.write_text(json.dumps(seed_file([good_question(), good_question()])), encoding="utf-8")
    assert seed.main([str(path)]) == 1
    assert db.query(models.Subject).count() == 0


@pytest.mark.parametrize("content", ["{not json", "[]", '{"grade": 13}'])
def test_loader_rejects_broken_files(content, tmp_path, db):
    path = tmp_path / "broken.json"
    path.write_text(content, encoding="utf-8")
    assert seed.main([str(path)]) == 1
    assert db.query(models.Subject).count() == 0


def test_loader_rejects_grade_out_of_range(tmp_path, db):
    path = tmp_path / "g.json"
    path.write_text(json.dumps(seed_file([good_question()], grade=13)), encoding="utf-8")
    assert seed.main([str(path)]) == 1
    assert db.query(models.Subject).count() == 0


def test_loader_one_bad_file_blocks_a_good_file(tmp_path, db):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(seed_file([good_question()], slug="ok")), encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(seed_file([good_question(correct="E")], slug="no")), encoding="utf-8")
    assert seed.main([str(good), str(bad)]) == 1
    assert counts(db) == {k: 0 for k in counts(db)}


def test_loader_accepts_a_good_temp_file(tmp_path, db):
    path = tmp_path / "ok.json"
    path.write_text(json.dumps(seed_file([good_question()])), encoding="utf-8")
    assert seed.main([str(path)]) == 0
    c = counts(db)
    assert (c["subjects"], c["chapters"], c["topics"], c["questions"], c["question_topics"]) == (1, 1, 1, 1, 1)
