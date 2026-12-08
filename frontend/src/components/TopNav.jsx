import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import LoopMark from "./LoopMark";

export default function TopNav() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login");
  }

  return (
    <header className="topnav">
      <Link to={user ? "/dashboard" : "/login"} className="brand">
        <LoopMark />
        LearnLoop
      </Link>

      {user && (
        <nav className="nav-links">
          <span className="role-pill">{user.role}</span>
          <Link to="/dashboard">Dashboard</Link>
          {/* Use case 21: Browse question bank (approved teachers only; Use case 6 hides it while pending) */}
          {user.role === "teacher" && !user.pending_approval && <Link to="/teacher/bank">Question bank</Link>}
          {user.role === "admin" && <Link to="/admin">Admin</Link>}
          <button className="linklike" onClick={handleLogout}>
            Log out
          </button>
        </nav>
      )}
    </header>
  );
}
