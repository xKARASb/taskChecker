import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { messageForAuthError, pathAfterLogin } from "./authErrors";
import styles from "./pages.module.css";
import { hasErrors, validateLogin } from "./validation";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    document.title = "Вход — taskChecker";
  }, []);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const next = validateLogin(email, password);
    setFieldErrors(next);
    if (hasErrors(next)) return;
    setPending(true);
    setFormError(null);
    try {
      await login({ email: email.trim(), password });
      navigate(pathAfterLogin(location.state), { replace: true });
    } catch (error) {
      setFormError(messageForAuthError(error, "login"));
    } finally {
      setPending(false);
    }
  }

  return (
    <div className={styles.narrow}>
      <p className={styles.kicker}>Преподаватель</p>
      <Card title="Вход">
        <form className={styles.stack} onSubmit={onSubmit} noValidate>
          {formError ? <Alert tone="error">{formError}</Alert> : null}
          <Input
            label="Электронная почта"
            type="email"
            autoComplete="email"
            value={email}
            error={fieldErrors.email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <Input
            label="Пароль"
            type="password"
            autoComplete="current-password"
            value={password}
            error={fieldErrors.password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <Button type="submit" loading={pending}>
            Войти
          </Button>
          <p className={styles.switch}>
            Нет аккаунта? <Link to="/register">Зарегистрироваться</Link>
          </p>
        </form>
      </Card>
    </div>
  );
}
