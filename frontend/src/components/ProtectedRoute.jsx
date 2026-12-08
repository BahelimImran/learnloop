import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

// Use case 3 (protected routes) + Use case 6 (RBAC)
export default function ProtectedRoute({ children, allowedRoles }) {
  const { user, loading } = useAuth();

  if (loading) {
    return <div className="center-loading">Loading...</div>;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to="/dashboard" replace />;
  }

  // Use case 6: RBAC - a teacher awaiting approval can't open teacher pages; /dashboard shows the waiting page
  if (allowedRoles && allowedRoles.includes("teacher") && user.pending_approval) {
    return <Navigate to="/dashboard" replace />;
  }

  return children;
}
