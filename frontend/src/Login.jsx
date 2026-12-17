import React, { useRef, useState } from "react";
import GoogleLogin from "./GoogleLogin.jsx";
import { api } from "./api.js";

export default function Login({ onLogin }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const pending = useRef(false);

  async function login(path, json) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      onLogin(await api(path, { method: "POST", json }));
    } catch (err) {
      setError(path === "/auth/login/" && err.status === 401 ? "Nieprawidłowy e-mail lub hasło." : err.message);
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function submit(event) {
    event.preventDefault();
    login("/auth/login/", { email, password });
  }

  return (
    <form className="login" onSubmit={submit}>
      <h1>Zaloguj się</h1>
      <input type="email" placeholder="E-mail" value={email} onChange={(e) => setEmail(e.target.value)} required />
      <input type="password" placeholder="Hasło" value={password} onChange={(e) => setPassword(e.target.value)} required />
      {error && <p className="error" role="alert">{error}</p>}
      <button disabled={busy}>{busy ? "Logowanie…" : "Zaloguj"}</button>
      <GoogleLogin busy={busy} onCredential={credential => login("/auth/google/", { credential })} />
    </form>
  );
}
