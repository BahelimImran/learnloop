// Use case 12: ADMIN CONTROL - users list, enable/disable
// Use case 11: AUDIT LOG - recent activity
// Use case 33: APPROVE TEACHER - "Pending teachers" tab with approve/reject
import { useEffect, useState } from "react";
import api, { getErrorMessage } from "../api";

function isPendingTeacher(u) {
  return u.role === "teacher" && u.is_active && u.pending_approval;
}

function formatDate(value) {
  return value ? new Date(value).toLocaleDateString() : "-";
}

export default function AdminPanel() {
  const [tab, setTab] = useState("users");
  const [users, setUsers] = useState([]);
  const [pending, setPending] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionSuccess, setActionSuccess] = useState("");
  // { id, action } of the running action; every action button is disabled while it is set.
  const [busyAction, setBusyAction] = useState(null);

  async function fetchLists() {
    const [usersRes, pendingRes, logsRes] = await Promise.all([
      api.get("/admin/users"),
      api.get("/admin/teachers/pending"),
      api.get("/admin/audit-logs"),
    ]);
    setUsers(usersRes.data);
    setPending(pendingRes.data);
    setLogs(logsRes.data);
  }

  async function loadAll() {
    setLoading(true);
    setLoadError("");
    try {
      await fetchLists();
    } catch (err) {
      setLoadError(getErrorMessage(err, "Couldn't load the admin panel. Please try again."));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  // After an action succeeds, refresh the lists without the full-page spinner.
  async function refreshAfterAction() {
    try {
      await fetchLists();
    } catch (err) {
      setActionError(`Saved, but couldn't refresh the lists (${getErrorMessage(err)}). Reload the page.`);
    }
  }

  function startAction(userId, action) {
    setBusyAction({ id: userId, action });
    setActionError("");
    setActionSuccess("");
  }

  // Use case 12: ADMIN CONTROL - disable/enable a user
  async function toggleActive(user) {
    startAction(user.id, "toggle");
    try {
      await api.patch(`/admin/users/${user.id}`, { is_active: !user.is_active });
      setActionSuccess(`${user.email} ${user.is_active ? "disabled" : "enabled"}.`);
      await refreshAfterAction();
    } catch (err) {
      setActionError(getErrorMessage(err, `Couldn't update ${user.email}. Please try again.`));
    } finally {
      setBusyAction(null);
    }
  }

  // Use case 33: APPROVE TEACHER - approve gives full teacher access at once
  async function approveTeacher(user) {
    startAction(user.id, "approve");
    try {
      await api.post(`/admin/teachers/${user.id}/approve`);
      setActionSuccess(`${user.email} approved. Let them know on WhatsApp; the app doesn't send a message.`);
      await refreshAfterAction();
    } catch (err) {
      setActionError(getErrorMessage(err, `Couldn't approve ${user.email}. Please try again.`));
    } finally {
      setBusyAction(null);
    }
  }

  // Use case 33: APPROVE TEACHER - reject disables the account and deletes mobile and school
  async function rejectTeacher(user) {
    if (!window.confirm(`Reject ${user.email}? Their mobile and school will be deleted.`)) return;
    startAction(user.id, "reject");
    try {
      await api.post(`/admin/teachers/${user.id}/reject`);
      setActionSuccess(`${user.email} rejected. The account is disabled.`);
      await refreshAfterAction();
    } catch (err) {
      setActionError(getErrorMessage(err, `Couldn't reject ${user.email}. Please try again.`));
    } finally {
      setBusyAction(null);
    }
  }

  if (loading) return <div className="center-loading">Loading admin panel...</div>;

  const busy = busyAction !== null;
  const isBusy = (id, action) => busyAction?.id === id && busyAction?.action === action;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Admin</p>
          <h1 className="page-title">Platform control</h1>
          <p className="page-desc">Manage accounts, approve teachers and review recent activity.</p>
        </div>
      </div>

      {loadError ? (
        <div className="card">
          <div className="alert alert-error" role="alert">
            {loadError}
          </div>
          <button type="button" className="btn btn-ghost" onClick={loadAll}>
            Try again
          </button>
        </div>
      ) : (
        <>
          <div className="nav-links mt-24" role="tablist" aria-label="Admin sections" style={{ marginBottom: 20, gap: 18 }}>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "users"}
              className="linklike"
              onClick={() => setTab("users")}
              style={{ fontWeight: tab === "users" ? 700 : 500 }}
            >
              Users
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "pending"}
              className="linklike"
              onClick={() => setTab("pending")}
              style={{ fontWeight: tab === "pending" ? 700 : 500 }}
            >
              Pending teachers ({pending.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "logs"}
              className="linklike"
              onClick={() => setTab("logs")}
              style={{ fontWeight: tab === "logs" ? 700 : 500 }}
            >
              Audit log
            </button>
          </div>

          {actionError && (
            <div className="alert alert-error" role="alert">
              {actionError}
            </div>
          )}
          {actionSuccess && (
            <div className="alert alert-success" role="status">
              {actionSuccess}
            </div>
          )}

          {tab === "users" && (
            <div className="card" role="tabpanel">
              {users.length === 0 ? (
                <div className="empty-state">No users yet.</div>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Verified</th>
                      <th>Status</th>
                      <th>
                        <span className="visually-hidden">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => {
                      const pendingTeacher = isPendingTeacher(u);
                      let statusClass = "status-completed";
                      let statusText = "Active";
                      if (!u.is_active) {
                        statusClass = "status-assigned";
                        statusText = "Disabled";
                      } else if (pendingTeacher) {
                        statusClass = "status-in_progress";
                        statusText = "Pending";
                      }
                      return (
                        <tr key={u.id}>
                          <td>{u.email}</td>
                          <td style={{ textTransform: "capitalize" }}>{u.role}</td>
                          <td>{u.is_verified ? "Yes" : "No"}</td>
                          <td>
                            <span className={`status-badge ${statusClass}`}>{statusText}</span>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-ghost"
                              onClick={() => toggleActive(u)}
                              disabled={busy}
                              aria-label={`${u.is_active ? "Disable" : "Enable"} ${u.email}`}
                            >
                              {isBusy(u.id, "toggle") ? "Saving..." : u.is_active ? "Disable" : "Enable"}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {/* Use case 33: APPROVE TEACHER - pending list, oldest first (order comes from the API) */}
          {tab === "pending" && (
            <div className="card" role="tabpanel">
              {pending.length === 0 ? (
                <div className="empty-state">No teachers waiting for approval.</div>
              ) : (
                <>
                  <p className="text-muted" style={{ marginTop: 0 }}>
                    Check each teacher on WhatsApp or by phone before you approve. Oldest sign-ups are listed first.
                  </p>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>School</th>
                        <th>Mobile</th>
                        <th>Signed up</th>
                        <th>
                          <span className="visually-hidden">Actions</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {pending.map((u) => (
                        <tr key={u.id}>
                          <td>{u.full_name || "-"}</td>
                          <td>{u.email}</td>
                          <td>{u.school_name || "-"}</td>
                          <td>{u.mobile || "-"}</td>
                          <td>{formatDate(u.created_at)}</td>
                          <td>
                            <div className="row-actions">
                              <button
                                type="button"
                                className="btn btn-primary"
                                onClick={() => approveTeacher(u)}
                                disabled={busy}
                                aria-label={`Approve ${u.email}`}
                              >
                                {isBusy(u.id, "approve") ? "Approving..." : "Approve"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost"
                                onClick={() => rejectTeacher(u)}
                                disabled={busy}
                                aria-label={`Reject ${u.email}`}
                              >
                                {isBusy(u.id, "reject") ? "Rejecting..." : "Reject"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </div>
          )}

          {tab === "logs" && (
            <div className="card" role="tabpanel">
              {logs.length === 0 ? (
                <div className="empty-state">No activity yet.</div>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>User</th>
                      <th>Action</th>
                      <th>IP</th>
                      <th>Detail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((log) => (
                      <tr key={log.id}>
                        <td>{new Date(log.created_at).toLocaleString()}</td>
                        <td>{log.user_email || "-"}</td>
                        <td>{log.action}</td>
                        <td>{log.ip_address || "-"}</td>
                        <td>{log.detail || "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
