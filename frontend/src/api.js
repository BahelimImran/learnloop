import axios from "axios";

export const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

const api = axios.create({ baseURL: API_BASE_URL });

function getTokens() {
  return {
    access: localStorage.getItem("access_token"),
    refresh: localStorage.getItem("refresh_token"),
  };
}

export function setTokens({ access_token, refresh_token }) {
  if (access_token) localStorage.setItem("access_token", access_token);
  if (refresh_token) localStorage.setItem("refresh_token", refresh_token);
}

export function clearTokens() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("refresh_token");
  localStorage.removeItem("role");
}

// Attach access token to every request (Use case 3: protected route access)
api.interceptors.request.use((config) => {
  const { access } = getTokens();
  if (access) {
    config.headers.Authorization = `Bearer ${access}`;
  }
  return config;
});

// Use case 9: Refresh token flow - transparently retry once on 401
let refreshingPromise = null;

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    const status = error.response?.status;

    if (status === 401 && !original._retry) {
      original._retry = true;
      const { refresh } = getTokens();
      if (!refresh) {
        clearTokens();
        return Promise.reject(error);
      }

      try {
        if (!refreshingPromise) {
          refreshingPromise = axios
            .post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refresh })
            .then((res) => {
              setTokens(res.data);
              localStorage.setItem("role", res.data.role);
              return res.data;
            })
            .finally(() => {
              refreshingPromise = null;
            });
        }
        const data = await refreshingPromise;
        original.headers.Authorization = `Bearer ${data.access_token}`;
        return api(original);
      } catch (refreshErr) {
        clearTokens();
        window.location.href = "/login";
        return Promise.reject(refreshErr);
      }
    }

    return Promise.reject(error);
  }
);

// Shared error helper: turns an API error into readable text for an alert.
// FastAPI sends `detail` as a string, or (422 validation) as a list of {msg, loc, ...}.
export function getErrorMessage(err, fallback = "Something went wrong. Please try again.") {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((d) => (typeof d === "string" ? d : d?.msg))
      .filter((m) => typeof m === "string" && m.trim())
      // Pydantic prefixes custom validator messages with "Value error, ".
      .map((m) => m.replace(/^Value error,\s*/, ""));
    const unique = [...new Set(messages)];
    if (unique.length > 0) return unique.join(", ");
  }
  return fallback;
}

export default api;
