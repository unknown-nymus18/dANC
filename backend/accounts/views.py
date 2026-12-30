from hashlib import sha256

from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from antenatal.phones import standard_phone

from . import devices
from .access import facility_of
from .authentication import ExpiringTokenAuthentication, expires_at
from .models import User


class LoginResponse(serializers.Serializer):
    token = serializers.CharField()
    expires_at = serializers.DateTimeField()
    username = serializers.CharField()
    name = serializers.CharField()
    health_worker = serializers.IntegerField(allow_null=True)
    facility = serializers.IntegerField(allow_null=True)
    facility_name = serializers.CharField(allow_null=True)
    manages_staff = serializers.BooleanField()
    sees_everyone = serializers.BooleanField(help_text="An administrator, who is not limited to one facility")
    device = serializers.CharField(help_text="Keep it, and send it with the next login or request for a code on this browser")


def account_of(user):
    return f"staff-{user.pk}"


def login_reply(user, device=None):
    """Log someone in. An older login of theirs ends, on whatever computer that was."""
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)  # two logins at once take turns
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
    facility = facility_of(user)
    reply = {
        "token": token.key,
        "expires_at": expires_at(token),
        "username": user.username,
        "name": str(user),
        "health_worker": user.health_worker_id,
        "facility": facility,
        "facility_name": facility and user.health_worker.facility.name,
        "manages_staff": user.has_perm("accounts.manage_staff"),
        "sees_everyone": user.is_superuser,
        "device": devices.remember(account_of(user), device),
    }
    return LoginResponse(reply).data


def password_count(username, device=None):
    """The count of wrong passwords for a username, also when nobody has it: strangers must not see the difference."""
    # Looked up in the database, which decides whether "Boss" and "boss" are the same
    user = User.objects.filter(username=username).first()
    account = account_of(user) if user else f"nobody-{sha256(username.lower().encode()).hexdigest()}"
    return devices.count_for(account, device)


class PasswordLogin(AuthTokenSerializer):
    """`username` can also be the person's phone number."""

    device = devices.DeviceField(write_only=True)

    def validate(self, attrs):
        number = standard_phone(attrs.get("username") or "")
        owner = User.objects.filter(telephone=number).first() if number else None
        if owner:
            attrs = {**attrs, "username": owner.username}
        count = password_count(attrs["username"], attrs.get("device"))
        devices.try_password(count)
        attrs = super().validate(attrs)
        devices.password_was_right(count)
        return attrs


class LoginView(APIView):
    """Swap a phone number (or username) and password for an API token."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=PasswordLogin, responses=LoginResponse)
    def post(self, request):
        serializer = PasswordLogin(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return Response(login_reply(serializer.validated_data["user"], serializer.validated_data.get("device")))


class LogoutView(APIView):
    """Cancel the user's token on every device."""

    authentication_classes = [ExpiringTokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=204)


class AdminLoginForm(AdminAuthenticationForm):
    """Counts wrong passwords together with those of the API."""

    def clean(self):
        username = self.cleaned_data.get("username")
        if not username or not self.cleaned_data.get("password"):
            return super().clean()
        count = password_count(username)
        try:
            devices.try_password(count)
        except devices.TooMany as error:
            raise ValidationError(str(error.detail)) from error
        cleaned = super().clean()
        devices.password_was_right(count)
        return cleaned


def admin_login(request):
    """The admin site's login page, with the same limits on attempts as the API."""
    if request.method == "POST" and not ScopedRateThrottle().allow_request(request, LoginView):
        return HttpResponse("Too many login attempts. Wait a minute and try again.", status=429)
    return admin.site.login(request)
