# Logowanie przez Google

W trybie lokalnym utwórz plik `frontend/.env` z publicznym identyfikatorem klienta WWW:

```dotenv
VITE_GOOGLE_CLIENT_ID=142592573420-8pgpeebhik7koq3897n55evkf1c6kghd.apps.googleusercontent.com
```

Uruchom frontend przez `npm run dev` pod adresem http://localhost:5173.
Backend musi obsługiwać `POST /api/auth/google/` i używać tego samego
`GOOGLE_CLIENT_ID`. Bez identyfikatora frontend pokazuje tylko logowanie hasłem.

W Docker Compose ustaw `GOOGLE_CLIENT_ID` w głównym pliku `.env` i przebuduj
frontend. Domena musi być dozwolona w Google. Lokalny port Compose 3000
wymaga osobnego wpisu w konfiguracji Google. Do klienta nie przekazuj sekretu.

W trybie `VITE_USE_MOCK=true` przycisk loguje testowego studenta bez połączenia
z Google. Test obsługi błędów i sesji uruchom w katalogu frontend poleceniem
`node google-login-smoke.mjs`.
