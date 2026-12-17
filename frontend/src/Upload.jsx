import React, { useEffect, useRef, useState } from "react";
import { api } from "./api.js";

const LABEL = { uploaded: "Wgrany", processing: "Przetwarzanie", ready: "Gotowy", failed: "Błąd" };
const isProcessing = doc => ["uploaded", "processing"].includes(doc.status);
const dateFormat = new Intl.DateTimeFormat("pl-PL", { dateStyle: "medium", timeStyle: "short" });

export default function Upload() {
  const [docs, setDocs] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [listError, setListError] = useState("");
  const [busy, setBusy] = useState("");
  const [deleting, setDeleting] = useState(null);
  const inputRef = useRef(null);
  const inFlight = useRef(false);
  const mounted = useRef(false);
  const loading = useRef(null);

  async function load() {
    if (loading.current) return loading.current;
    const request = api("/documents/");
    loading.current = request;
    try {
      const result = await request;
      if (mounted.current) {
        setDocs(result);
        setListError("");
      }
    } catch {
      if (mounted.current) setListError("Nie udało się pobrać dokumentów. Spróbuj odświeżyć listę.");
    } finally {
      loading.current = null;
      if (mounted.current) setLoaded(true);
    }
  }

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (!docs.some(isProcessing)) return;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [docs]);

  async function run(key, operation, success) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(key);
    setError("");
    setMessage("");
    try {
      await operation();
      if (mounted.current) {
        setMessage(success);
        setDeleting(null);
      }
    } catch (err) {
      if (mounted.current) setError(
        [404, 405, 501].includes(err.status)
          ? "Ta operacja nie jest jeszcze dostępna na serwerze."
          : err.data?.file?.[0] || err.message || "Operacja nie powiodła się. Spróbuj ponownie."
      );
    } finally {
      await loading.current?.catch(() => {});
      await load();
      inFlight.current = false;
      if (mounted.current) setBusy("");
    }
  }

  function submit(event) {
    event.preventDefault();
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Wybierz plik PDF.");
      return;
    }
    const form = new FormData();
    form.append("file", file);
    if (title.trim()) form.append("title", title.trim());
    void run("upload", async () => {
      const result = await api("/documents/", { method: "POST", form });
      if (result.status === "failed") throw new Error(result.failure_reason || "Indeksowanie nie powiodło się.");
      setFile(null);
      setTitle("");
      if (inputRef.current) inputRef.current.value = "";
    }, "Dokument został przesłany.");
  }

  return (
    <section className="upload" aria-labelledby="documents-heading">
      <div className="documents-heading">
        <h2 id="documents-heading">Dokumenty</h2>
        <button type="button" onClick={load} disabled={!!busy}>Odśwież listę</button>
      </div>
      <form onSubmit={submit}>
        <label>Tytuł (opcjonalnie)
          <input value={title} maxLength={255} onChange={event => setTitle(event.target.value)} disabled={!!busy} />
        </label>
        <label>Plik PDF
          <input ref={inputRef} type="file" accept=".pdf,application/pdf" disabled={!!busy}
            onChange={event => setFile(event.target.files[0] || null)} />
        </label>
        <button disabled={!!busy || !file}>{busy === "upload" ? "Przesyłanie…" : "Wgraj PDF"}</button>
      </form>
      {message && <p role="status">{message}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {listError && <p className="error" role="alert">{listError}</p>}
      {!loaded && <p role="status">Wczytywanie dokumentów…</p>}
      {loaded && !docs.length && !listError && <p className="muted">Brak dokumentów. Wgraj pierwszy plik PDF.</p>}
      <ul className="document-list">
        {docs.map(doc => {
          const date = new Date(doc.created_at);
          return (
            <li className="document-row" key={doc.id}>
              <div>
                <h3>{doc.title}</h3>
                <span className={`document-status status-${doc.status}`}>{LABEL[doc.status] || doc.status}</span>
                {!Number.isNaN(date.getTime()) && <time dateTime={doc.created_at}>{dateFormat.format(date)}</time>}
                {doc.status === "ready" && <p className="muted">{doc.page_count} str. · {doc.chunk_count} fragmentów</p>}
                {doc.failure_reason && <p className="error">{doc.failure_reason}</p>}
              </div>
              <div className="document-actions">
                <button type="button" disabled={!!busy || isProcessing(doc)}
                  onClick={() => run(doc.id, async () => {
                    const result = await api(`/documents/${doc.id}/reindex/`, { method: "POST" });
                    if (result.status === "failed") throw new Error(result.failure_reason || "Indeksowanie nie powiodło się.");
                  }, "Uruchomiono ponowną indeksację.")}>
                  {busy === doc.id ? "Proszę czekać…" : "Indeksuj ponownie"}
                </button>
                <button type="button" className="danger" disabled={!!busy || isProcessing(doc)}
                  onClick={() => { setDeleting(doc); setError(""); }}>Usuń</button>
              </div>
              {deleting?.id === doc.id && (
                <div className="delete-confirmation" role="group" aria-label="Potwierdzenie usunięcia">
                  <p>Usunąć dokument „{doc.title}” z korpusu? Tej operacji nie można cofnąć.</p>
                  <button type="button" className="danger" disabled={!!busy}
                    onClick={() => run(doc.id, () => api(`/documents/${doc.id}/`, { method: "DELETE" }), "Dokument został usunięty.")}>Potwierdź usunięcie</button>
                  <button type="button" disabled={!!busy} onClick={() => setDeleting(null)}>Anuluj</button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
