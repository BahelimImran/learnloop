// Use case 21: Browse question bank - grade -> subject -> chapter -> topics -> difficulty picker
import { useEffect, useId, useState } from "react";
import api, { getErrorMessage } from "../api";

const GRADES = Array.from({ length: 12 }, (_, i) => i + 1);

const DIFFICULTIES = [
  { value: "easy", label: "Easy" },
  { value: "medium", label: "Medium" },
  { value: "hard", label: "Hard" },
];

const EMPTY_SELECTION = {
  grade: null,
  subjectId: null,
  chapterId: null,
  topicIds: [],
  difficulty: null,
};

/**
 * Props:
 * - grade: number | null. The fixed grade when gradeLocked, otherwise the default grade.
 * - gradeLocked: bool. When true the grade select is shown disabled (e.g. it comes from the class).
 * - value: {grade, subjectId, chapterId, topicIds: [], difficulty}. difficulty null = Any.
 * - onChange(nextValue)
 * - allowMixed: bool. Adds a "Mixed" difficulty option (used by test generation).
 * - allowAny: bool. Shows the "Any" difficulty option (default true). Use case 23 (generate)
 *   turns it off because the API needs easy/medium/hard/mixed.
 * - subjectLocked: bool. Shows the subject select disabled at value.subjectId. Use case 15
 *   ("Add questions" while building a test) keeps the test's subject fixed.
 */
export default function SyllabusPicker({
  grade = null,
  gradeLocked = false,
  value,
  onChange,
  allowMixed = false,
  allowAny = true,
  subjectLocked = false,
}) {
  const uid = useId();
  const current = { ...EMPTY_SELECTION, ...(value || {}) };
  const activeGrade = gradeLocked ? grade : current.grade ?? grade ?? null;

  const [syllabus, setSyllabus] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // A locked grade always wins: keep value.grade in step with it.
  useEffect(() => {
    if (gradeLocked && grade != null && current.grade !== grade) {
      onChange({ ...EMPTY_SELECTION, grade, difficulty: current.difficulty });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gradeLocked, grade]);

  // Use case 21: load GET /syllabus/{grade} whenever the grade changes.
  useEffect(() => {
    if (activeGrade == null) {
      setSyllabus(null);
      setError("");
      setLoading(false);
      return undefined;
    }
    let ignore = false;
    setLoading(true);
    setError("");
    setSyllabus(null);
    api
      .get(`/syllabus/${activeGrade}`)
      .then((res) => {
        if (!ignore) setSyllabus(res.data);
      })
      .catch((err) => {
        if (!ignore) setError(getErrorMessage(err, "Couldn't load the syllabus for this grade."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [activeGrade, reloadKey]);

  const subjects = syllabus?.subjects || [];
  const subject = subjects.find((s) => s.id === current.subjectId) || null;
  const chapters = subject?.chapters || [];
  const chapter = chapters.find((c) => c.id === current.chapterId) || null;
  const topics = chapter?.topics || [];

  // Each parent change resets the fields that depend on it.
  function handleGrade(e) {
    const next = Number(e.target.value) || null;
    onChange({ ...EMPTY_SELECTION, grade: next, difficulty: current.difficulty });
  }

  function handleSubject(e) {
    onChange({
      ...current,
      grade: activeGrade,
      subjectId: Number(e.target.value) || null,
      chapterId: null,
      topicIds: [],
    });
  }

  function handleChapter(e) {
    onChange({ ...current, grade: activeGrade, chapterId: Number(e.target.value) || null, topicIds: [] });
  }

  function toggleTopic(topicId) {
    const has = current.topicIds.includes(topicId);
    const topicIds = has ? current.topicIds.filter((t) => t !== topicId) : [...current.topicIds, topicId];
    onChange({ ...current, grade: activeGrade, topicIds });
  }

  function handleDifficulty(e) {
    onChange({ ...current, grade: activeGrade, difficulty: e.target.value || null });
  }

  const showSelects = !loading && !error && subjects.length > 0;

  return (
    <div>
      <div className="grid grid-2" style={{ rowGap: 0 }}>
        <div className="field">
          <label htmlFor={`${uid}-grade`}>Grade</label>
          <select
            id={`${uid}-grade`}
            value={activeGrade ?? ""}
            onChange={handleGrade}
            disabled={gradeLocked}
          >
            <option value="" disabled>
              Choose a grade
            </option>
            {GRADES.map((g) => (
              <option key={g} value={g}>
                Class {g}
              </option>
            ))}
          </select>
        </div>

        {showSelects && (
          <>
            <div className="field">
              <label htmlFor={`${uid}-subject`}>Subject</label>
              <select
                id={`${uid}-subject`}
                value={current.subjectId ?? ""}
                onChange={handleSubject}
                disabled={subjectLocked}
              >
                <option value="" disabled>
                  Choose a subject
                </option>
                {subjects.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor={`${uid}-chapter`}>Chapter</label>
              <select
                id={`${uid}-chapter`}
                value={current.chapterId ?? ""}
                onChange={handleChapter}
                disabled={!subject}
              >
                <option value="" disabled>
                  {subject ? "Choose a chapter" : "Choose a subject first"}
                </option>
                {chapters.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.number}. {c.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor={`${uid}-difficulty`}>Difficulty</label>
              <select id={`${uid}-difficulty`} value={current.difficulty ?? ""} onChange={handleDifficulty}>
                {allowAny ? (
                  <option value="">Any</option>
                ) : (
                  <option value="" disabled>
                    Choose a difficulty
                  </option>
                )}
                {DIFFICULTIES.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
                {allowMixed && <option value="mixed">Mixed</option>}
              </select>
            </div>
          </>
        )}
      </div>

      {loading && (
        <p className="text-muted" role="status">
          Loading syllabus...
        </p>
      )}

      {error && (
        <div className="alert alert-error">
          {error}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
      )}

      {!loading && !error && syllabus && subjects.length === 0 && (
        <div className="empty-state">
          <p>No question bank for Class {activeGrade} yet.</p>
        </div>
      )}

      {showSelects && chapter && topics.length > 0 && (
        <fieldset className="field">
          <legend>Topics (optional, pick any)</legend>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {topics.map((t) => {
              const checked = current.topicIds.includes(t.id);
              return (
                <label key={t.id} className={`check-row ${checked ? "checked" : ""}`}>
                  <input type="checkbox" checked={checked} onChange={() => toggleTopic(t.id)} />
                  {t.name}
                </label>
              );
            })}
          </div>
        </fieldset>
      )}

      {showSelects && chapter && topics.length === 0 && (
        <p className="text-muted" style={{ fontSize: "0.85rem" }}>
          This chapter has no topics listed.
        </p>
      )}
    </div>
  );
}
