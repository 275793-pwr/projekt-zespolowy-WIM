"""Test integracyjny historii rozmów przez HTTP (bez zależności od kodu backendu).

Dwie fazy, bo drugą uruchamia się po ponownym wdrożeniu:
  python3 tests/e2e/history_api.py first   # zakłada dane i sprawdza pełny scenariusz
  python3 tests/e2e/history_api.py after   # po redeployu: dane nadal są

Zmienne: E2E_BASE_URL (domyślnie http://localhost:3000), E2E_PASSWORD (domyślnie test1234),
E2E_STUDENT, E2E_ADMIN. Faza `first` wgrywa PDF i zadaje pytania, więc zostawia dane w testowanej instancji.
"""
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = os.environ.get("E2E_BASE_URL", "http://localhost:3000").rstrip("/") + "/api"
PASSWORD = os.environ.get("E2E_PASSWORD", "test1234")
STUDENT = os.environ.get("E2E_STUDENT", "student@example.com")
ADMIN = os.environ.get("E2E_ADMIN", "admin@example.com")
PDF = Path(__file__).resolve().parents[2] / "backend/eval/regulamin_studiow.pdf"
STATE = Path(tempfile.gettempdir()) / "wim-history-e2e.json"


def call(path, token=None, data=None, headers=None):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = "Bearer " + token
    if isinstance(data, dict):
        data = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, headers=headers), timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as error:
        return error.code, None


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        sys.exit(1)


def login(email):
    code, data = call("/auth/login/", data={"email": email, "password": PASSWORD})
    check(f"login {email}", code == 200)
    return data["access"]


def upload_pdf(admin):
    boundary = uuid.uuid4().hex
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="regulamin.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + PDF.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    code, doc = call("/documents/", admin, body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    check("admin uploads PDF (indexing is queued)", code == 201)
    # indeksowanie robi worker w tle: czekamy na koniec (limit 2 minuty)
    for _ in range(60):
        _, docs = call("/documents/", admin)
        status = next((d["status"] for d in docs if d["id"] == doc["id"]), None)
        if status in ("ready", "failed"):
            break
        time.sleep(2)
    check("worker indexes the PDF", status == "ready")


def first_phase(student, admin):
    upload_pdf(admin)

    _, first = call("/ask/", student, {"question": "Ile punktów ECTS można uzyskać za semestr?"})
    call("/ask/", student, {"question": "Jak ugotować żurek?", "conversation_id": first["conversation_id"]})
    _, other = call("/ask/", admin, {"question": "Pytanie administratora o regulamin"})

    _, thread = call(f"/conversations/{first['conversation_id']}/", student)
    messages = thread["messages"]
    check("4 messages in chronological order", [m["role"] for m in messages] == ["user", "assistant"] * 2)
    check("answered, then refused", [m["status"] for m in messages[1::2]] == ["answered", "refused"])
    check("sources are saved with the answer", messages[1]["sources"] == first["sources"] and first["sources"])
    check("refusal has no sources", messages[3]["sources"] == [])
    STATE.write_text(json.dumps({"a": first["conversation_id"], "b": other["conversation_id"], "thread": thread}))


def isolation_checks(student, admin, state):
    for name, token, own, foreign in [
        ("student", student, state["a"], state["b"]),
        ("admin", admin, state["b"], state["a"]),
    ]:
        _, items = call("/conversations/", token)
        ids = [c["id"] for c in items]
        check(f"{name} lists own conversation and not the other account's", own in ids and foreign not in ids)
        check(f"{name} gets 404 for the other account's conversation", call(f"/conversations/{foreign}/", token)[0] == 404)
    check("unknown id gives 404", call(f"/conversations/{uuid.uuid4()}/", student)[0] == 404)
    check("anonymous gets 401", call("/conversations/")[0] == 401)
    _, reread = call(f"/conversations/{state['a']}/", login(STUDENT))
    check("same history after a fresh login", reread == state["thread"])


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("first", "after"):
        sys.exit(__doc__)
    student_token, admin_token = login(STUDENT), login(ADMIN)
    if sys.argv[1] == "first":
        first_phase(student_token, admin_token)
    elif not STATE.exists():
        sys.exit("Brak stanu z fazy `first` (uruchom ją najpierw na tej samej maszynie).")
    isolation_checks(student_token, admin_token, json.loads(STATE.read_text()))
