// Use case 15: CREATE TEST - read-only view of one saved test (its own copy of the questions)
// S-006 adds the students and scores to this page.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import QuestionCard from "../components/QuestionCard";
import { formatDate } from "../utils/format";

export default function TestDetail() {
  const { testId } = useParams();
  const navigate = useNavigate();

  const [test, setTest] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  // Use case 15: GET /test/{id} (404 when it isn't in one of this teacher's classes)
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setLoadError("");
    setNotFound(false);
    api
      .get(`/test/${testId}`)
      .then((res) => {
        if (!ignore) setTest(res.data);
      })
      .catch((err) => {
        if (ignore) return;
        setTest(null);
        const status = err.response?.status;
        // 422 = malformed ID in the URL: same as "not found" for the teacher.
        if (status === 404 || status === 422) setNotFound(true);
        else setLoadError(getErrorMessage(err, "Couldn't load this test."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [testId, reloadKey]);

  // Use case 15: DELETE /test/{id}, only while unlocked (409 once assigned)
  async function handleDelete() {
    if (deleting || !test) return;
    if (!window.confirm("Delete this test? This can't be undone.")) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await api.delete(`/test/${test.id}`);
      navigate(`/teacher/class/${test.class_id}`, {
        state: { tab: "tests", flash: `Test "${test.title}" deleted.` },
      });
    } catch (err) {
      setDeleteError(getErrorMessage(err, "Couldn't delete the test."));
      setDeleting(false);
      // It was probably assigned in the meantime: reload to show the Locked state.
      if (err.response?.status === 409) setReloadKey((k) => k + 1);
    }
  }

  if (loading) return <div className="center-loading">Loading test...</div>;

  if (notFound) {
    return (
      <div className="page">
        <div className="empty-state card">
          <h1 className="page-title" style={{ fontSize: "1.4rem" }}>Test not found</h1>
          <p>This test doesn't exist or isn't in one of your classes.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to your classes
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
      </div>
    );
  }

  const questions = [...(test.questions || [])].sort((a, b) => a.position - b.position);
  const chapters = (test.chapters || []).join(", ");
  const topics = (test.topics || []).join(", ");

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">
            <Link to={`/teacher/class/${test.class_id}`}>← Back to class</Link>
          </p>
          <h1 className="page-title">
            {test.title}{" "}
            {test.locked && (
              <span className="status-badge status-locked" style={{ verticalAlign: "middle" }}>
                Locked
              </span>
            )}
          </h1>
          <p className="page-desc">
            {test.subject_name}
            {chapters ? ` · ${chapters}` : ""} · Created {formatDate(test.created_at) || "—"} ·{" "}
            {test.question_count} question{test.question_count === 1 ? "" : "s"}
          </p>
          {topics && (
            <p className="text-muted" style={{ margin: "4px 0 0", fontSize: "0.9rem" }}>
              Topics: {topics}
            </p>
          )}
        </div>
        {!test.locked && (
          <button type="button" className="btn btn-danger" onClick={handleDelete} disabled={deleting}>
            {deleting ? "Deleting..." : "Delete test"}
          </button>
        )}
      </div>

      {test.locked && (
        <div className="alert alert-info">
          This test has been assigned, so it's locked: its questions can't change and it can't be deleted.
        </div>
      )}

      {deleteError && (
        <div className="alert alert-error" role="alert">
          {deleteError}
        </div>
      )}

      <p className="text-muted" style={{ marginTop: 0 }}>
        Assigned {test.assigned_count ?? 0} · Attempted {test.attempted_count ?? 0}. These are the questions as they
        were when the test was created; later edits in the question bank don't change them.
      </p>

      {questions.length === 0 ? (
        <div className="empty-state card">
          <p>This test has no questions.</p>
        </div>
      ) : (
        <div className="grid">
          {questions.map((q, i) => (
            <QuestionCard key={q.id} question={q} showAnswer number={i + 1} />
          ))}
        </div>
      )}
    </div>
  );
}
