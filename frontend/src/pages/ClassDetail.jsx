import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import api from "../api";

export default function ClassDetail() {
  const { classId } = useParams();
  const [tab, setTab] = useState("tests");
  const [students, setStudents] = useState([]);
  const [tests, setTests] = useState([]);
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(true);

  const [showTestForm, setShowTestForm] = useState(false);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [assignTestId, setAssignTestId] = useState(null);
  const [selectedStudents, setSelectedStudents] = useState([]);
  const [assignMsg, setAssignMsg] = useState("");

  async function loadAll() {
    setLoading(true);
    try {
      const [studentsRes, testsRes, resultsRes] = await Promise.all([
        api.get(`/teacher/class/${classId}/students`),
        api.get(`/test/class/${classId}`),
        api.get(`/test/results`, { params: { class_id: classId } }),
      ]);
      setStudents(studentsRes.data);
      setTests(testsRes.data);
      setResults(resultsRes.data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classId]);

  // Use case 15: CREATE TEST (Teacher)
  async function handleCreateTest(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.post("/test/create", { title, class_id: classId, questions: [] });
      setTitle("");
      setShowTestForm(false);
      loadAll();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't create the test.");
    } finally {
      setSubmitting(false);
    }
  }

  function toggleStudent(id) {
    setSelectedStudents((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]));
  }

  // Use case 16: ASSIGN TEST (core use case) - targeted, not whole class
  async function handleAssign() {
    setAssignMsg("");
    if (selectedStudents.length === 0) {
      setAssignMsg("Pick at least one student.");
      return;
    }
    try {
      await api.post("/test/assign", { test_id: assignTestId, student_ids: selectedStudents });
      setAssignMsg("Assigned successfully.");
      setSelectedStudents([]);
      loadAll();
    } catch (err) {
      setAssignMsg(err.response?.data?.detail || "Couldn't assign the test.");
    }
  }

  if (loading) return <div className="center-loading">Loading class...</div>;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Class</p>
          <h1 className="page-title">Class overview</h1>
          <p className="page-desc">{students.length} student(s) joined · {tests.length} test(s) created</p>
        </div>
      </div>

      <div className="nav-links mt-24" style={{ marginBottom: 20, gap: 18 }}>
        <button className={`linklike ${tab === "tests" ? "active" : ""}`} onClick={() => setTab("tests")} style={{ fontWeight: tab === "tests" ? 700 : 500 }}>
          Tests
        </button>
        <button className="linklike" onClick={() => setTab("students")} style={{ fontWeight: tab === "students" ? 700 : 500 }}>
          Students
        </button>
        <button className="linklike" onClick={() => setTab("results")} style={{ fontWeight: tab === "results" ? 700 : 500 }}>
          Progress
        </button>
      </div>

      {tab === "tests" && (
        <div>
          <div className="flex-between" style={{ marginBottom: 16 }}>
            <span className="text-muted">Create a test, then assign it to specific students.</span>
            <button className="btn btn-marigold" onClick={() => setShowTestForm(true)}>
              + New test
            </button>
          </div>

          {tests.length === 0 && <div className="empty-state card">No tests yet for this class.</div>}

          <div className="grid grid-2">
            {tests.map((t) => (
              <div key={t.id} className="card">
                <h3 style={{ fontFamily: "var(--font-display)", marginTop: 0 }}>{t.title}</h3>
                <button
                  className="btn btn-ghost"
                  onClick={() => {
                    setAssignTestId(t.id);
                    setAssignMsg("");
                    setSelectedStudents([]);
                  }}
                >
                  Assign to students
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "students" && (
        <div className="card">
          {students.length === 0 && <p className="text-muted">No students have joined with the class code yet.</p>}
          {students.length > 0 && (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Email</th>
                </tr>
              </thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.id}>
                    <td>{s.email}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "results" && (
        <div className="card">
          {results.length === 0 && <p className="text-muted">No assignments yet for this class.</p>}
          {results.length > 0 && (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Test</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r, i) => (
                  <tr key={i}>
                    <td>{r.student_email}</td>
                    <td>{r.test_title}</td>
                    <td>
                      <span className={`status-badge status-${r.status}`}>{r.status.replace("_", " ")}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {showTestForm && (
        <div className="modal-backdrop" onClick={() => setShowTestForm(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="page-title" style={{ fontSize: "1.4rem", marginBottom: 18 }}>
              Create a test
            </h2>
            {error && <div className="alert alert-error">{error}</div>}
            <form onSubmit={handleCreateTest}>
              <div className="field">
                <label htmlFor="testTitle">Test title</label>
                <input
                  id="testTitle"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Algebra Test - Chapter 4"
                />
              </div>
              <div style={{ display: "flex", gap: 10 }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowTestForm(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Creating..." : "Create test"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {assignTestId && (
        <div className="modal-backdrop" onClick={() => setAssignTestId(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="page-title" style={{ fontSize: "1.4rem", marginBottom: 6 }}>
              Assign test
            </h2>
            <p className="text-muted" style={{ marginTop: 0, marginBottom: 16 }}>
              Choose exactly which students should get this test.
            </p>
            {assignMsg && <div className="alert alert-success">{assignMsg}</div>}
            {students.length === 0 && <p className="text-muted">No students in this class yet.</p>}
            <div className="checklist">
              {students.map((s) => (
                <label
                  key={s.id}
                  className={`check-row ${selectedStudents.includes(s.id) ? "checked" : ""}`}
                >
                  <input
                    type="checkbox"
                    checked={selectedStudents.includes(s.id)}
                    onChange={() => toggleStudent(s.id)}
                  />
                  {s.email}
                </label>
              ))}
            </div>
            <div style={{ display: "flex", gap: 10, marginTop: 20 }}>
              <button className="btn btn-ghost" onClick={() => setAssignTestId(null)}>
                Close
              </button>
              <button className="btn btn-primary" onClick={handleAssign} disabled={students.length === 0}>
                Assign to {selectedStudents.length} student(s)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
