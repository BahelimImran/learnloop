import { useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import LoopMark from "../components/LoopMark";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [devToken, setDevToken] = useState(null);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await api.post("/auth/forgot-password", { email });
      setSent(true);
      // The API returns a reset_token only in this demo build (no email server wired up).
      if (res.data.reset_token) setDevToken(res.data.reset_token);
    } catch {
      setError("Something went wrong. Please try again.");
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
        <h1 className="auth-title">Reset your password</h1>
        <p className="auth-subtitle">We'll send a reset link to your email.</p>

        {error && <div className="alert alert-error">{error}</div>}
        {sent && (
          <div className="alert alert-success">
            If that email exists, a reset link has been sent.
            {devToken && (
              <>
                {" "}
                <Link to={`/reset-password?token=${devToken}`}>Continue to reset (demo link)</Link>
              </>
            )}
          </div>
        )}

        {!sent && (
          <form onSubmit={handleSubmit}>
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
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "Sending..." : "Send reset link"}
            </button>
          </form>
        )}

        <div className="form-footer">
          <Link to="/login">Back to log in</Link>
        </div>
      </div>
    </div>
  );
}
