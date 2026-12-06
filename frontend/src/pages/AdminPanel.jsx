import { useEffect, useState } from "react";
import api from "../api";

export default function AdminPanel() {
  const [tab, setTab] = useState("users");
  const [users, setUsers] = useState([]);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);

  async function loadUsers() {
    const res = await api.get("/admin/users");
    setUsers(res.data);
  }

  async function loadLogs() {
    const res = await api.get("/admin/audit-logs");
    setLogs(res.data);
  }

  async function loadAll() {
    setLoading(true);
    try {
      await Promise.all([loadUsers(), loadLogs()]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  // Use case 12: ADMIN CONTROL - disable/enable a user
  async function toggleActive(user) {
    await api.patch(`/admin/users/${user.id}`, { is_active: !user.is_active });
    loadUsers();
  }

  if (loading) return <div className="center-loading">Loading admin panel...</div>;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Admin</p>
          <h1 className="page-title">Platform control</h1>
          <p className="page-desc">Manage accounts and review recent activity.</p>
        </div>
      </div>

      <div className="nav-links mt-24" style={{ marginBottom: 20, gap: 18 }}>
        <button className="linklike" onClick={() => setTab("users")} style={{ fontWeight: tab === "users" ? 700 : 500 }}>
          Users
        </button>
        <button className="linklike" onClick={() => setTab("logs")} style={{ fontWeight: tab === "logs" ? 700 : 500 }}>
          Audit log
        </button>
      </div>

      {tab === "users" && (
        <div className="card">
          <table className="data-table">
            <thead>
              <tr>
                <th>Email</th>
                <th>Role</th>
                <th>Verified</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}</td>
                  <td style={{ textTransform: "capitalize" }}>{u.role}</td>
                  <td>{u.is_verified ? "Yes" : "No"}</td>
                  <td>
                    <span className={`status-badge ${u.is_active ? "status-completed" : "status-assigned"}`}>
                      {u.is_active ? "Active" : "Disabled"}
                    </span>
                  </td>
                  <td>
                    <button className="btn btn-ghost" onClick={() => toggleActive(u)}>
                      {u.is_active ? "Disable" : "Enable"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "logs" && (
        <div className="card">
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
        </div>
      )}
    </div>
  );
}
