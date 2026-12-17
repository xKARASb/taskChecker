import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Input } from "../components/Input";
import { messageForAuthError } from "./authErrors";
import styles from "./pages.module.css";
import { hasErrors, validateRegister } from "./validation";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<{ name?: string; email?: string; password?: string }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    document.title = "Регистрация — taskChecker";
  }, []);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const next = validateRegister(name, email, password);
    setFieldErrors(next);
    if (hasErrors(next)) return;
    setPending(true);
    setFormError(null);
    try {
      await register({ name: name.trim(), email: email.trim(), password });
      navigate("/teacher", { replace: true });
    } catch (error) {
      setFormError(messageForAuthError(error, "register"));
    } finally {
      setPending(false);
    }
  }

  return (
    <div className={styles.narrow}>
      <p className={styles.kicker}>Преподаватель</p>
      <Card title="Регистрация">
        <form className={styles.stack} onSubmit={onSubmit} noValidate>
          {formError ? <Alert tone="error">{formError}</Alert> : null}
          <Input
            label="Имя"
            autoComplete="name"
            value={name}
            error={fieldErrors.name}
            onChange={(event) => setName(event.target.value)}
          />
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
            autoComplete="new-password"
            hint="От 8 до 128 символов"
            value={password}
            error={fieldErrors.password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <Button type="submit" loading={pending}>
            Зарегистрироваться
          </Button>
          <p className={styles.switch}>
            Уже есть аккаунт? <Link to="/login">Войти</Link>
          </p>
        </form>
      </Card>
    </div>
  );
}
