import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../api";

export default function TeacherDashboard() {
  const navigate = useNavigate();
  const [classes, setClasses] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function loadClasses() {
    setLoading(true);
    try {
      const res = await api.get("/teacher/classes");
      setClasses(res.data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadClasses();
  }, []);

  // Use case 13: CREATE CLASS (Teacher)
  async function handleCreate(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.post("/teacher/class", { name });
      setName("");
      setShowForm(false);
      loadClasses();
    } catch (err) {
      setError(err.response?.data?.detail || "Couldn't create the class.");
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
        <button className="btn btn-marigold" onClick={() => setShowForm(true)}>
          + New class
        </button>
      </div>

      {loading && <div className="center-loading">Loading classes...</div>}

      {!loading && classes.length === 0 && (
        <div className="empty-state card">
          <p>No classes yet. Create your first class to get a join code for students.</p>
        </div>
      )}

      {!loading && classes.length > 0 && (
        <div className="grid grid-2">
          {classes.map((c) => (
            <div key={c.id} className="card class-card" onClick={() => navigate(`/teacher/class/${c.id}`)}>
              <h3>{c.name}</h3>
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
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Algebra II - Period 3"
                />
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
