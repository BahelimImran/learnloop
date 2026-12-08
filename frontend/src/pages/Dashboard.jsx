import { useAuth } from "../context/AuthContext";
import TeacherDashboard from "./TeacherDashboard";
import StudentDashboard from "./StudentDashboard";
import PendingApproval from "./PendingApproval";

// Use case 6: RBAC - a pending teacher gets the waiting page instead of the teacher dashboard
export default function Dashboard() {
  const { user } = useAuth();

  if (!user) return null;
  if (user.role === "teacher" && user.pending_approval) return <PendingApproval />;
  if (user.role === "teacher") return <TeacherDashboard />;
  if (user.role === "student") return <StudentDashboard />;

  // admin lands here too - point them to the admin panel
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="page-eyebrow">Overview</p>
          <h1 className="page-title">Welcome, admin</h1>
          <p className="page-desc">Head to the Admin panel to manage users and review audit logs.</p>
        </div>
      </div>
    </div>
  );
}
