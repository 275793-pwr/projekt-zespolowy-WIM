import assert from "node:assert/strict";
import { createServer } from "vite";
import { mockRequest } from "./src/mock.js";

const storage = new Map();
globalThis.localStorage = {
  getItem: key => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
  removeItem: key => storage.delete(key),
};
const server = await createServer({ optimizeDeps: { noDiscovery: true }, server: { middlewareMode: true, hmr: false }, envFile: false, define: { "import.meta.env.VITE_USE_MOCK": '"false"' } });
try {
  const { api, session, setUnauthorizedHandler } = await server.ssrLoadModule("/src/api.js");
  let logouts = 0;
  setUnauthorizedHandler(() => logouts++);
  for (const status of [401, 403, 503]) {
    globalThis.fetch = async () => Response.json({ detail: "Błąd Google" }, { status });
    await assert.rejects(api("/auth/google/", { method: "POST", json: { credential: "bad" } }), { status, message: "Błąd Google" });
    assert.equal(logouts, 0);
  }
  globalThis.fetch = async () => Response.json({}, { status: 401 });
  await assert.rejects(api("/auth/login/"));
  await assert.rejects(api("/me/"));
  assert.equal(logouts, 1);
  session.set(await mockRequest("/auth/google/", { method: "POST", body: JSON.stringify({ credential: "mock" }) }));
  assert.equal(session.role, "student");
  assert.equal(session.token, "mock");
  session.clear();
  assert.equal(session.token, null);
  console.log("Google login OK");
} finally {
  await server.close();
}
