// Use case 24: View my result (Student) - score, choices, correct options and explanations
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import ResultSheet from "../components/ResultSheet";
import { formatDate } from "../utils/format";

export default function MyResult() {
  const { assignmentId } = useParams();
  const location = useLocation();
  // AttemptTest passes the ResultOut from the submit response, so we can skip a refetch.
  const passed = location.state?.result;
  const initial = passed && String(passed.assignment_id) === String(assignmentId) ? passed : null;

  const [result, setResult] = useState(initial);
  const [loading, setLoading] = useState(!initial);
  const [problem, setProblem] = useState(""); // "", "not-submitted", "not-found"
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // Use case 24: GET /test/student/results/{id} (409 before submit, 404 when not yours)
  useEffect(() => {
    if (initial && reloadKey === 0) return undefined;
    let ignore = false;
    setLoading(true);
    setProblem("");
    setLoadError("");
    api
      .get(`/test/student/results/${assignmentId}`)
      .then((res) => {
        if (!ignore) setResult(res.data);
      })
      .catch((err) => {
        if (ignore) return;
        setResult(null);
        const status = err.response?.status;
        if (status === 409) setProblem("not-submitted");
        // 422 = malformed ID in the URL: same as "not found" for the student.
        else if (status === 404 || status === 422) setProblem("not-found");
        else setLoadError(getErrorMessage(err, "Couldn't load your result."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
    // `initial` only matters on the first render, so it isn't a dependency.
  }, [assignmentId, reloadKey]);

  if (loading) return <div className="center-loading">Loading your result...</div>;

  if (problem === "not-submitted") {
    return (
      <div className="page">
        <div className="empty-state card">
          <p>You haven't submitted this test yet.</p>
          <div className="row-actions" style={{ justifyContent: "center" }}>
            <Link to={`/student/attempt/${assignmentId}`} className="btn btn-primary">
              Attempt the test
            </Link>
            <Link to="/dashboard" className="btn btn-ghost">
              Back to dashboard
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (problem === "not-found") {
    return (
      <div className="page">
        <div className="empty-state card">
          <p>Result not found.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to dashboard
          </Link>
        </div>
      </div>
    );
  }

  if (!result) {
    return (
      <div className="page">
        <div className="alert alert-error" role="alert">
          {loadError || "Couldn't load your result."}{" "}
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

  const submitted = formatDate(result.submitted_at);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">
            <Link to="/dashboard">← Back to dashboard</Link>
          </p>
          <h1 className="page-title">{result.title}</h1>
          <p className="page-desc">
            {result.subject_name}
            {submitted ? ` · Submitted ${submitted}` : ""}
          </p>
        </div>
      </div>

      <ResultSheet result={result} />
    </div>
  );
}
