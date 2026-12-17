import { Navigate, Outlet, useLocation } from "react-router-dom";
import { FullPageSpinner } from "../components/Spinner";
import { useAuth } from "./AuthContext";

export function ProtectedRoute() {
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") return <FullPageSpinner label="Проверяем сессию" />;
  if (status !== "authenticated") {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <Outlet />;
}

export function GuestOnly() {
  const { status } = useAuth();
  if (status === "loading") return <FullPageSpinner label="Проверяем сессию" />;
  if (status === "authenticated") return <Navigate to="/teacher" replace />;
  return <Outlet />;
}
