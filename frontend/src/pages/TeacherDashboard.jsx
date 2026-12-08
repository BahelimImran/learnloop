// Use case 13: CREATE CLASS (Teacher), with a required grade (Class 1-12)
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { getErrorMessage } from "../api";

const GRADES = Array.from({ length: 12 }, (_, i) => i + 1);

export default function TeacherDashboard() {
  const navigate = useNavigate();
  const [classes, setClasses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [grade, setGrade] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function loadClasses() {
    setLoading(true);
    setLoadError("");
    try {
      const res = await api.get("/teacher/classes");
      setClasses(res.data);
    } catch (err) {
      setLoadError(getErrorMessage(err, "Couldn't load your classes."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadClasses();
  }, []);

  function openForm() {
    setName("");
    setGrade("");
    setError("");
    setShowForm(true);
  }

  // Use case 13: CREATE CLASS (Teacher)
  async function handleCreate(e) {
    e.preventDefault();
    setError("");
    if (!grade) {
      setError("Pick a grade for this class.");
      return;
    }
    setSubmitting(true);
    try {
      await api.post("/teacher/class", { name: name.trim(), grade: Number(grade) });
      setName("");
      setGrade("");
      setShowForm(false);
      loadClasses();
    } catch (err) {
      setError(getErrorMessage(err, "Couldn't create the class."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Your classroom</p>
          <h1 className="page-title">Classes</h1>
          <p className="page-desc">Create a class, share the join code with students, then assign tests.</p>
        </div>
        <button className="btn btn-marigold" onClick={openForm}>
          + New class
        </button>
      </div>

      {loading && <div className="center-loading">Loading classes...</div>}

      {!loading && loadError && (
        <div className="alert alert-error">
          {loadError}{" "}
          <button className="btn btn-ghost" onClick={loadClasses}>
            Try again
          </button>
        </div>
      )}

      {!loading && !loadError && classes.length === 0 && (
        <div className="empty-state card">
          <p>No classes yet. Create your first class to get a join code for students.</p>
        </div>
      )}

      {!loading && !loadError && classes.length > 0 && (
        <div className="grid grid-2">
          {classes.map((c) => (
            <div key={c.id} className="card class-card" onClick={() => navigate(`/teacher/class/${c.id}`)}>
              <h3>{c.name}</h3>
              {c.grade != null && <span className="tag">Class {c.grade}</span>}
              <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                Created {new Date(c.created_at).toLocaleDateString()}
              </p>
              <span className="join-code-tag">{c.join_code}</span>
            </div>
          ))}
        </div>
      )}

      {showForm && (
        <div className="modal-backdrop" onClick={() => setShowForm(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 className="page-title" style={{ fontSize: "1.4rem", marginBottom: 18 }}>
              Create a class
            </h2>
            {error && <div className="alert alert-error">{error}</div>}
            <form onSubmit={handleCreate}>
              <div className="field">
                <label htmlFor="className">Class name</label>
                <input
                  id="className"
                  required
                  maxLength={100}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. 8-A Science"
                />
              </div>
              <div className="field">
                <label htmlFor="classGrade">Grade</label>
                <select id="classGrade" required value={grade} onChange={(e) => setGrade(e.target.value)}>
                  <option value="" disabled>
                    Choose a grade
                  </option>
                  {GRADES.map((g) => (
                    <option key={g} value={g}>
                      Class {g}
                    </option>
                  ))}
                </select>
                <p className="text-muted" style={{ fontSize: "0.8rem", margin: "6px 0 0" }}>
                  The grade can't be changed later. Tests use it to pick questions.
                </p>
              </div>
              <div style={{ display: "flex", gap: 10 }}>
                <button type="button" className="btn btn-ghost" onClick={() => setShowForm(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Creating..." : "Create class"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
