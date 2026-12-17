import { mockRequest } from "./mock.js";

const USE_MOCK = import.meta.env.VITE_USE_MOCK === "true";

class ApiError extends Error {
  constructor(status, data) {
    super(data?.detail || `HTTP ${status}`);
    this.status = status;
    this.data = data;
  }
}

let onUnauthorized = () => {};
let sessionVersion = 0;
let pendingRefresh;
const authEndpoints = new Set(["/auth/login/", "/auth/google/", "/auth/refresh/"]);
export const setUnauthorizedHandler = (handler) => {
  onUnauthorized = handler;
};

export const session = {
  get token() {
    return localStorage.getItem("access");
  },
  get role() {
    return localStorage.getItem("role");
  },
  set({ access, refresh, role }) {
    sessionVersion++;
    localStorage.setItem("access", access);
    if (refresh) localStorage.setItem("refresh", refresh);
    else localStorage.removeItem("refresh");
    localStorage.setItem("role", role);
  },
  clear() {
    sessionVersion++;
    localStorage.removeItem("access");
    localStorage.removeItem("refresh");
    localStorage.removeItem("role");
  },
};

async function request(path, method, jsonBody, form, token) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (jsonBody !== undefined) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch("/api" + path, { method, headers, body: jsonBody ?? form });
  } catch {
    throw new ApiError(0, { detail: "Brak połączenia z serwerem." });
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data);
  return data;
}

function refreshAccess(version) {
  if (pendingRefresh?.version === version) return pendingRefresh.promise;
  const refresh = localStorage.getItem("refresh");
  if (!refresh) return Promise.resolve(null);

  const promise = request("/auth/refresh/", "POST", JSON.stringify({ refresh }))
    .then(data => {
      if (version !== sessionVersion) return null;
      if (typeof data?.access !== "string" || !data.access) return null;
      localStorage.setItem("access", data.access);
      if (data.refresh) localStorage.setItem("refresh", data.refresh);
      return data.access;
    })
    .finally(() => {
      if (pendingRefresh?.promise === promise) pendingRefresh = undefined;
    });
  pendingRefresh = { version, promise };
  return promise;
}

function expireSession(version) {
  if (version !== sessionVersion) return;
  session.clear();
  onUnauthorized();
}

export async function api(path, { method = "GET", json, form } = {}) {
  const jsonBody = json ? JSON.stringify(json) : undefined;
  if (USE_MOCK) return mockRequest(path, { method, body: jsonBody, form });
  if (authEndpoints.has(path)) return request(path, method, jsonBody, form);

  const version = sessionVersion;
  const token = session.token;
  try {
    return await request(path, method, jsonBody, form, token);
  } catch (error) {
    if (error.status !== 401 || version !== sessionVersion) throw error;

    let updatedToken;
    try {
      updatedToken = session.token !== token ? session.token : await refreshAccess(version);
    } catch (refreshError) {
      if ([400, 401, 403].includes(refreshError.status)) expireSession(version);
      throw refreshError;
    }

    if (version !== sessionVersion) throw error;
    if (!updatedToken) {
      expireSession(version);
      throw error;
    }
    try {
      return await request(path, method, jsonBody, form, updatedToken);
    } catch (retryError) {
      if (retryError.status === 401 && session.token === updatedToken) expireSession(version);
      throw retryError;
    }
  }
}
