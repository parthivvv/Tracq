"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";

interface AuthState {
  token: string | null;
  userId: string | null;
  orgId: string | null;
  loading: boolean;
}

interface AuthContextValue extends AuthState {
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, name: string, orgName: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const COOKIE_MAX_AGE = 60 * 60 * 24 * 7; // 7 days

function setAuthStorage(token: string, userId: string, orgId: string) {
  localStorage.setItem("token", token);
  localStorage.setItem("userId", userId);
  localStorage.setItem("orgId", orgId);
  document.cookie = `tracq_token=${token};path=/;max-age=${COOKIE_MAX_AGE};samesite=lax`;
}

function clearAuthStorage() {
  localStorage.removeItem("token");
  localStorage.removeItem("userId");
  localStorage.removeItem("orgId");
  document.cookie = "tracq_token=;path=/;max-age=0";
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [state, setState] = useState<AuthState>({
    token: null,
    userId: null,
    orgId: null,
    loading: true,
  });

  useEffect(() => {
    const token = localStorage.getItem("token");
    const userId = localStorage.getItem("userId");
    const orgId = localStorage.getItem("orgId");
    setState({ token, userId, orgId, loading: false });
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await api.login(email, password);
      setAuthStorage(res.access_token, res.user_id, res.org_id);
      setState({
        token: res.access_token,
        userId: res.user_id,
        orgId: res.org_id,
        loading: false,
      });
      router.push("/dashboard");
    },
    [router],
  );

  const signup = useCallback(
    async (email: string, name: string, orgName: string) => {
      const res = await api.signup({ email, name, org_name: orgName });
      setAuthStorage(res.access_token, res.user_id, res.org_id);
      setState({
        token: res.access_token,
        userId: res.user_id,
        orgId: res.org_id,
        loading: false,
      });
      router.push("/dashboard");
    },
    [router],
  );

  const logout = useCallback(() => {
    clearAuthStorage();
    setState({ token: null, userId: null, orgId: null, loading: false });
    router.push("/login");
  }, [router]);

  return (
    <AuthContext.Provider value={{ ...state, login, signup, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

export function useRequireAuth() {
  const auth = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!auth.loading && !auth.token) {
      router.push("/login");
    }
  }, [auth.loading, auth.token, router]);

  return auth;
}
