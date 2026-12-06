import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import api from "../api";

export default function AttemptTest() {
  const { assignmentId } = useParams(); // ??-3 useParams /teacher/class/301 <- assignmentId
  const navigate = useNavigate();
  const [test, setTest] = useState(null);
  const [answers, setAnswers] = useState({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  // Use case 17: ATTEMPT TEST (Student)
  useEffect(() => {
    api
      .get(`/test/student/tests/${assignmentId}`)
      .then((res) => setTest(res.data))
      .catch(() => setError("Couldn't load this test."))
      .finally(() => setLoading(false));
  }, [assignmentId]);

  function updateAnswer(qId, value) {
    setAnswers((prev) => ({ ...prev, [qId]: value }));
  }

  // Use case 18: SUBMIT TEST (Student)
  async function handleSubmit() {
    setSubmitting(true);
    setError("");
    try {
      await api.post(`/test/submit/${assignmentId}`, { answers });
      setDone(true);
      setTimeout(() => navigate("/dashboard"), 1500);
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't submit your answers.");
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) return <div className="center-loading">Loading test...</div>;
  if (error && !test) return <div className="page"><div className="alert alert-error">{error}</div></div>;

  const questions = test?.questions || [];

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Test</p>
          <h1 className="page-title">{test.title}</h1>
          <p className="page-desc">Answer each question below, then submit when you're ready.</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {done && <div className="alert alert-success">Submitted! Redirecting to your dashboard...</div>}

      <div className="card">
        {questions.length === 0 && (
          <p className="text-muted">
            Your teacher hasn't added structured questions yet. Write your overall response below.
          </p>
        )}

        {questions.length === 0 && (
          <div className="question-block">
            <strong>Your response</strong>
            <textarea
              value={answers["general"] || ""}
              onChange={(e) => updateAnswer("general", e.target.value)}
              placeholder="Type your answer here..."
            />
          </div>
        )}

        {questions.map((q, idx) => (
          <div className="question-block" key={idx}>
            <strong>
              {idx + 1}. {q.question || q.text || JSON.stringify(q)}
            </strong>
            <textarea
              value={answers[idx] || ""}
              onChange={(e) => updateAnswer(idx, e.target.value)}
              placeholder="Type your answer here..."
            />
          </div>
        ))}

        <div className="mt-24">
          <button className="btn btn-primary" onClick={handleSubmit} disabled={submitting || done}>
            {submitting ? "Submitting..." : "Submit test"}
          </button>
        </div>
      </div>
    </div>
  );
}
