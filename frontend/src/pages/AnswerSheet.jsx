// Use case 19: TRACK PROGRESS - teacher view of one student's submitted answer sheet
// (same layout as the student's result, UC 24)
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import ResultSheet from "../components/ResultSheet";
import { formatDate } from "../utils/format";

export default function AnswerSheet() {
  const { assignmentId } = useParams();

  const [sheet, setSheet] = useState(null); // TeacherSheetOut
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState(""); // "", "not-submitted", "not-found"
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // Use case 19: TRACK PROGRESS - GET /test/assignments/{id}/sheet
  // (404 when it isn't in one of this teacher's classes, 409 before the student submits)
  useEffect(() => {
    let ignore = false;
    setLoading(true);
    setProblem("");
    setLoadError("");
    api
      .get(`/test/assignments/${assignmentId}/sheet`)
      .then((res) => {
        if (!ignore) setSheet(res.data);
      })
      .catch((err) => {
        if (ignore) return;
        setSheet(null);
        const status = err.response?.status;
        if (status === 409) setProblem("not-submitted");
        // 422 = malformed ID in the URL: same as "not found" for the teacher.
        else if (status === 404 || status === 422) setProblem("not-found");
        else setLoadError(getErrorMessage(err, "Couldn't load this answer sheet."));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [assignmentId, reloadKey]);

  if (loading) return <div className="center-loading">Loading answer sheet...</div>;

  if (problem === "not-found") {
    return (
      <div className="page">
        <div className="empty-state card">
          <h1 className="page-title" style={{ fontSize: "1.4rem" }}>Answer sheet not found</h1>
          <p>This answer sheet doesn't exist or isn't in one of your classes.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to your classes
          </Link>
        </div>
      </div>
    );
  }

  if (problem === "not-submitted") {
    return (
      <div className="page">
        <div className="empty-state card" role="status">
          <p>This student hasn't submitted yet. Their answers will show here once they submit.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to your classes
          </Link>
        </div>
      </div>
    );
  }

  if (!sheet) {
    return (
      <div className="page">
        <div className="alert alert-error" role="alert">
          {loadError || "Couldn't load this answer sheet."}{" "}
          <button type="button" className="btn btn-ghost" onClick={() => setReloadKey((k) => k + 1)}>
            Try again
          </button>
        </div>
        <Link to="/dashboard" className="btn btn-ghost">
          Back to your classes
        </Link>
      </div>
    );
  }

  const submitted = formatDate(sheet.submitted_at);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">
            <Link to={`/teacher/test/${sheet.test_id}`}>← Back to test</Link>
          </p>
          <h1 className="page-title">{sheet.title}</h1>
          <p className="page-desc">
            {sheet.student_email}
            {sheet.subject_name ? ` · ${sheet.subject_name}` : ""}
            {submitted ? ` · Submitted ${submitted}` : ""}
          </p>
        </div>
      </div>

      <ResultSheet result={sheet} chosenLabel="Student's answer" />
    </div>
  );
}
