// Use case 22: Write own question - create / edit one MCQ in a modal
import { useEffect, useId, useRef, useState } from "react";
import api, { getErrorMessage } from "../api";
import SyllabusPicker from "./SyllabusPicker";

const OPTION_KEYS = ["A", "B", "C", "D"];
const MAX_TOPICS = 10;

function initialState(question, defaultGrade) {
  if (question) {
    return {
      filters: {
        grade: question.grade,
        subjectId: question.subject_id,
        chapterId: question.chapter_id,
        topicIds: (question.topics || []).map((t) => t.id),
        difficulty: question.difficulty,
      },
      text: question.text,
      options: OPTION_KEYS.map((k) => question.options.find((o) => o.key === k)?.text || ""),
      correctIndex: OPTION_KEYS.indexOf(question.correct_key),
      explanation: question.explanation,
    };
  }
  return {
    filters: { grade: defaultGrade, subjectId: null, chapterId: null, topicIds: [], difficulty: null },
    text: "",
    options: ["", "", "", ""],
    correctIndex: null, // no default: the teacher must mark one (rule 2)
    explanation: "",
  };
}

// Same rules as the API (QuestionWrite), checked first so the teacher gets quick feedback.
function validate(form) {
  const f = form.filters;
  if (f.subjectId == null || f.chapterId == null) return "Choose a subject and a chapter.";
  if (!f.difficulty) return "Choose a difficulty.";
  if (f.topicIds.length > MAX_TOPICS) return `Pick at most ${MAX_TOPICS} topics.`;
  if (!form.text.trim()) return "Type the question.";
  const trimmed = form.options.map((o) => o.trim());
  const emptyAt = trimmed.findIndex((o) => !o);
  if (emptyAt !== -1) return `Option ${OPTION_KEYS[emptyAt]} is empty.`;
  const seen = new Set();
  for (const o of trimmed) {
    const norm = o.toLowerCase();
    if (seen.has(norm)) return `Options must all be different: "${o}" appears twice.`;
    seen.add(norm);
  }
  if (form.correctIndex == null) return "Mark the correct option.";
  if (!form.explanation.trim()) return "Add an explanation. Students see it after they submit.";
  return "";
}

/**
 * Props:
 * - question: QuestionOut to edit, or null to create a new one.
 * - defaultGrade: grade the picker starts at when creating.
 * - onSaved(questionOut, isNew): called after a successful save.
 * - onClose()
 */
export default function QuestionForm({ question = null, defaultGrade = 6, onSaved, onClose }) {
  const uid = useId();
  const isNew = !question;
  const [initial] = useState(() => initialState(question, defaultGrade));
  const [form, setForm] = useState(initial);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const textRef = useRef(null);
  const dirty = JSON.stringify(form) !== JSON.stringify(initial);

  useEffect(() => {
    textRef.current?.focus();
  }, []);

  // Cancel and Escape ask before throwing away typed work. Nothing closes mid-save.
  function requestClose() {
    if (saving) return;
    if (dirty && !window.confirm("Discard your changes?")) return;
    onClose();
  }

  useEffect(() => {
    function onKey(e) {
      if (e.key === "Escape") requestClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // requestClose only reads saving, dirty and onClose
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saving, dirty, onClose]);

  function setOption(index, value) {
    setForm((prev) => ({ ...prev, options: prev.options.map((o, i) => (i === index ? value : o)) }));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    const problem = validate(form);
    if (problem) {
      setError(problem);
      return;
    }
    setError("");
    setSaving(true);
    const body = {
      chapter_id: form.filters.chapterId,
      topic_ids: form.filters.topicIds,
      difficulty: form.filters.difficulty,
      text: form.text,
      options: form.options,
      correct_index: form.correctIndex,
      explanation: form.explanation,
    };
    try {
      const res = isNew ? await api.post("/questions", body) : await api.put(`/questions/${question.id}`, body);
      onSaved(res.data, isNew);
    } catch (err) {
      setError(getErrorMessage(err, "Couldn't save the question."));
      setSaving(false);
    }
  }

  // The backdrop doesn't close the form, so a stray click can't lose typed work.
  return (
    <div className="modal-backdrop">
      <div className="modal-card modal-card-wide" role="dialog" aria-modal="true" aria-labelledby={`${uid}-title`}>
        <h2 id={`${uid}-title`} className="page-title" style={{ fontSize: "1.4rem", marginBottom: 6 }}>
          {isNew ? "New question" : "Edit question"}
        </h2>
        <p className="field-hint" style={{ marginBottom: 18 }}>
          Other teachers can't see your questions. Students see the question, options and explanation
          when you use it in a test, so don't include student names or personal details.
          {!isNew && " Tests that already use this question keep the old version."}
        </p>

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <SyllabusPicker
            grade={defaultGrade}
            value={form.filters}
            onChange={(filters) => setForm((prev) => ({ ...prev, filters }))}
            allowAny={false}
          />

          <div className="field">
            <label htmlFor={`${uid}-text`}>Question</label>
            <textarea
              id={`${uid}-text`}
              ref={textRef}
              maxLength={1000}
              value={form.text}
              onChange={(e) => setForm((prev) => ({ ...prev, text: e.target.value }))}
            />
          </div>

          <fieldset className="field">
            <legend>Options (choose the correct one)</legend>
            {OPTION_KEYS.map((key, i) => (
              <div key={key} className="option-edit-row">
                <input
                  type="radio"
                  name={`${uid}-correct`}
                  id={`${uid}-correct-${key}`}
                  checked={form.correctIndex === i}
                  onChange={() => setForm((prev) => ({ ...prev, correctIndex: i }))}
                  aria-label={`Option ${key} is correct`}
                />
                <label htmlFor={`${uid}-option-${key}`} style={{ margin: 0, minWidth: 18 }}>
                  {key}.
                </label>
                <input
                  type="text"
                  id={`${uid}-option-${key}`}
                  maxLength={300}
                  value={form.options[i]}
                  onChange={(e) => setOption(i, e.target.value)}
                />
              </div>
            ))}
          </fieldset>

          <div className="field">
            <label htmlFor={`${uid}-explanation`}>Explanation</label>
            <textarea
              id={`${uid}-explanation`}
              maxLength={2000}
              value={form.explanation}
              onChange={(e) => setForm((prev) => ({ ...prev, explanation: e.target.value }))}
            />
            <p className="field-hint">Students see this after they submit the test.</p>
          </div>

          <div style={{ display: "flex", gap: 10 }}>
            <button type="button" className="btn btn-ghost" onClick={requestClose} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving..." : isNew ? "Save question" : "Save changes"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
