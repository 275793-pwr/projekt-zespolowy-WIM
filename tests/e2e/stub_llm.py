"""Atrapa dostawcy LLM (API zgodne z OpenAI) dla testów integracyjnych: bez klucza i bez sieci.

Embeddingi: tekst z „żurek” trafia w inny kierunek niż reszta, więc takie pytanie kończy się odmową.
"""
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/embeddings"):
            time.sleep(float(os.environ.get("STUB_EMBED_DELAY", "0")))  # symulacja wolnego dostawcy
            out = {"data": [
                {"index": i, "embedding": [0.0, 1.0] if "żurek" in text else [1.0, 0.0]}
                for i, text in enumerate(body["input"])
            ]}
        else:
            out = {"model": "stub", "choices": [{"message": {"content": "Odpowiedź testowa [1]."}}]}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
