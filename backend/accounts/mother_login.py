"""Login for mothers: a code sent to their phone, and no password. Staff log in through views.py."""

import secrets
from functools import partial

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException, Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle
from rest_framework.views import APIView

from antenatal.models import Mother
from antenatal.phones import is_phone, standard_phone

from . import sms
from .authentication import MotherTokenAuthentication
from .models import LoginCode, MotherToken


class SmsUnavailable(APIException):
    status_code = 503
    default_detail = "Login by text message is not set up on this server."


class NumberThrottle(SimpleRateThrottle):
    """Limits the codes for one number, known or not, from any address."""

    scope = "code_per_number"

    def __init__(self, telephone):
        super().__init__()
        self.telephone = telephone

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.telephone}


class TelephoneField(serializers.CharField):
    def to_internal_value(self, data):
        number = standard_phone(super().to_internal_value(data))
        if not is_phone(number):
            raise serializers.ValidationError("Give a phone number, such as 0200111222.")
        return number


class CodeRequest(serializers.Serializer):
    telephone = TelephoneField()


class CodeLogin(serializers.Serializer):
    telephone = TelephoneField()
    code = serializers.RegexField(r"^[0-9]{6}$", error_messages={"invalid": "The code has 6 digits."})


class MessageReply(serializers.Serializer):
    detail = serializers.CharField()


class MotherProfile(serializers.ModelSerializer):
    class Meta:
        model = Mother
        fields = ["id", "full_name", "telephone"]


class MotherLoginReply(serializers.Serializer):
    token = serializers.CharField()
    expires_at = serializers.DateTimeField()
    mother = MotherProfile()


class RequestCodeView(APIView):
    """Text a login code to a mother. The reply is the same when the number is unknown."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code_request"

    @extend_schema(request=CodeRequest, responses={202: MessageReply})
    def post(self, request):
        if not settings.SMS_BACKEND:
            raise SmsUnavailable()
        serializer = CodeRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        telephone = serializer.validated_data["telephone"]
        throttle = NumberThrottle(telephone)
        if not throttle.allow_request(request, self):
            raise Throttled(throttle.wait())

        mother = Mother.objects.filter(telephone=telephone).first()
        if mother:
            code = f"{secrets.randbelow(1_000_000):06}"
            LoginCode.objects.update_or_create(
                mother=mother,
                defaults={
                    "telephone": telephone,
                    "code_hash": LoginCode.hash(telephone, code),
                    "created": timezone.now(),
                    "wrong_tries": 0,
                },
            )
            transaction.on_commit(partial(sms.send_in_background, telephone, code))
        return Response({"detail": "If this number is registered, a code is on its way."}, status=202)


class CodeLoginView(APIView):
    """Swap a phone number and the code sent to it for a token."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code_login"

    @extend_schema(request=CodeLogin, responses={200: MotherLoginReply, 400: MessageReply})
    def post(self, request):
        serializer = CodeLogin(data=request.data)
        serializer.is_valid(raise_exception=True)
        telephone = serializer.validated_data["telephone"]
        with transaction.atomic():
            # Locked, so that many guesses at once are still counted one by one
            login = LoginCode.objects.select_for_update().filter(mother__telephone=telephone, telephone=telephone).first()
            if login is None or not login.accepts(serializer.validated_data["code"]):
                # Returned and not raised: an exception would undo the count of wrong tries
                return Response({"detail": "This code is wrong or has expired."}, status=400)
            login.delete()  # a code works once
            token, key = MotherToken.make(login.mother)
        reply = {"token": key, "expires_at": token.expires_at, "mother": login.mother}
        return Response(MotherLoginReply(reply).data)


class MotherLogoutView(APIView):
    """Cancel the token on this device."""

    authentication_classes = [MotherTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        request.auth.delete()
        return Response(status=204)


class MotherMeView(APIView):
    """The mother who is logged in."""

    authentication_classes = [MotherTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MotherProfile)
    def get(self, request):
        return Response(MotherProfile(request.user.mother).data)
