import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getMe, loginTeacher, registerTeacher } from "../api/auth";
import { getToken, setToken, setUnauthorizedHandler } from "../api/client";
import type { LoginRequest, RegisterRequest, Teacher } from "../api/types";

type Status = "loading" | "anonymous" | "authenticated";

type AuthContextValue = {
  teacher: Teacher | null;
  status: Status;
  login: (input: LoginRequest) => Promise<void>;
  register: (input: RegisterRequest) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [teacher, setTeacher] = useState<Teacher | null>(null);
  const [status, setStatus] = useState<Status>(() => (getToken() ? "loading" : "anonymous"));

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setTeacher(null);
      setStatus("anonymous");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!getToken()) return;
    let cancelled = false;
    getMe()
      .then((me) => {
        if (cancelled) return;
        setTeacher(me);
        setStatus("authenticated");
      })
      .catch(() => {
        if (cancelled) return;
        setToken(null);
        setTeacher(null);
        setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (input: LoginRequest) => {
    const me = await loginTeacher(input);
    setTeacher(me);
    setStatus("authenticated");
  }, []);

  const register = useCallback(async (input: RegisterRequest) => {
    const me = await registerTeacher(input);
    setTeacher(me);
    setStatus("authenticated");
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setTeacher(null);
    setStatus("anonymous");
  }, []);

  const value = useMemo(
    () => ({ teacher, status, login, register, logout }),
    [teacher, status, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth должен вызываться внутри AuthProvider");
  return value;
}
