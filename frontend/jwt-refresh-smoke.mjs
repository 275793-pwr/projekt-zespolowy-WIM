import assert from "node:assert/strict";
import { createServer } from "vite";

const storage = new Map();
globalThis.localStorage = {
  getItem: key => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: key => storage.delete(key),
};

const server = await createServer({
  configFile: false, optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
  envFile: false, define: { "import.meta.env.VITE_USE_MOCK": '"false"' },
});
try {
  const { api, session, setUnauthorizedHandler } = await server.ssrLoadModule("/src/api.js");
  let refreshes = 0;
  let logouts = 0;
  let rejectRefresh = false;
  setUnauthorizedHandler(() => logouts++);
  globalThis.fetch = async (url, opts) => {
    if (url === "/api/auth/refresh/") {
      refreshes++;
      assert.deepEqual(JSON.parse(opts.body), { refresh: "refresh-token" });
      return rejectRefresh
        ? Response.json({}, { status: 401 })
        : Response.json({ access: "renewed" });
    }
    if (url.startsWith("/api/auth/")) return Response.json({ detail: "Błąd logowania" }, { status: 401 });
    return opts.headers.Authorization === "Bearer renewed"
      ? Response.json({ ok: true })
      : Response.json({}, { status: 401 });
  };
  session.set({ access: "expired", refresh: "refresh-token", role: "student" });
  assert.deepEqual(await Promise.all([api("/me/"), api("/conversations/")]), [{ ok: true }, { ok: true }]);
  assert.equal(refreshes, 1);
  assert.equal(session.token, "renewed");
  assert.equal(session.role, "student");

  for (const path of ["/auth/login/", "/auth/google/"]) {
    await assert.rejects(api(path, { method: "POST", json: {} }), { message: "Błąd logowania" });
  }
  assert.equal(refreshes, 1);
  assert.equal(logouts, 0);

  session.set({ access: "expired", refresh: "refresh-token", role: "student" });
  rejectRefresh = true;
  await assert.rejects(api("/me/"), { status: 401 });
  assert.equal(logouts, 1);
  assert.equal(session.token, null);
  assert.equal(storage.has("refresh"), false);

  let finishRefresh;
  let refreshStarted;
  const started = new Promise(resolve => { refreshStarted = resolve; });
  globalThis.fetch = async url => {
    if (url === "/api/auth/refresh/") {
      refreshStarted();
      return new Promise(resolve => { finishRefresh = resolve; });
    }
    return Response.json({}, { status: 401 });
  };
  session.set({ access: "expired", refresh: "refresh-token", role: "student" });
  const result = assert.rejects(api("/me/"), { status: 401 });
  await started;
  session.clear();
  session.set({ access: "other-account", refresh: "new-refresh", role: "corpus_admin" });
  finishRefresh(Response.json({ access: "stale" }));
  await result;
  assert.equal(session.token, "other-account");
  assert.equal(storage.get("refresh"), "new-refresh");
  assert.equal(logouts, 1);
  console.log("JWT refresh smoke test passed");
} finally {
  await server.close();
}
