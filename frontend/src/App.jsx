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
import MyResult from "./pages/MyResult";
import AdminPanel from "./pages/AdminPanel";
import QuestionBank from "./pages/QuestionBank";
import CreateTest from "./pages/CreateTest";
import TestDetail from "./pages/TestDetail";
import AnswerSheet from "./pages/AnswerSheet";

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

          {/* Use case 23: Generate questions - Create test step 1. Use case 15: steps 2-3 */}
          <Route
            path="/teacher/class/:classId/new-test"
            element={
              <ProtectedRoute allowedRoles={["teacher"]}>
                <Shell><CreateTest /></Shell>
              </ProtectedRoute>
            }
          />

          {/* Use case 15: CREATE TEST - read-only test page. Use case 19: TRACK PROGRESS - students and scores */}
          <Route
            path="/teacher/test/:testId"
            element={
              <ProtectedRoute allowedRoles={["teacher"]}>
                <Shell><TestDetail /></Shell>
              </ProtectedRoute>
            }
          />

          {/* Use case 19: TRACK PROGRESS - one student's answer sheet (teacher view) */}
          <Route
            path="/teacher/assignment/:assignmentId"
            element={
              <ProtectedRoute allowedRoles={["teacher"]}>
                <Shell><AnswerSheet /></Shell>
              </ProtectedRoute>
            }
          />

          {/* Use case 21: Browse question bank */}
          <Route
            path="/teacher/bank"
            element={
              <ProtectedRoute allowedRoles={["teacher"]}>
                <Shell><QuestionBank /></Shell>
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

          {/* Use case 24: View my result */}
          <Route
            path="/student/result/:assignmentId"
            element={
              <ProtectedRoute allowedRoles={["student"]}>
                <Shell><MyResult /></Shell>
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
