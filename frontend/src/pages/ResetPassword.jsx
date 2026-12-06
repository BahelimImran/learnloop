import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import api from "../api";
import LoopMark from "../components/LoopMark";

export default function ResetPassword() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = searchParams.get("token") || "";
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.post("/auth/reset-password", { token, new_password: password });
      setDone(true);
      setTimeout(() => navigate("/login"), 1500);
    } catch (err) {
      setError(err.response?.data?.detail || "That reset link is invalid or expired.");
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
        <h1 className="auth-title">Set a new password</h1>
        <p className="auth-subtitle">Choose something you haven't used before.</p>

        {error && <div className="alert alert-error">{error}</div>}
        {done && <div className="alert alert-success">Password updated. Redirecting to log in...</div>}

        {!done && (
          <form onSubmit={handleSubmit}>
            <div className="field">
              <label htmlFor="password">New password</label>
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
            <button className="btn btn-primary" type="submit" disabled={submitting || !token}>
              {submitting ? "Updating..." : "Update password"}
            </button>
            {!token && <p className="text-muted mt-24">Missing reset token in the link.</p>}
          </form>
        )}

        <div className="form-footer">
          <Link to="/login">Back to log in</Link>
        </div>
      </div>
    </div>
  );
}
