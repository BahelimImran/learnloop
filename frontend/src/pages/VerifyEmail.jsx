import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api from "../api";
import LoopMark from "../components/LoopMark";

export default function VerifyEmail() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [status, setStatus] = useState("checking"); // checking | success | error

  useEffect(() => {
    if (!token) {
      setStatus("error");
      return;
    }
    api
      .post("/auth/verify-email", { token })
      .then(() => setStatus("success"))
      .catch(() => setStatus("error"));
  }, [token]);

  return (
    <div className="auth-page">
      <div className="auth-card" style={{ textAlign: "center" }}>
        <div className="auth-brand" style={{ justifyContent: "center" }}>
          <LoopMark size={30} />
        </div>
        {status === "checking" && <p className="text-muted">Verifying your email...</p>}
        {status === "success" && (
          <>
            <h1 className="auth-title">Email verified</h1>
            <p className="auth-subtitle">Your account is ready. You can log in now.</p>
          </>
        )}
        {status === "error" && (
          <>
            <h1 className="auth-title">Verification failed</h1>
            <p className="auth-subtitle">That link is invalid or has expired.</p>
          </>
        )}
        <Link className="btn btn-primary" to="/login" style={{ textDecoration: "none" }}>
          Go to log in
        </Link>
      </div>
    </div>
  );
}
