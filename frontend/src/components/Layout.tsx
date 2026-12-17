import { Link, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button } from "./Button";
import styles from "./Layout.module.css";

export function AppLayout() {
  const { status, teacher, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <Link to="/" className={styles.brand}>
          taskChecker
        </Link>
        <nav className={styles.nav} aria-label="Основное">
          {status === "authenticated" ? (
            <>
              <Link to="/teacher">Задания</Link>
              <span className={styles.who}>{teacher?.name}</span>
              <Button
                variant="ghost"
                onClick={() => {
                  logout();
                  navigate("/login");
                }}
              >
                Выйти
              </Button>
            </>
          ) : (
            <Link to="/login">Войти</Link>
          )}
        </nav>
      </header>
      <main className={styles.main}>
        <Outlet />
      </main>
    </div>
  );
}
