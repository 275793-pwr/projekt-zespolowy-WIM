const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const account = () => localStorage.getItem("mock-email") || "student@example.com";
const historyKey = () => "mock-conversations:" + account();

export async function mockRequest(path, opts = {}) {
  await wait(250);
  const body = opts.body ? JSON.parse(opts.body) : {};
  if (path === "/auth/google/") {
    if (!body.credential) throw Object.assign(new Error("Brak tokenu Google."), { status: 400 });
    localStorage.setItem("mock-email", "student@example.com");
    return { access: "mock", refresh: "mock", role: "student" };
  }
  if (path === "/auth/login/") {
    const email = body.email.trim().toLowerCase();
    localStorage.setItem("mock-email", email);
    return { access: "mock", refresh: "mock", role: email.startsWith("admin") ? "corpus_admin" : "student" };
  }
  if (path === "/me/") return { email: account(), role: localStorage.getItem("role") || "student" };
  if (path.startsWith("/documents/")) return mockDocuments(path, opts);

  const threads = JSON.parse(localStorage.getItem(historyKey()) || "[]");
  if (path === "/conversations/") {
    return threads.map(({ id, title, updated_at }) => ({ id, title, updated_at }));
  }
  const match = path.match(/^\/conversations\/([^/]+)\/$/);
  if (match) {
    const thread = threads.find(item => item.id === match[1]);
    if (!thread) throw Object.assign(new Error("Nie znaleziono rozmowy."), { status: 404 });
    return thread;
  }
  if (path === "/ask/") {
    const existing = threads.find(item => item.id === body.conversation_id);
    const thread = existing || { id: crypto.randomUUID(), title: body.question.slice(0, 80), messages: [] };
    const question = body.question.toLowerCase();
    const result = { message_id: crypto.randomUUID(), conversation_id: thread.id,
      status: "answered", answer: "Za semestr można uzyskać 30 punktów ECTS [1].",
      sources: [{ document_title: "Regulamin studiów", page: 3, chapter: "§ 9", excerpt: "Za semestr studiów student może uzyskać 30 punktów ECTS..." }] };
    if (question.includes("błąd")) {
      Object.assign(result, { status: "error", answer: "Usługa odpowiedzi jest chwilowo niedostępna.", sources: [] });
    } else if (question.includes("żurek")) {
      Object.assign(result, { status: "refused", answer: "Nie znalazłem tego w dokumentach.", sources: [] });
    }
    thread.messages.push(
      { id: crypto.randomUUID(), role: "user", content: body.question },
      { id: result.message_id, role: "assistant", content: result.answer, status: result.status, sources: result.sources },
    );
    thread.updated_at = new Date().toISOString();
    localStorage.setItem(historyKey(), JSON.stringify([thread, ...threads.filter(item => item.id !== thread.id)]));
    return result;
  }
  throw new Error("mock: " + path);
}


function mockDocuments(path, opts) {
  const fail = (status, message) => { throw Object.assign(new Error(message), { status }); };
  if (!account().startsWith("admin")) return fail(403, "Brak uprawnien.");
  const docs = JSON.parse(localStorage.getItem("mock-documents") || "[]");
  const save = () => localStorage.setItem("mock-documents", JSON.stringify(docs));
  if (path === "/documents/" && opts.method === "POST") {
    const file = opts.form?.get("file");
    if (!file?.name?.toLowerCase().endsWith(".pdf")) return fail(400, "Wybierz plik PDF.");
    const doc = { id: crypto.randomUUID(), title: opts.form.get("title") || file.name,
      created_at: new Date().toISOString(), status: "uploaded", failure_reason: "",
      page_count: 0, chunk_count: 0, finish_at: Date.now() + 2000,
      demo_failure: file.name.toLowerCase().includes("scan") };
    docs.unshift(doc);
    save();
    return doc;
  }
  if (path === "/documents/" && (!opts.method || opts.method === "GET")) {
    for (const doc of docs) {
      if (["uploaded", "processing"].includes(doc.status) && Date.now() >= doc.finish_at) {
        Object.assign(doc, doc.demo_failure
          ? { status: "failed", failure_reason: "PDF nie zawiera warstwy tekstowej." }
          : { status: "ready", page_count: 3, chunk_count: 8, failure_reason: "" });
      } else if (doc.status === "uploaded") {
        doc.status = "processing";
      }
    }
    save();
    return docs;
  }
  const match = path.match(/^\/documents\/([^/]+)\/(reindex\/)?$/);
  const index = docs.findIndex(doc => doc.id === match?.[1]);
  if (index < 0) return fail(404, "Nie znaleziono dokumentu.");
  const doc = docs[index];
  if (["uploaded", "processing"].includes(doc.status)) return fail(409, "Dokument jest przetwarzany.");
  if (match[2] && opts.method === "POST") {
    Object.assign(doc, { status: "processing", failure_reason: "", finish_at: Date.now() + 2000 });
    save();
    return doc;
  }
  if (!match[2] && opts.method === "DELETE") {
    docs.splice(index, 1);
    save();
    return null;
  }
  return fail(405, "Niedozwolona operacja.");
}
