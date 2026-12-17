"""Weryfikacja tokenu ID z "Logowania przez Google"."""
from django.conf import settings
from google.auth.exceptions import TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token


class GoogleTokenInvalid(Exception):
    """Token jest błędny, wygasł albo wydano go dla innej aplikacji."""


class GoogleUnavailable(Exception):
    """Nie udało się pobrać kluczy Google potrzebnych do sprawdzenia podpisu."""


def verify_google_token(token):
    """Zwraca dane z tokenu (sub, email, email_verified...). Sprawdza podpis, ważność i odbiorcę (Client ID)."""
    try:
        return id_token.verify_oauth2_token(token, google_requests.Request(), settings.GOOGLE_CLIENT_ID)
    except TransportError as error:
        raise GoogleUnavailable(str(error)) from error
    except ValueError as error:
        raise GoogleTokenInvalid(str(error)) from error
