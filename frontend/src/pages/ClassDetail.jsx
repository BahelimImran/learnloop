// Use case 13: CREATE CLASS - class page header shows the class name and grade
// Use case 15: CREATE TEST - Tests tab lists TestSummaryOut cards (open, delete when unlocked)
// Use case 16: ASSIGN TEST - assign modal shows created / already assigned
import { useEffect, useId, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import api, { getErrorMessage } from "../api";
import { formatDate } from "../utils/format";

const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;

export default function ClassDetail() {
  const { classId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const assignTitleId = useId();

  // CreateTest / TestDetail send {tab, flash} in router state after a create or delete.
  const [tab, setTab] = useState(location.state?.tab || "tests");
  const [flash, setFlash] = useState(location.state?.flash || "");

  const [classInfo, setClassInfo] = useState(null);
  const [students, setStudents] = useState([]);
  const [tests, setTests] = useState([]);
  const [results, setResults] = useState([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState("");

  const [testsError, setTestsError] = useState("");
  const [deletingId, setDeletingId] = useState(null);

  const [assignTest, setAssignTest] = useState(null); // the TestSummaryOut being assigned
  const [selectedStudents, setSelectedStudents] = useState([]);
  const [assignMsg, setAssignMsg] = useState("");
  const [assignNote, setAssignNote] = useState("");
  const [assignError, setAssignError] = useState("");
  const [assigning, setAssigning] = useState(false);

  // Read the router state once, then drop it so a reload doesn't show the alert again.
  useEffect(() => {
    if (location.state) navigate(location.pathname, { replace: true, state: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Use case 13: CREATE CLASS - load the class (404 when it isn't this teacher's)
  async function loadAll() {
    setLoading(true);
    setLoadError("");
    setNotFound(false);
    try {
      const classRes = await api.get(`/teacher/class/${classId}`);
      setClassInfo(classRes.data);
    } catch (err) {
      setClassInfo(null);
      const status = err.response?.status;
      // 404 = not this teacher's class; 422 = malformed ID in the URL. Both mean "not found" here.
      if (status === 404 || status === 422) setNotFound(true);
      else setLoadError(getErrorMessage(err, "Couldn't load this class."));
      setLoading(false);
      return;
    }
    try {
      const [studentsRes, testsRes, resultsRes] = await Promise.all([
        api.get(`/teacher/class/${classId}/students`),
        api.get(`/test/class/${classId}`),
        api.get(`/test/results`, { params: { class_id: classId } }),
      ]);
      setStudents(studentsRes.data);
      setTests(testsRes.data);
      setResults(resultsRes.data);
    } catch (err) {
      setLoadError(getErrorMessage(err, "Couldn't load the students and tests for this class."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classId]);

  // Use case 15/16: reload the tests (and the progress list) quietly, without the page spinner (#25).
  async function refreshTests() {
    try {
      const testsRes = await api.get(`/test/class/${classId}`);
      setTests(testsRes.data);
      setTestsError("");
    } catch (err) {
      setTestsError(getErrorMessage(err, "Couldn't refresh the tests. Reload the page to see the latest counts."));
    }
    try {
      const resultsRes = await api.get(`/test/results`, { params: { class_id: classId } });
      setResults(resultsRes.data);
    } catch {
      // The Progress tab keeps its last list; the tests list above is what matters here.
    }
  }

  // Use case 15: CREATE TEST - delete an unassigned test (409 once it's locked)
  async function handleDelete(test) {
    if (deletingId) return;
    if (!window.confirm("Delete this test? This can't be undone.")) return;
    setFlash("");
    setTestsError("");
    setDeletingId(test.id);
    try {
      await api.delete(`/test/${test.id}`);
      setTests((prev) => prev.filter((t) => t.id !== test.id));
      setFlash(`Test "${test.title}" deleted.`);
    } catch (err) {
      setTestsError(getErrorMessage(err, "Couldn't delete the test."));
      // It may have been assigned in the meantime: pick up the new locked state.
      if (err.response?.status === 409) refreshTests();
    } finally {
      setDeletingId(null);
    }
  }

  function openAssign(test) {
    setAssignTest(test);
    setAssignMsg("");
    setAssignNote("");
    setAssignError("");
    setSelectedStudents([]);
  }

  function closeAssign() {
    if (assigning) return;
    setAssignTest(null);
  }

  // Escape closes the assign modal (not while a request is in flight).
  useEffect(() => {
    if (!assignTest) return undefined;
    function onKey(e) {
      if (e.key === "Escape") closeAssign();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assignTest, assigning]);

  function toggleStudent(id) {
    setSelectedStudents((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]));
  }

  // Student ids in messages are shown as emails where we know them.
  function emailFor(id) {
    return students.find((s) => String(s.id).toLowerCase() === String(id).toLowerCase())?.email || id;
  }

  // Use case 16: ASSIGN TEST (core use case) - targeted, not whole class. All or nothing.
  async function handleAssign() {
    if (assigning) return;
    setAssignMsg("");
    setAssignNote("");
    setAssignError("");
    if (selectedStudents.length === 0) {
      setAssignError("Pick at least one student.");
      return;
    }
    setAssigning(true);
    try {
      const res = await api.post("/test/assign", { test_id: assignTest.id, student_ids: selectedStudents });
      const created = res.data?.created || [];
      const already = res.data?.already_assigned || [];
      const n = created.length;
      if (n > 0) setAssignMsg(`Assigned to ${n} student${n === 1 ? "" : "s"}.`);
      if (already.length > 0) {
        const m = already.length;
        setAssignNote(
          `${m} ${m === 1 ? "was" : "were"} already assigned: ${already.map(emailFor).join(", ")}.` +
            (n === 0 ? " No new assignments were made." : "")
        );
      }
      setSelectedStudents([]);
      refreshTests();
    } catch (err) {
      const message = getErrorMessage(err, "Couldn't assign the test.");
      setAssignError(message.replace(UUID_RE, (id) => emailFor(id)));
    } finally {
      setAssigning(false);
    }
  }

  if (loading) return <div className="center-loading">Loading class...</div>;

  if (notFound) {
    return (
      <div className="page">
        <div className="empty-state card">
          <h1 className="page-title" style={{ fontSize: "1.4rem" }}>Class not found</h1>
          <p>This class doesn't exist or isn't one of yours.</p>
          <Link to="/dashboard" className="btn btn-ghost">
            Back to your classes
          </Link>
        </div>
      </div>
    );
  }

  if (!classInfo) {
    return (
      <div className="page">
        <div className="alert alert-error">
          {loadError || "Couldn't load this class."}{" "}
          <button className="btn btn-ghost" onClick={loadAll}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Class {classInfo.grade}</p>
          <h1 className="page-title">{classInfo.name}</h1>
          <p className="page-desc">
            Class {classInfo.grade} · Join code <strong>{classInfo.join_code}</strong> · {students.length} student(s)
            joined · {tests.length} test(s) created
          </p>
        </div>
      </div>

      {loadError && (
        <div className="alert alert-error">
          {loadError}{" "}
          <button className="btn btn-ghost" onClick={loadAll}>
            Try again
          </button>
        </div>
      )}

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
            {/* Use case 23: Generate questions - "Create test" opens the generate step */}
            <Link to={`/teacher/class/${classId}/new-test`} className="btn btn-marigold">
              + New test
            </Link>
          </div>

          {flash && (
            <div className="alert alert-success" role="status">
              {flash}
            </div>
          )}
          {testsError && (
            <div className="alert alert-error" role="alert">
              {testsError}
            </div>
          )}

          {tests.length === 0 && (
            <div className="empty-state card">
              <p>No tests yet for this class.</p>
              <Link to={`/teacher/class/${classId}/new-test`} className="btn btn-marigold">
                + New test
              </Link>
            </div>
          )}

          <div className="grid grid-2">
            {tests.map((t) => (
              <TestCard
                key={t.id}
                test={t}
                deleting={deletingId === t.id}
                deleteDisabled={deletingId != null}
                onAssign={() => openAssign(t)}
                onDelete={() => handleDelete(t)}
              />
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

      {assignTest && (
        <div className="modal-backdrop" onClick={closeAssign}>
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby={assignTitleId}
            onClick={(e) => e.stopPropagation()}
          >
            <h2 id={assignTitleId} className="page-title" style={{ fontSize: "1.4rem", marginBottom: 6 }}>
              Assign test
            </h2>
            <p className="text-muted" style={{ marginTop: 0, marginBottom: 16 }}>
              <strong>{assignTest.title}</strong>. Choose exactly which students should get this test. Each student
              gets one attempt. Once it's assigned, the test is locked and can't be deleted.
            </p>
            {assignError && (
              <div className="alert alert-error" role="alert">
                {assignError}
              </div>
            )}
            {assignMsg && (
              <div className="alert alert-success" role="status">
                {assignMsg}
              </div>
            )}
            {assignNote && (
              <div className="alert alert-info" role="status">
                {assignNote}
              </div>
            )}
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
                    disabled={assigning}
                  />
                  {s.email}
                </label>
              ))}
            </div>
            <div style={{ display: "flex", gap: 10, marginTop: 20 }}>
              <button className="btn btn-ghost" onClick={closeAssign} disabled={assigning}>
                Close
              </button>
              <button
                className="btn btn-primary"
                onClick={handleAssign}
                disabled={students.length === 0 || assigning}
              >
                {assigning ? "Assigning..." : `Assign to ${selectedStudents.length} student(s)`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// Use case 15: CREATE TEST - one TestSummaryOut on the Tests tab
function TestCard({ test, deleting, deleteDisabled, onAssign, onDelete }) {
  const t = test;
  const chapters = (t.chapters || []).join(", ");
  const avg = t.average_score == null ? "—" : `${t.average_score}/${t.total ?? t.question_count}`;
  return (
    <article className="card">
      <div className="flex-between" style={{ alignItems: "flex-start" }}>
        <h3 style={{ fontFamily: "var(--font-display)", margin: 0 }}>{t.title}</h3>
        {t.locked && (
          <span className="status-badge status-locked" title="Assigned tests can't be deleted">
            Locked
          </span>
        )}
      </div>
      <p className="text-muted" style={{ margin: "8px 0 4px", fontSize: "0.9rem" }}>
        {t.subject_name}
        {chapters ? ` · ${chapters}` : ""}
      </p>
      <p className="text-muted" style={{ margin: "0 0 10px", fontSize: "0.9rem" }}>
        Created {formatDate(t.created_at) || "—"} · {t.question_count} question{t.question_count === 1 ? "" : "s"}
      </p>
      <p style={{ margin: 0, fontSize: "0.9rem" }}>
        Assigned {t.assigned_count ?? 0} · Attempted {t.attempted_count ?? 0} · Avg {avg}
      </p>
      <div className="card-actions">
        <Link to={`/teacher/test/${t.id}`} className="btn btn-ghost">
          Open
        </Link>
        <button type="button" className="btn btn-ghost" onClick={onAssign}>
          Assign
        </button>
        {!t.locked && (
          <button type="button" className="btn btn-danger" onClick={onDelete} disabled={deleting || deleteDisabled}>
            {deleting ? "Deleting..." : "Delete"}
          </button>
        )}
      </div>
    </article>
  );
}
