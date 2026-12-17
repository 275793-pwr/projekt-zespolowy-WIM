import React, { useEffect, useRef, useState } from "react";

const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim();
const mock = import.meta.env.VITE_USE_MOCK === "true";
let sdk;

function loadGoogle() {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);
  if (!sdk) {
    sdk = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.onload = () => resolve(window.google.accounts.id);
      script.onerror = reject;
      document.head.appendChild(script);
    });
  }
  return sdk;
}

export default function GoogleLogin({ busy, onCredential }) {
  const container = useRef(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (mock || !clientId) return;
    const target = container.current;
    let active = true;
    loadGoogle().then(id => {
      if (!active) return;
      id.initialize({
        client_id: clientId,
        callback: ({ credential }) => {
          if (active && credential) onCredential(credential);
        },
      });
      id.renderButton(target, { theme: "outline", size: "large", locale: "pl", width: target.clientWidth });
    }).catch(() => {
      if (active) setFailed(true);
    });
    return () => {
      active = false;
      target.replaceChildren();
    };
  }, []);

  if (!mock && !clientId) return null;
  return (
    <>
      <span className="login-divider">lub</span>
      {mock ? (
        <button type="button" disabled={busy} onClick={() => onCredential("mock")}>
          Zaloguj się przez Google (tryb testowy)
        </button>
      ) : failed ? (
        <span role="alert">Nie udało się wczytać logowania Google. Użyj hasła lub odśwież stronę.</span>
      ) : (
        <div ref={container} inert={busy ? "" : undefined} />
      )}
    </>
  );
}
