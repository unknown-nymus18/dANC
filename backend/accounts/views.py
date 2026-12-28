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

from .authentication import ExpiringTokenAuthentication, expires_at, is_expired


class LoginResponse(serializers.Serializer):
    token = serializers.CharField()
    expires_at = serializers.DateTimeField()
    username = serializers.CharField()
    health_worker = serializers.IntegerField(allow_null=True)


class LoginView(APIView):
    """Swap a username and password for an API token."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=AuthTokenSerializer, responses=LoginResponse)
    def post(self, request):
        serializer = AuthTokenSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)
        if is_expired(token):
            token.delete()
            token = Token.objects.create(user=user)
        reply = {
            "token": token.key,
            "expires_at": expires_at(token),
            "username": user.username,
            "health_worker": user.health_worker_id,
        }
        return Response(LoginResponse(reply).data)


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
