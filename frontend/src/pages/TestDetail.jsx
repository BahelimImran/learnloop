// Use case 15: CREATE TEST - read-only view of one saved test (its own copy of the questions)
// Use case 19: TRACK PROGRESS - each assigned student's status, score and submitted date
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import QuestionCard from "../components/QuestionCard";
import { formatDate } from "../utils/format";

// Use case 19: TRACK PROGRESS - readable status labels (text, not colour alone)
const STATUS_LABELS = {
  assigned: "Assigned",
  in_progress: "In progress",
  completed: "Submitted",
};

export default function TestDetail() {
  const { testId } = useParams();
  const navigate = useNavigate();

  const [test, setTest] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // Use case 19: TRACK PROGRESS - the students part loads on its own so a failure there
  // still leaves the questions visible.
  const [results, setResults] = useState(null); // TestResultsOut
  const [resultsLoading, setResultsLoading] = useState(true);
  const [resultsError, setResultsError] = useState("");
  const [resultsKey, setResultsKey] = useState(0);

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

  // Use case 19: TRACK PROGRESS - GET /test/{id}/results, next to GET /test/{id}.
  // Runs again on the page reload and on the section's own "Try again".
  useEffect(() => {
    let ignore = false;
    setResultsLoading(true);
    setResultsError("");
    api
      .get(`/test/${testId}/results`)
      .then((res) => {
        if (!ignore) setResults(res.data);
      })
      .catch((err) => {
        if (ignore) return;
        setResults(null);
        // A 404/422 here also makes GET /test/{id} fail, and the "Test not found" page wins.
        setResultsError(getErrorMessage(err, "Couldn't load the students for this test."));
      })
      .finally(() => {
        if (!ignore) setResultsLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [testId, reloadKey, resultsKey]);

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

      {/* Use case 19: TRACK PROGRESS - students first: teachers mostly come here for results */}
      <StudentsSection
        summary={results?.test || test}
        students={results?.students}
        loading={resultsLoading}
        error={resultsError}
        classId={test.class_id}
        onRetry={() => setResultsKey((k) => k + 1)}
      />

      <section className="mt-24" aria-labelledby="test-questions-heading">
        <h2 id="test-questions-heading" className="section-title">
          Questions and answers
        </h2>
        <p className="text-muted" style={{ marginTop: 0 }}>
          These are the questions as they were when the test was created; later edits in the question bank don't
          change them.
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
      </section>
    </div>
  );
}

// Use case 19: TRACK PROGRESS - summary line plus one row per assigned student
function StudentsSection({ summary, students, loading, error, classId, onRetry }) {
  const total = summary.total ?? summary.question_count;
  // Rule 3: the average counts submitted attempts only, "—" when nobody has submitted.
  const average = summary.average_score == null ? "—" : `${summary.average_score}/${total}`;
  const rows = students || [];

  let body;
  if (loading) {
    body = <div className="center-loading">Loading students...</div>;
  } else if (error) {
    body = (
      <div className="alert alert-error" role="alert">
        {error}{" "}
        <button type="button" className="btn btn-ghost" onClick={onRetry}>
          Try again
        </button>
      </div>
    );
  } else if (rows.length === 0) {
    body = (
      <div className="empty-state card">
        <p>Not assigned to any students yet.</p>
        <Link to={`/teacher/class/${classId}`} state={{ tab: "tests" }} className="btn btn-ghost">
          Assign it from the class page
        </Link>
      </div>
    );
  } else {
    body = (
      <div className="card table-scroll">
        <table className="data-table">
          <caption className="visually-hidden">Assigned students and their results</caption>
          <thead>
            <tr>
              <th scope="col">Student</th>
              <th scope="col">Status</th>
              <th scope="col">Score</th>
              <th scope="col">Submitted</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const completed = r.status === "completed";
              const hasScore = completed && r.score != null && r.total != null;
              return (
                <tr key={r.assignment_id}>
                  <td>{r.student_email}</td>
                  <td>
                    <span className={`status-badge status-label status-${r.status}`}>
                      {STATUS_LABELS[r.status] || r.status}
                    </span>
                  </td>
                  <td>{hasScore ? `${r.score}/${r.total}` : "—"}</td>
                  <td>{(completed && formatDate(r.submitted_at)) || "—"}</td>
                  <td>
                    {completed && (
                      <div className="row-actions">
                        <Link
                          to={`/teacher/assignment/${r.assignment_id}`}
                          className="btn btn-ghost btn-small"
                          aria-label={`View answers for ${r.student_email}`}
                        >
                          View answers
                        </Link>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <section aria-labelledby="test-students-heading">
      <h2 id="test-students-heading" className="section-title">
        Students
      </h2>
      {/* The counts come from the summary, so they still show if only the list failed. */}
      {!loading && (error || rows.length > 0) && (
        <p className="text-muted" style={{ marginTop: 0 }}>
          Assigned {summary.assigned_count ?? 0} · In progress {summary.in_progress_count ?? 0} · Attempted{" "}
          {summary.attempted_count ?? 0} · Average {average}
        </p>
      )}
      {body}
    </section>
  );
}
