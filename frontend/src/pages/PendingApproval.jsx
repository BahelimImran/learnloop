// Use case 6: RBAC - a pending teacher sees only this waiting page until an admin approves them (UC 33)
import { useEffect, useState } from "react";
import api from "../api";
import { useAuth } from "../context/AuthContext";

export default function PendingApproval() {
  const { user, refreshUser } = useAuth();
  const [whatsapp, setWhatsapp] = useState(null);
  const [loadingContact, setLoadingContact] = useState(true);
  const [checking, setChecking] = useState(false);
  const [stillPending, setStillPending] = useState(false);

  // Use case 6: RBAC - load the admin's WhatsApp number. A missing number or a failed call
  // just hides the number and link; this page never turns into an error screen.
  useEffect(() => {
    let cancelled = false;
    api
      .get("/auth/approval-contact")
      .then((res) => {
        if (cancelled) return;
        // Contract: international digits, no "+". Keep digits only so the wa.me URL stays well-formed.
        const digits = String(res.data?.whatsapp ?? "").replace(/\D/g, "");
        setWhatsapp(digits || null);
      })
      .catch(() => {
        if (!cancelled) setWhatsapp(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingContact(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Use case 7: GET CURRENT USER - re-read /auth/me; once approved, Dashboard swaps in the teacher dashboard.
  async function handleCheckAgain() {
    setChecking(true);
    setStillPending(false);
    try {
      await refreshUser();
      // If this component is still on screen after the refresh, the account is still pending.
      setStillPending(true);
    } finally {
      setChecking(false);
    }
  }

  const message = `Hi, I signed up on LearnLoop as a teacher. My email is ${user?.email ?? ""}. Please approve my account.`;
  const waLink = whatsapp ? `https://wa.me/${whatsapp}?text=${encodeURIComponent(message)}` : null;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Teacher account</p>
          <h1 className="page-title">Waiting for approval</h1>
          <p className="page-desc">
            Thanks for signing up. An admin will check your details before you can create classes and tests.
          </p>
        </div>
      </div>

      <div className="card pending-card">
        <span className="status-badge status-assigned">Pending approval</span>
        <p className="mt-24">
          The admin will check your name, school and mobile number, usually with a quick WhatsApp message or call.
          Once you're approved, click <strong>Check again</strong> or reload the page to open your teacher dashboard.
        </p>

        {loadingContact ? (
          <p className="text-muted" role="status">
            Loading contact details...
          </p>
        ) : (
          waLink && (
            <p>
              Want to speed it up? Message the admin on WhatsApp at <strong>+{whatsapp}</strong>.
            </p>
          )
        )}

        {stillPending && (
          <div className="alert alert-info" role="status">
            Your account is still waiting for approval.
          </div>
        )}

        <div className="row-actions">
          {waLink && (
            <a className="btn btn-primary" href={waLink} target="_blank" rel="noopener noreferrer">
              Message on WhatsApp
              <span className="visually-hidden"> (opens in a new tab)</span>
            </a>
          )}
          <button type="button" className="btn btn-ghost" onClick={handleCheckAgain} disabled={checking}>
            {checking ? "Checking..." : "Check again"}
          </button>
        </div>
      </div>
    </div>
  );
}
