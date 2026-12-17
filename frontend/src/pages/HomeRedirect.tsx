import { Navigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { FullPageSpinner } from "../components/Spinner";

export function HomeRedirect() {
  const { status } = useAuth();
  if (status === "loading") return <FullPageSpinner label="Загрузка" />;
  return <Navigate to={status === "authenticated" ? "/teacher" : "/login"} replace />;
}
