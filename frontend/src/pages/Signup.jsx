// Use case 1: USER REGISTRATION (teachers also give full name, school and mobile for approval, UC 33)
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { getErrorMessage } from "../api";
import LoopMark from "../components/LoopMark";

export default function Signup() {
  const { signup } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("student");
  const [fullName, setFullName] = useState("");
  const [schoolName, setSchoolName] = useState("");
  const [mobile, setMobile] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [pendingNote, setPendingNote] = useState(false);
  const [devToken, setDevToken] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const isTeacher = role === "teacher";

  // Use case 1: USER REGISTRATION - teacher fields are sent only for teachers (a student sending them is a 422)
  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setPendingNote(false);
    setDevToken(null);
    setSubmitting(true);

    const payload = { email, password, role };
    if (isTeacher) {
      payload.full_name = fullName;
      payload.school_name = schoolName;
      payload.mobile = mobile;
    }

    try {
      const res = await signup(payload);
      setSuccess("Account created. Check your email to verify your account, then log in.");
      setPendingNote(isTeacher);
      // The API returns a verification_token only in this demo build (no email server wired up).
      if (res.data.verification_token) {
        setDevToken(res.data.verification_token);
      } else {
        // Teachers get a little longer to read the approval note before the redirect.
        setTimeout(() => navigate("/login"), isTeacher ? 4000 : 1800);
      }
    } catch (err) {
      // FastAPI validation errors (422) return a list of {msg, ...} objects; the helper handles both shapes.
      setError(getErrorMessage(err, "Couldn't create that account. Try a different email."));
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

        {error && (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        )}
        {success && (
          <div className="alert alert-success" role="status">
            {success}
            {pendingNote && (
              <>
                <br />
                An admin must approve your teacher account before you can use it.
              </>
            )}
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
            <label id="roleLabel">I am a</label>
            <div className="role-toggle" role="group" aria-labelledby="roleLabel">
              <button
                type="button"
                className={role === "student" ? "active" : ""}
                aria-pressed={role === "student"}
                onClick={() => setRole("student")}
              >
                Student
              </button>
              <button
                type="button"
                className={role === "teacher" ? "active" : ""}
                aria-pressed={role === "teacher"}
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

          {isTeacher && (
            <>
              <div className="field">
                <label htmlFor="fullName">Full name</label>
                <input
                  id="fullName"
                  type="text"
                  required
                  minLength={2}
                  maxLength={100}
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="schoolName">School name</label>
                <input
                  id="schoolName"
                  type="text"
                  required
                  minLength={2}
                  maxLength={150}
                  autoComplete="organization"
                  value={schoolName}
                  onChange={(e) => setSchoolName(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="mobile">Mobile</label>
                <input
                  id="mobile"
                  type="tel"
                  inputMode="tel"
                  required
                  maxLength={20}
                  autoComplete="tel"
                  value={mobile}
                  onChange={(e) => setMobile(e.target.value)}
                  placeholder="98765 43210"
                  aria-describedby="mobileHint"
                />
                <p id="mobileHint" className="field-hint">
                  So the admin can contact you on WhatsApp to approve your account. Only the admin sees it.
                </p>
              </div>
            </>
          )}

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
