import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { setUnauthorizedHandler, tokenStore } from "../api/client";
import * as api from "../api/endpoints";
import type { User } from "../api/types";

interface AuthState {
  user: User | null;
  /** true finché non si sa se il token salvato è ancora valido */
  checking: boolean;
  sessionExpired: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  /** Admin che sta usando l'account di `user`; null se l'account è il proprio */
  impersonator: string | null;
  impersonate: (userId: string) => Promise<void>;
  stopImpersonating: () => Promise<void>;
}

// Token e nome dell'admin mentre usa un altro account: per tornare indietro senza login
const ADMIN_KEY = "chatbot.admin";
interface SavedAdmin {
  token: string;
  username: string;
}
const savedAdmin = (): SavedAdmin | null => {
  const raw = sessionStorage.getItem(ADMIN_KEY);
  return raw ? (JSON.parse(raw) as SavedAdmin) : null;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(() => tokenStore.get() !== null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [impersonator, setImpersonator] = useState(() => savedAdmin()?.username ?? null);

  const forgetAdmin = useCallback(() => {
    sessionStorage.removeItem(ADMIN_KEY);
    setImpersonator(null);
  }, []);

  const logout = useCallback(() => {
    tokenStore.clear();
    forgetAdmin();
    setUser(null);
  }, [forgetAdmin]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      tokenStore.clear();
      sessionStorage.removeItem(ADMIN_KEY);
      setImpersonator(null);
      setUser(null);
      setSessionExpired(true);
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!tokenStore.get()) return;
    api
      .me()
      .then(setUser)
      .catch(() => tokenStore.clear())
      .finally(() => setChecking(false));
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const token = await api.login(username, password);
    sessionStorage.removeItem(ADMIN_KEY);
    setImpersonator(null);
    tokenStore.set(token.access_token);
    try {
      setUser(await api.me());
      setSessionExpired(false);
    } catch (e) {
      tokenStore.clear();
      throw e;
    }
  }, []);

  const impersonate = useCallback(
    async (userId: string) => {
      const adminToken = tokenStore.get();
      if (!user || !adminToken) return;
      const token = await api.impersonateUser(userId);
      // se l'admin sta già usando un altro account, si torna comunque al suo
      const admin = savedAdmin() ?? { token: adminToken, username: user.username };
      sessionStorage.setItem(ADMIN_KEY, JSON.stringify(admin));
      tokenStore.set(token.access_token);
      setImpersonator(admin.username);
      setUser(await api.me());
    },
    [user],
  );

  const stopImpersonating = useCallback(async () => {
    const admin = savedAdmin();
    forgetAdmin();
    if (!admin) return;
    tokenStore.set(admin.token);
    try {
      setUser(await api.me());
    } catch {
      // token dell'admin scaduto nel frattempo: si torna al login
      logout();
    }
  }, [forgetAdmin, logout]);

  const value = useMemo(
    () => ({
      user,
      checking,
      sessionExpired,
      login,
      logout,
      impersonator,
      impersonate,
      stopImpersonating,
    }),
    [user, checking, sessionExpired, login, logout, impersonator, impersonate, stopImpersonating],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth fuori da AuthProvider");
  return ctx;
}
