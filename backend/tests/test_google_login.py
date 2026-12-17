import pytest
from rest_framework.test import APIClient

from accounts import google
from accounts.models import OAuthAccount, Role, User

URL = "/api/auth/google/"


def claims(email="ala@student.pwr.edu.pl", sub="g-123", verified=True):
    return {"sub": sub, "email": email, "email_verified": verified}


@pytest.fixture(autouse=True)
def configured(settings):
    settings.GOOGLE_CLIENT_ID = "test-client-id.apps.googleusercontent.com"
    settings.GOOGLE_ALLOWED_DOMAINS = []


@pytest.fixture
def google_returns(monkeypatch):
    """Podstawia odpowiedź Google zamiast prawdziwej weryfikacji tokenu (bez sieci)."""

    def set_result(result):
        def fake(token):
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(google, "verify_google_token", fake)

    return set_result


def login(token="token"):
    return APIClient().post(URL, {"credential": token}, format="json")


def test_new_google_user_is_created_as_student_and_gets_working_tokens(db, google_returns):
    google_returns(claims())

    response = login()

    assert response.status_code == 200
    data = response.json()
    assert data["role"] == Role.STUDENT and data["access"] and data["refresh"]
    user = User.objects.get(email="ala@student.pwr.edu.pl")
    assert not user.has_usable_password()
    assert OAuthAccount.objects.filter(user=user, provider="google", provider_user_id="g-123").exists()
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
    assert api.get("/api/me/").json()["email"] == "ala@student.pwr.edu.pl"


def test_existing_password_account_is_linked_not_duplicated(db, google_returns):
    admin = User.objects.create_user("ala@student.pwr.edu.pl", "pw123456", role=Role.CORPUS_ADMIN)
    google_returns(claims())

    response = login()

    assert response.status_code == 200 and response.json()["role"] == Role.CORPUS_ADMIN
    assert User.objects.count() == 1
    assert admin.oauth_accounts.count() == 1
    assert admin.check_password("pw123456")  # logowanie hasłem nadal działa


def test_repeated_login_reuses_user_and_account(db, google_returns):
    google_returns(claims())
    login()
    login()

    assert User.objects.count() == 1 and OAuthAccount.objects.count() == 1


def test_returning_user_with_changed_email_is_found_by_google_id(db, google_returns):
    google_returns(claims(email="stary@example.com"))
    login()
    google_returns(claims(email="nowy@example.com"))  # ten sam sub
    login()

    assert User.objects.count() == 1 and User.objects.get().email == "stary@example.com"


def test_invalid_token_is_401(db, google_returns):
    google_returns(google.GoogleTokenInvalid("zły podpis"))
    assert login().status_code == 401
    assert User.objects.count() == 0


def test_unverified_email_is_rejected(db, google_returns):
    google_returns(claims(verified=False))
    assert login().status_code == 401
    assert User.objects.count() == 0


def test_google_unreachable_is_503(db, google_returns):
    google_returns(google.GoogleUnavailable("brak sieci"))
    assert login().status_code == 503


def test_missing_credential_is_400(db):
    assert APIClient().post(URL, {}, format="json").status_code == 400


def test_endpoint_is_disabled_without_client_id(db, settings):
    settings.GOOGLE_CLIENT_ID = ""
    assert login().status_code == 503


def test_domain_restriction(db, google_returns, settings):
    settings.GOOGLE_ALLOWED_DOMAINS = ["pwr.edu.pl", "student.pwr.edu.pl"]

    google_returns(claims(email="ala@gmail.com"))
    assert login().status_code == 403
    assert User.objects.count() == 0

    google_returns(claims(email="Ala@Student.PWR.edu.pl"))
    assert login().status_code == 200


def test_inactive_user_is_rejected(db, google_returns):
    User.objects.create_user("ala@student.pwr.edu.pl", "pw123456", is_active=False)
    google_returns(claims())
    assert login().status_code == 403
