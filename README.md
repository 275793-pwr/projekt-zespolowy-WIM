# Asystent RAG do dokumentów uczelnianych

Projekt zespołowy „WIM”. Student zadaje pytanie po polsku o dokumenty uczelni (np. Regulamin studiów) i dostaje odpowiedź opartą wyłącznie na wgranych plikach PDF, razem z cytatami (dokument, rozdział, strona, fragment tekstu). Jeśli w dokumentach nie ma odpowiedzi, system odmawia, zamiast zgadywać.

Szczegóły działania: [docs.md](docs.md).

## Technologie

Django + DRF, PostgreSQL, Chroma (baza wektorowa), React (Vite), nginx, OpenRouter (czat i embeddingi).

## Modele

- Embeddingi (obecnie używany): `nvidia/nemotron-3-embed-1b:free`.

  **Uwaga:** model został wycofany 2026-11-23 (HTTP 410). Zamiennik: `nvidia/nemotron-3.5-embed-1b:free`.
- Czat (domyślny): `nvidia/nemotron-3-ultra-550b-a55b:free`.

## Uruchomienie

1. Skopiuj konfigurację i wpisz swój klucz API:
   ```
   cp .env.example .env
   ```
2. Uruchom usługi:
   ```
   docker compose up -d --build
   ```
3. Otwórz aplikację: http://localhost:3000

### Domyślne dane logowania

Tworzone automatycznie przy pierwszym uruchomieniu (gdy baza nie ma jeszcze użytkowników). Ręcznie: `docker compose exec backend python manage.py create_test_users [--password ...]`.

| Rola | E-mail | Hasło |
|---|---|---|
| Student | `student@example.com` | `test1234` |
| Administrator korpusu | `admin@example.com` | `test1234` |

To konta wyłącznie testowe, nie używaj ich na środowisku produkcyjnym.

## Testy

Testy leżą w katalogu `tests/` (poza obrazami Dockera). Uruchamiaj z katalogu głównego repozytorium:

```
# frontend: smoke test historii na danych testowych
node tests/frontend/history-smoke.mjs

# integracyjne: działająca aplikacja, domyślnie http://localhost:3000 (E2E_BASE_URL zmienia adres)
python3 tests/e2e/history_api.py first   # API: dwa konta, własne rozmowy, źródła
python3 tests/e2e/history_ui.py          # przeglądarka: odświeżenie, ponowne logowanie, telefon (Playwright)
python3 tests/e2e/history_api.py after   # po ponownym wdrożeniu: rozmowy nadal są
```

Lokalnie bez klucza API: `docker compose -f docker-compose.yml -f tests/e2e/compose.yml up -d --build` podmienia model na atrapę (`tests/e2e/stub_llm.py`), tak jak w CI.

Workflow `.github/workflows/tests.yml` uruchamia backend (pytest), frontend (smoke test + build) i testy integracyjne (Docker, przeglądarka, ponowne wdrożenie) przy każdym pushu na każdej gałęzi i przy pull requestach. Jest niezależny od `deploy.yml`.

Testy `e2e` zostawiają dane (wgrany PDF, rozmowy) w testowanej instancji. Testy jednostkowe API są w `backend/tests/` (`pytest`).

## Logowanie przez Google

Endpoint `POST /api/auth/google/` przyjmuje token ID z przycisku "Zaloguj przez Google" (pole `credential`), sprawdza go
po stronie serwera i zwraca tę samą parę tokenów JWT co logowanie hasłem (`access`, `refresh`, `role`).

- Konto o tym samym e-mailu jest łączone z kontem Google, a nowy użytkownik dostaje rolę studenta (bez hasła).
- Konfiguracja w `.env`: `GOOGLE_CLIENT_ID` (z Google Cloud Console, typ "Aplikacja internetowa") oraz opcjonalnie
  `GOOGLE_ALLOWED_DOMAINS` (domeny po przecinku; puste = bez ograniczeń). Bez `GOOGLE_CLIENT_ID` endpoint zwraca 503.
- W Google Cloud Console dodaj do dozwolonych źródeł JavaScript adres aplikacji (np. `http://localhost:3000` lokalnie
  i adres serwera). Dopóki aplikacja ma status "Testing", logować mogą się tylko dodani użytkownicy testowi.
- Na serwerze Client ID pochodzi ze zmiennej repozytorium GitHuba `GOOGLE_CLIENT_ID` (workflow `deploy.yml`).

## Role

- **Student** – zadaje pytania.
- **Administrator korpusu** – dodatkowo wgrywa dokumenty PDF.

## Wdrożenie na własnym serwerze

Wymagania na serwerze: Linux, Docker z pluginem `docker compose` (v2.24+), git, curl.

1. Sklonuj repozytorium i przejdź do katalogu:
   ```
   git clone <adres-repo> wim && cd wim
   ```
2. Utwórz `.env` i ustaw **własne** wartości (skrypt odmówi wdrożenia, jeśli zostaną wartości domyślne):
   ```
   cp .env.example .env
   nano .env
   ```
   - `API_KEY` – klucz OpenRouter,
   - `DJANGO_SECRET_KEY` – długi losowy ciąg (np. `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`),
   - `POSTGRES_PASSWORD` – inne niż `zesp`,
   - `DJANGO_ALLOWED_HOSTS` – domena lub IP serwera, np. `wim.example.pl`,
   - `DJANGO_DEBUG=0`.
3. Wdróż:
   ```
   ./deploy/deploy.sh
   ```
   Skrypt robi `git pull`, buduje obrazy, uruchamia usługi (`docker-compose.prod.yml`) i sprawdza, czy aplikacja odpowiada. Aplikacja działa na porcie 80 (zmiana: `HTTP_PORT` w `.env`).
