from django.contrib import admin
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

from .access import facility_of
from .authentication import ExpiringTokenAuthentication, expires_at, is_expired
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


def login_reply(user):
    token, _ = Token.objects.get_or_create(user=user)
    if is_expired(token):
        token.delete()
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
    }
    return LoginResponse(reply).data


class PasswordLogin(AuthTokenSerializer):
    """`username` can also be the person's phone number."""

    def validate(self, attrs):
        number = standard_phone(attrs.get("username") or "")
        owner = User.objects.filter(telephone=number).first() if number else None
        return super().validate({**attrs, "username": owner.username} if owner else attrs)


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
        return Response(login_reply(serializer.validated_data["user"]))


class LogoutView(APIView):
    """Cancel the user's token on every device."""

    authentication_classes = [ExpiringTokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=204)


def admin_login(request):
    """The admin site's login page, with the same limit on attempts as the API."""
    if request.method == "POST" and not ScopedRateThrottle().allow_request(request, LoginView):
        return HttpResponse("Too many login attempts. Wait a minute and try again.", status=429)
    return admin.site.login(request)
