from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from . import google
from .models import OAuthAccount, Role, User


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["role"] = self.user.role
        return data


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class MeView(APIView):
    def get(self, request):
        return Response({"email": request.user.email, "role": request.user.role})


def _error(message, code):
    return Response({"detail": message}, status=code)


def _user_for_google_account(claims):
    """Znajduje użytkownika po koncie Google, a gdy go nie ma, łączy z kontem o tym e-mailu albo tworzy studenta."""
    email = claims["email"].lower()
    accounts = OAuthAccount.objects.select_related("user").filter(provider="google", provider_user_id=claims["sub"])
    try:
        with transaction.atomic():
            account = accounts.first()
            if account:
                return account.user
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(email, password=None, role=Role.STUDENT)  # bez hasła: tylko Google
            OAuthAccount.objects.create(user=user, provider="google", provider_user_id=claims["sub"])
            return user
    except IntegrityError:  # równoległe pierwsze logowanie tym samym kontem: drugie żądanie zdążyło zapisać pierwsze
        return accounts.get().user


class GoogleLoginView(APIView):
    """Logowanie kontem Google: frontend wysyła token ID ("credential"), backend go weryfikuje i zwraca JWT."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if not settings.GOOGLE_CLIENT_ID:
            return _error("Logowanie przez Google nie jest skonfigurowane.", status.HTTP_503_SERVICE_UNAVAILABLE)
        credential = request.data.get("credential")
        if not credential or not isinstance(credential, str):
            return _error("Brak tokenu Google (pole credential).", status.HTTP_400_BAD_REQUEST)

        try:
            claims = google.verify_google_token(credential)
        except google.GoogleTokenInvalid:
            return _error("Nieprawidłowy token Google.", status.HTTP_401_UNAUTHORIZED)
        except google.GoogleUnavailable:
            return _error("Nie można teraz sprawdzić tokenu w Google. Spróbuj ponownie.", status.HTTP_503_SERVICE_UNAVAILABLE)

        if not claims.get("email") or not claims.get("email_verified"):
            return _error("Adres e-mail konta Google nie jest zweryfikowany.", status.HTTP_401_UNAUTHORIZED)
        domain = claims["email"].rsplit("@", 1)[-1].lower()
        if settings.GOOGLE_ALLOWED_DOMAINS and domain not in settings.GOOGLE_ALLOWED_DOMAINS:
            return _error("To konto Google nie ma dostępu do aplikacji.", status.HTTP_403_FORBIDDEN)

        user = _user_for_google_account(claims)
        if not user.is_active:
            return _error("Konto jest nieaktywne.", status.HTTP_403_FORBIDDEN)

        refresh = RefreshToken.for_user(user)
        return Response({"refresh": str(refresh), "access": str(refresh.access_token), "role": user.role})
