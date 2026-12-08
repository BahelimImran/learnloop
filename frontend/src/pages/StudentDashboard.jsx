// Use case 14: JOIN CLASS (Student) - class cards show the grade (Use case 13)
// Use case 17: ATTEMPT TEST / Use case 24: View my result - assigned tests table with score
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { getErrorMessage } from "../api";

export default function StudentDashboard() {
  const [classes, setClasses] = useState([]);
  const [tests, setTests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [showJoinForm, setShowJoinForm] = useState(false);
  const [joinCode, setJoinCode] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function loadAll() {
    setLoading(true);
    setLoadError("");
    try {
      const [classesRes, testsRes] = await Promise.all([
        api.get("/student/classes"),
        api.get("/test/student/tests"),
      ]);
      setClasses(classesRes.data);
      setTests(testsRes.data);
    } catch (err) {
      setLoadError(getErrorMessage(err, "Couldn't load your tests and classes."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  // Use case 14: JOIN CLASS (Student)
  async function handleJoin(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.post("/student/join-class", { join_code: joinCode.toUpperCase() });
      setJoinCode("");
      setShowJoinForm(false);
      loadAll();
    } catch (err) {
      setError(getErrorMessage(err, "That join code didn't work."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Your learning</p>
          <h1 className="page-title">Assigned tests</h1>
          <p className="page-desc">Tests your teachers have assigned to you personally.</p>
        </div>
        <button className="btn btn-marigold" onClick={() => setShowJoinForm(true)}>
          + Join a class
        </button>
      </div>

      {loading && <div className="center-loading">Loading...</div>}

      {!loading && loadError && (
        <div className="alert alert-error">
          {loadError}{" "}
          <button className="btn btn-ghost" onClick={loadAll}>
            Try again
          </button>
        </div>
      )}

      {!loading && !loadError && tests.length === 0 && (
        <div className="empty-state card">
          <p>No tests assigned yet. Once your teacher assigns one, it'll show up here.</p>
        </div>
      )}

      {/* Use case 17: ATTEMPT TEST / Use case 24: View my result - assigned tests with score */}
      {!loading && tests.length > 0 && (
        <div className="card table-scroll" style={{ marginBottom: 28 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Test</th>
                <th scope="col">Subject</th>
                <th scope="col">Questions</th>
                <th scope="col">Status</th>
                <th scope="col">Score</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {tests.map((t) => {
                const completed = t.status === "completed";
                const hasScore = completed && t.score != null && t.total != null;
                return (
                  <tr key={t.assignment_id}>
                    <td>{t.title}</td>
                    <td>{t.subject_name || "—"}</td>
                    <td>{t.question_count ?? "—"}</td>
                    <td>
                      <span className={`status-badge status-${t.status}`}>{t.status.replace("_", " ")}</span>
                    </td>
                    <td>{hasScore ? `${t.score}/${t.total}` : "—"}</td>
                    <td>
                      <div className="row-actions">
                        {completed ? (
                          <Link to={`/student/result/${t.assignment_id}`} className="btn btn-ghost">
                            View result
                          </Link>
                        ) : (
                          <Link to={`/student/attempt/${t.assignment_id}`} className="btn btn-primary">
                            {t.status === "in_progress" ? "Continue" : "Start"}
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <p className="page-eyebrow">My classes</p>
      {!loading && !loadError && classes.length === 0 && (
        <p className="text-muted">You haven't joined any classes yet.</p>
      )}
      <div className="grid grid-2">
        {classes.map((c) => (
          <div key={c.id} className="card">
            <h3>{c.name}</h3>
            {c.grade != null && <span className="tag">Class {c.grade}</span>}
          </div>
        ))}
      </div>

      {showJoinForm && (
        <div className="modal-backdrop" onClick={() => setShowJoinForm(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="page-title" style={{ fontSize: "1.4rem", marginBottom: 18 }}>
              Join a class
            </h2>
            {error && <div className="alert alert-error">{error}</div>}
            <form onSubmit={handleJoin}>
              <div className="field">
                <label htmlFor="joinCode">Class join code</label>
                <input
                  id="joinCode"
                  required
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value)}
                  placeholder="e.g. ABC123"
                  style={{ textTransform: "uppercase" }}
                />
              </div>
              <div style={{ display: "flex", gap: 10 }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowJoinForm(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Joining..." : "Join class"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
