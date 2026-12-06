import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import LoopMark from "../components/LoopMark";

export default function Signup() {
  const { signup } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("student");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [devToken, setDevToken] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setDevToken(null);
    setSubmitting(true);
    try {
      const res = await signup(email, password, role);
      setSuccess("Account created. Check your email to verify your account, then log in.");
      // The API returns a verification_token only in this demo build (no email server wired up).
      if (res.data.verification_token) {
        setDevToken(res.data.verification_token);
      } else {
        setTimeout(() => navigate("/login"), 1800);
      }
    } catch (err) {
      const detail = err.response?.data?.detail;
      // FastAPI validation errors (422) return a list of {msg, ...} objects.
      const message = Array.isArray(detail) ? detail.map((d) => d.msg).join(", ") : detail;
      setError(message || "Couldn't create that account. Try a different email.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-brand">
          <LoopMark size={30} />
        </div>
        <h1 className="auth-title">Create your account</h1>
        <p className="auth-subtitle">Set up a LearnLoop account for your classroom.</p>

        {error && <div className="alert alert-error">{error}</div>}
        {success && (
          <div className="alert alert-success">
            {success}
            {devToken && (
              <>
                {" "}
                <Link to={`/verify-email?token=${devToken}`}>Verify now (demo link)</Link>
              </>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label>I am a</label>
            <div className="role-toggle">
              <button
                type="button"
                className={role === "student" ? "active" : ""}
                onClick={() => setRole("student")}
              >
                Student
              </button>
              <button
                type="button"
                className={role === "teacher" ? "active" : ""}
                onClick={() => setRole("teacher")}
              >
                Teacher
              </button>
            </div>
          </div>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@school.edu"
            />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 8 characters"
            />
          </div>
          <button className="btn btn-primary" type="submit" disabled={submitting}>
            {submitting ? "Creating account..." : "Create account"}
          </button>
        </form>

        <div className="form-footer">
          Already have an account? <Link to="/login">Log in</Link>
        </div>
      </div>
    </div>
  );
}