4. Konta testowe tworzą się tylko przy pustej bazie. Na produkcji **zmień hasła** lub usuń konta testowe (`docker compose ... exec backend python manage.py shell`).

Aktualizacja: ponownie `./deploy/deploy.sh`. Dane (baza, Chroma, pliki PDF, kolejka) są w wolumenach Dockera (`pgdata`, `appdata`, `redisdata`) i przetrwają redeploy.

### HTTPS

Aplikacja nie obsługuje TLS sama. Najprościej postawić przed nią reverse proxy z automatycznymi certyfikatami, np. Caddy, który kieruje domenę na `localhost:80`:
```
wim.example.pl {
    reverse_proxy localhost:80
}
```

### Przydatne komendy

```
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f backend
docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f worker   # indeksowanie PDF
```

### Indeksowanie w tle (Celery + Redis)

Wgrany PDF jest indeksowany przez osobny kontener `worker` (Celery), więc żądanie wgrania kończy się od razu, a czat działa w trakcie indeksowania. Dokument ma status `uploaded` (w kolejce), potem `processing` (worker go przejął), na końcu `ready` albo `failed` (z powodem w `failure_reason`; panel odświeża listę co 3 s).

Usługi: `redis` (kolejka, dane w wolumenie `redisdata`), `chroma` (serwer bazy wektorowej: jedyny proces, który dotyka plików Chroma; API i worker łączą się z nim przez HTTP), `worker` (ten sam obraz i kod co `backend`, wspólny wolumen `appdata` z plikami PDF).

- **Logi:** `docker compose logs -f worker`. Każde zadanie loguje start i wynik (`indexing task started/finished: document=<id> status=...`); wyjątki mają pełny traceback.
- **Restart workera w trakcie indeksowania:** po starcie worker sam zwalnia i zleca ponownie dokumenty w statusie `processing`. Indeksowanie jest idempotentne (stare fragmenty i wektory są zastępowane), więc nic się nie dubluje.
- **Redis niedostępny przy wgrywaniu:** dokument dostaje status `failed` z komunikatem, aplikacja działa dalej. Po powrocie Redisa wgraj plik ponownie.
- **Awaria dostawcy embeddingów / skan bez tekstu:** tylko ten dokument kończy jako `failed` z czytelnym powodem; worker i API nie są blokowane.
- Stan workera: `docker compose ps` (healthcheck `celery inspect ping`).
- Uwaga: baza Chroma jest teraz serwerem w kontenerze `chroma`. Istniejące dane w `appdata` są wczytywane bez migracji.
- Lokalnie ze sztucznie wolnym dostawcą (żeby zobaczyć „przetwarzanie”): `STUB_EMBED_DELAY=15 docker compose -f docker-compose.yml -f tests/e2e/compose.yml up -d --build`.

### Automatyczne wdrażanie (self-hosted runner)

Workflow `.github/workflows/deploy.yml` wdraża każdy push na `main` (albo ręcznie: Actions → Deploy → Run workflow). Działa na runnerze zainstalowanym na serwerze. Runner sam łączy się z GitHubem, więc serwer nie potrzebuje publicznego IP ani otwartych portów.

Jednorazowa konfiguracja:

1. **Katalog wdrożeniowy** – nie musisz nic klonować. Workflow sam pobiera kod przez runnera i kopiuje go do katalogu `DEPLOY_PATH` (tworzy go, jeśli nie istnieje). Plik `.env` też generuje workflow (patrz niżej). Nie uruchamiaj ręcznie `deploy.sh` ani `git pull` na serwerze.
2. **Zainstaluj runnera** – w GitHub: Settings → Actions → Runners → New self-hosted runner (Linux). Postępuj zgodnie z podanymi komendami na serwerze (etykiety domyślne wystarczą). Potem zainstaluj go jako usługę:
   ```
   sudo ./svc.sh install && sudo ./svc.sh start
   ```
3. **Uprawnienia do Dockera** – użytkownik, na którym działa runner, musi być w grupie `docker` (`sudo usermod -aG docker <user>`).
4. **Zmienna repo `DEPLOY_PATH`** – w GitHub: Settings → Secrets and variables → Actions → Variables → New repository variable. Wartość to trwały katalog na serwerze, np. `/home/deploy/wim` (nie musi istnieć wcześniej).
5. **Sekrety i zmienne konfiguracyjne** – Settings → Secrets and variables → Actions:
   - Sekrety (Secrets): `API_KEY` (klucz OpenRouter), `EMBEDDING_MODEL` (nazwa modelu embeddingów).

   Przy każdym wdrożeniu workflow generuje `.env` na serwerze. `DJANGO_SECRET_KEY` i `POSTGRES_PASSWORD` są losowane przy pierwszym wdrożeniu i zachowywane w kolejnych – nie zmieniaj ich bez ręcznego działania na bazie. `DJANGO_ALLOWED_HOSTS` jest ustawione na `*` (tymczasowo; do zawężenia przed produkcją).

   **Uwaga:** zmiany w `.env` rób w workflow lub w sekretach GitHuba, bo plik jest nadpisywany przy każdym wdrożeniu.

Wynik każdego wdrożenia widać w zakładce Actions. Runner działa tylko dla tego repo, więc nikt spoza projektu nie uruchomi kodu na serwerze.

**Uwaga:** bez publicznego IP przeglądarki spoza sieci serwera nie wejdą na aplikację. Jeśli potrzebujesz dostępu z zewnątrz, rozwiązaniem bez otwierania portów jest tunel, np. Cloudflare Tunnel albo Tailscale Funnel.
