from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.plumbing import build_bearer_security_scheme_object
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import MotherToken


def expires_at(token):
    return token.created + timedelta(hours=settings.TOKEN_HOURS)


def is_expired(token):
    return expires_at(token) <= timezone.now()


class ExpiringTokenAuthentication(TokenAuthentication):
    """Token login that ends TOKEN_HOURS after the token was made."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if is_expired(token):
            raise AuthenticationFailed("Your login has expired. Log in again.")
        return user, token


class MotherUser:
    """Stands in for request.user when a mother is logged in. She has no permissions on staff pages."""

    is_authenticated = True
    is_anonymous = False
    is_active = True
    is_staff = is_superuser = False

    def __init__(self, mother):
        self.mother = mother
        self.pk = f"mother-{mother.pk}"

    def has_perm(self, perm, obj=None):
        return False

    def has_perms(self, perms, obj=None):
        return False


class MotherTokenAuthentication(TokenAuthentication):
    """`Authorization: Mother <token>`. Staff endpoints do not use this class, so they refuse these tokens."""

    keyword = "Mother"

    def authenticate_credentials(self, key):
        token = MotherToken.objects.select_related("mother").filter(key_hash=MotherToken.hash(key)).first()
        if token is None or token.expires_at <= timezone.now() or token.telephone != token.mother.telephone:
            raise AuthenticationFailed("Your login has expired. Log in again.")
        return MotherUser(token.mother), token


class MotherTokenScheme(OpenApiAuthenticationExtension):
    """Describes the login in the API guide."""

    target_class = MotherTokenAuthentication
    name = "motherToken"

    def get_security_definition(self, auto_schema):
        return build_bearer_security_scheme_object(header_name="Authorization", token_prefix="Mother")
