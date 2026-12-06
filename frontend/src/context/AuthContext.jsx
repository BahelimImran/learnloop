import { createContext, useContext, useEffect, useState, useCallback } from "react";
import api, { setTokens, clearTokens } from "../api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  // Use case 7: GET CURRENT USER
  const loadMe = useCallback(async () => {
    const token = localStorage.getItem("access_token");
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.get("/auth/me");
      setUser(res.data);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMe();
  }, [loadMe]);

  // Use case 2: USER LOGIN
  async function login(email, password) {
    const res = await api.post("/auth/login", { email, password });
    setTokens(res.data);
    localStorage.setItem("role", res.data.role);
    await loadMe();
    return res.data;
  }

  // Use case 1: USER REGISTRATION
  async function signup(email, password, role) {
    return api.post("/auth/signup", { email, password, role });
  }

  // Use case 5: LOGOUT
  async function logout() {
    const refresh_token = localStorage.getItem("refresh_token");
    try {
      if (refresh_token) await api.post("/auth/logout", { refresh_token });
    } catch {
      // ignore - clearing local state regardless
    }
    clearTokens();
    setUser(null);
  }

  // ??-2-explain
  return (
    <AuthContext.Provider value={{ user, loading, login, signup, logout, refreshUser: loadMe }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
