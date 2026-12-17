import { Route, Routes } from "react-router-dom";
import { GuestOnly, ProtectedRoute } from "./auth/ProtectedRoute";
import { AppLayout } from "./components/Layout";
import { HomeRedirect } from "./pages/HomeRedirect";
import { LoginPage } from "./pages/LoginPage";
import { NewTaskPage } from "./pages/NewTaskPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { RegisterPage } from "./pages/RegisterPage";
import { StudentTaskPage } from "./pages/StudentTaskPage";
import { SubmissionPage } from "./pages/SubmissionPage";
import { TaskDetailPage } from "./pages/TaskDetailPage";
import { TeacherDashboardPage } from "./pages/TeacherDashboardPage";

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<HomeRedirect />} />
        <Route element={<GuestOnly />}>
          <Route path="login" element={<LoginPage />} />
          <Route path="register" element={<RegisterPage />} />
        </Route>
        <Route element={<ProtectedRoute />}>
          <Route path="teacher" element={<TeacherDashboardPage />} />
          <Route path="teacher/tasks/new" element={<NewTaskPage />} />
          <Route path="teacher/tasks/:id" element={<TaskDetailPage />} />
          <Route path="teacher/tasks/:id/submissions/:submissionId" element={<SubmissionPage />} />
        </Route>
        <Route path="t/:shareToken" element={<StudentTaskPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
