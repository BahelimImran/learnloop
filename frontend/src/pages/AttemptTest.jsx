import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
// Use case 17: ATTEMPT TEST (Student) - one radio group per MCQ. Use case 18: SUBMIT TEST
export default function AttemptTest() {
  const { assignmentId } = useParams(); // ??-3 useParams /teacher/class/301 <- assignmentId
  const navigate = useNavigate();
  const [test, setTest] = useState(null);
  // { [question id]: "A" | "B" | "C" | "D" }. Kept in memory only: a refresh loses it (S-005 decision).
  const [answers, setAnswers] = useState({});
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const submittingRef = useRef(false);

  const resultPath = `/student/result/${assignmentId}`;

  // Use case 17: ATTEMPT TEST (Student) - GET /test/student/tests/{id}; 409 = already submitted
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setLoadError("");
    setNotFound(false);
    api
      .get(`/test/student/tests/${assignmentId}`)
      .then((res) => {
        if (!ignore) setTest(res.data);
      })
      .catch((err) => {
        if (ignore) return;
        setTest(null);
        const status = err.response?.status;
        if (status === 409) {
          navigate(resultPath, { replace: true });
          return;
        }
        // 422 = malformed ID in the URL: same as "not found" for the student.
        if (status === 404 || status === 422) setNotFound(true);
        else setLoadError(getErrorMessage(err, "Couldn't load this test."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [assignmentId, reloadKey, navigate, resultPath]);

  // Use case 17: ATTEMPT TEST - pick or clear one option per question
  function chooseAnswer(questionId, key) {
    setAnswers((prev) => ({ ...prev, [questionId]: key }));
  }

  function clearAnswer(questionId) {
    setAnswers((prev) => {
      const next = { ...prev };
      delete next[questionId];
      return next;
    });
  }

  // Use case 18: SUBMIT TEST (Student) - confirm blanks, POST, then show the result
  async function handleSubmit() {
    if (submittingRef.current || !test) return;
    const questions = test.questions || [];
    const blank = questions.filter((q) => !answers[q.id]).length;
    if (blank > 0) {
      const message =
        blank === 1
          ? "1 question unanswered. Submit anyway?"
          : `${blank} questions unanswered. Submit anyway?`;
      if (!window.confirm(message)) return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    setSubmitError("");
    // Send every question; null = left blank.
    const payload = {};
    questions.forEach((q) => {
      payload[q.id] = answers[q.id] || null;
    });

    try {
      const res = await api.post(`/test/submit/${assignmentId}`, { answers: payload });
      navigate(resultPath, { replace: true, state: { result: res.data } });
    } catch (err) {
      if (err.response?.status === 409) {
        // Already submitted (e.g. in another tab): show the stored result.
        navigate(resultPath, { replace: true });
        return;
      }
      setSubmitError(getErrorMessage(err, "Couldn't submit your answers. Please try again."));
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  if (loading) return <div className="center-loading">Loading test...</div>;

  if (notFound) {
    return (
      <div className="page">
        <div className="empty-state card">
          <p>Test not found. It may not be assigned to you.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to dashboard
          </Link>
        </div>
      </div>
    );
  }

  if (!test) {
    return (
      <div className="page">
        <div className="alert alert-error" role="alert">
          {loadError || "Couldn't load this test."}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
        <Link to="/dashboard" className="btn btn-ghost">
          Back to dashboard
        </Link>
      </div>
    );
  }

  const questions = [...(test.questions || [])].sort((a, b) => a.position - b.position);
  const answeredCount = questions.filter((q) => answers[q.id]).length;
  const count = test.question_count ?? questions.length;
  const chapters = (test.chapters || []).join(", ");

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">
            <Link to="/dashboard">← Back to dashboard</Link>
          </p>
          <h1 className="page-title">{test.title}</h1>
          <p className="page-desc">
            {test.subject_name}
            {chapters ? ` · ${chapters}` : ""} · {count} question{count === 1 ? "" : "s"}
          </p>
          <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.9rem" }}>
            Pick one option per question. You can leave a question blank. Your answers stay on this page
            only until you submit, so refreshing or leaving the page loses them.
          </p>
        </div>
      </div>

      {questions.length === 0 ? (
        <div className="empty-state card">
          <p>This test has no questions yet. Please tell your teacher.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to dashboard
          </Link>
        </div>
      ) : (
        <>
          <div className="card">
            {questions.map((q) => {
              const chosen = answers[q.id] || null;
              const name = `q-${q.id}`;
              return (
                <div className="question-block" key={q.id}>
                  <fieldset className="question-fieldset">
                    <legend>
                      Q{q.position}. {q.text}
                    </legend>
                    {(q.options || []).map((opt) => {
                      const inputId = `${name}-${opt.key}`;
                      const selected = chosen === opt.key;
                      return (
                        <label
                          key={opt.key}
                          htmlFor={inputId}
                          className={`option-row ${selected ? "option-selected" : ""}`}
                        >
                          <input
                            id={inputId}
                            type="radio"
                            name={name}
                            value={opt.key}
                            checked={selected}
                            onChange={() => chooseAnswer(q.id, opt.key)}
                            disabled={submitting}
                          />
                          <strong>{opt.key}.</strong>
                          <span style={{ whiteSpace: "pre-wrap" }}>{opt.text}</span>
                        </label>
                      );
                    })}
                    <div className="flex-between" style={{ marginTop: 8 }}>
                      <span className="text-muted" style={{ fontSize: "0.85rem" }}>
                        {chosen ? `Answered: ${chosen}` : "Not answered"}
                      </span>
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={() => clearAnswer(q.id)}
                        disabled={!chosen || submitting}
                        aria-label={`Clear answer for question ${q.position}`}
                      >
                        Clear
                      </button>
                    </div>
                  </fieldset>
                </div>
              );
            })}
          </div>

          <div className="card mt-24 submit-bar">
            {submitError && (
              <div className="alert alert-error" role="alert">
                {submitError}
              </div>
            )}
            <div className="flex-between" style={{ flexWrap: "wrap" }}>
              <p style={{ margin: 0, fontWeight: 600 }} aria-live="polite">
                {answeredCount} of {questions.length} answered
              </p>
              <button
                type="button"
                className="btn btn-primary submit-btn"
                onClick={handleSubmit}
                disabled={submitting}
              >
                {submitting ? "Submitting..." : "Submit test"}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
