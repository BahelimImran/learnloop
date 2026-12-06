import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AuthProvider } from "./context/AuthContext";
import ProtectedRoute from "./components/ProtectedRoute";
import TopNav from "./components/TopNav";

import Login from "./pages/Login";
import Signup from "./pages/Signup";
import ForgotPassword from "./pages/ForgotPassword";
import ResetPassword from "./pages/ResetPassword";
import VerifyEmail from "./pages/VerifyEmail";
import Dashboard from "./pages/Dashboard";
import ClassDetail from "./pages/ClassDetail";
import AttemptTest from "./pages/AttemptTest";
import AdminPanel from "./pages/AdminPanel";

function Shell({ children }) {
  return (
    <div className="app-shell">
      <TopNav />
      {children}
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Shell><Login /></Shell>} />
          <Route path="/signup" element={<Shell><Signup /></Shell>} />
          <Route path="/forgot-password" element={<Shell><ForgotPassword /></Shell>} />
          <Route path="/reset-password" element={<Shell><ResetPassword /></Shell>} />
          <Route path="/verify-email" element={<Shell><VerifyEmail /></Shell>} />

          <Route
            path="/dashboard"
            element={
              <ProtectedRoute>
                <Shell><Dashboard /></Shell>
              </ProtectedRoute>
            }
          />

          <Route
            path="/teacher/class/:classId"
            element={
              <ProtectedRoute allowedRoles={["teacher"]}>
                <Shell><ClassDetail /></Shell>
              </ProtectedRoute>
            }
          />

          <Route
            path="/student/attempt/:assignmentId"
            element={
              <ProtectedRoute allowedRoles={["student"]}>
                <Shell><AttemptTest /></Shell>
              </ProtectedRoute>
            }
          />

          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={["admin"]}>
                <Shell><AdminPanel /></Shell>
              </ProtectedRoute>
            }
          />

          <Route path="*" element={<Shell><Login /></Shell>} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
