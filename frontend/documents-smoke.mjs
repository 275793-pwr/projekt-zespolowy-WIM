import assert from "node:assert/strict";
const storage = new Map();
globalThis.localStorage = { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) };
const { mockRequest } = await import("./src/mock.js");
await mockRequest("/auth/login/", { body: JSON.stringify({ email: "admin@example.com" }) });
const form = new FormData();
form.append("file", new File(["%PDF-"], "regulamin.pdf"));
const doc = await mockRequest("/documents/", { method: "POST", form });
assert.equal(doc.status, "processing");
await assert.rejects(mockRequest("/documents/" + doc.id + "/", { method: "DELETE" }), { status: 409 });
function finish() {
  const docs = JSON.parse(storage.get("mock-documents"));
  docs[0].finish_at = 0;
  storage.set("mock-documents", JSON.stringify(docs));
}
finish();
assert.equal((await mockRequest("/documents/"))[0].status, "ready");
assert.equal((await mockRequest("/documents/" + doc.id + "/reindex/", { method: "POST" })).status, "processing");
finish();
await mockRequest("/documents/");
await mockRequest("/documents/" + doc.id + "/", { method: "DELETE" });
assert.deepEqual(await mockRequest("/documents/"), []);
form.set("file", new File(["%PDF-"], "scan.pdf"));
await mockRequest("/documents/", { method: "POST", form });
finish();
assert.equal((await mockRequest("/documents/"))[0].status, "failed");
await mockRequest("/auth/login/", { body: JSON.stringify({ email: "student@example.com" }) });
await assert.rejects(mockRequest("/documents/"), { status: 403 });
console.log("Document lifecycle smoke test passed");
