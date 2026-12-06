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
          {user.role === "admin" && <Link to="/admin">Admin</Link>}
          <button className="linklike" onClick={handleLogout}>
            Log out
          </button>
        </nav>
      )}
    </header>
  );
}
