import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/api/client";
import type { AuthMeOut } from "@/api/types";

type AuthContextValue = {
  me: AuthMeOut | null;
  loading: boolean;
  refresh: () => Promise<void>;
  setMe: (me: AuthMeOut | null) => void;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);
const SESSION_KEY = "barkat.session";

function readSession(): AuthMeOut | null {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    return raw ? (JSON.parse(raw) as AuthMeOut) : null;
  } catch {
    return null;
  }
}

function writeSession(me: AuthMeOut | null) {
  try {
    if (me) sessionStorage.setItem(SESSION_KEY, JSON.stringify(me));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* private mode still works for this tab */
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const cached = readSession();
  const [me, setMeState] = useState<AuthMeOut | null>(cached);
  const [loading, setLoading] = useState(!cached);
  const hasMe = useRef(Boolean(cached));

  const setMe = useCallback((next: AuthMeOut | null) => {
    hasMe.current = Boolean(next);
    setMeState(next);
    writeSession(next);
  }, []);

  const refresh = useCallback(async () => {
    if (!hasMe.current) setLoading(true);
    try {
      const m = await api.me();
      setMe(m);
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, [setMe]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setMe(null);
    }
  }, [setMe]);

  const value = useMemo(
    () => ({ me, loading, refresh, setMe, logout }),
    [me, loading, refresh, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
