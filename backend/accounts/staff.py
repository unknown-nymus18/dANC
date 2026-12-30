"""Staff accounts. Someone in charge adds a person with one form. That person chooses a password with a texted code.

The facility decides which patients someone sees. So whoever is in charge only reaches the staff of their own facility,
and only an administrator can move a person to another one.
"""

from functools import partial

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from antenatal.api.serializers import RecordSerializer
from antenatal.models import HealthWorker

from . import devices, sms
from .access import facility_of
from .mother_login import CodeLogin, CodeRequest, MessageReply, SmsUnavailable, TelephoneField
from .models import StaffCode, User
from .roles import HEALTH_WORKER, IN_CHARGE, role
from .views import LoginResponse, account_of, login_reply, password_count

NUMBER_TAKEN = "Someone else on the staff already logs in with this number."


def end_logins(user):
    Token.objects.filter(user=user).delete()
    StaffCode.objects.filter(user=user).delete()


# ---- the staff list, for whoever is in charge


class ManagesStaff(IsAuthenticated):
    message = "Only whoever is in charge of a facility can manage its staff."

    def has_permission(self, request, view):
        if not super().has_permission(request, view) or not request.user.has_perm("accounts.manage_staff"):
            return False
        return request.user.is_superuser or facility_of(request.user) is not None


class StaffSerializer(RecordSerializer):
    """A health worker together with their login."""

    telephone = TelephoneField(max_length=30, label="Phone number", help_text="They log in with it, so it must be their own")
    in_charge = serializers.BooleanField(required=False, label="In charge", help_text="May add and remove staff")
    login = serializers.SerializerMethodField(help_text="none, waiting (has not chosen a password yet), active or removed")

    class Meta:
        model = HealthWorker
        fields = ["id", "full_name", "telephone", "cadre", "facility", "in_charge", "login"]
        extra_kwargs = {"cadre": {"label": "Job"}}

    def get_fields(self):
        fields = super().get_fields()
        if self._facility_is_fixed():
            fields["facility"].read_only, fields["facility"].required = True, False
        return fields

    def _facility_is_fixed(self):
        user = getattr(self.context.get("request"), "user", None)
        return not getattr(user, "is_superuser", False)

    def get_login(self, worker) -> str:
        user = getattr(worker, "user", None)
        if user is None:
            return "none"
        if not user.is_active:
            return "removed"
        return "active" if user.has_usable_password() else "waiting"

    def to_representation(self, worker):
        user = getattr(worker, "user", None)
        worker.in_charge = bool(user) and (user.is_superuser or any(g.name == IN_CHARGE for g in user.groups.all()))
        return super().to_representation(worker)

    def validate_telephone(self, number):
        user = getattr(self.instance, "user", None)
        if user and number != self.instance.telephone and not self.context["request"].user.is_superuser:
            # Whoever holds the number can choose a new password, and so becomes this person
            raise serializers.ValidationError("Only an administrator can change someone's phone number.")
        others = User.objects.filter(telephone=number)
        if self.instance is not None:
            others = others.exclude(health_worker=self.instance)
        if others.exists():
            raise serializers.ValidationError(NUMBER_TAKEN)
        return number

    def validate(self, attrs):
        in_charge = attrs.pop("in_charge", None)
        if self.instance is None and self._facility_is_fixed():
            attrs["facility"] = self.context["request"].user.health_worker.facility
        facility = attrs.get("facility", self.instance and self.instance.facility)
        user = getattr(self.instance, "user", None)
        if facility is None and not (user and user.is_superuser):
            raise serializers.ValidationError({"facility": "Choose a facility. They see the patients of this facility."})
        super().validate(attrs)
        if in_charge is not None:
            attrs["in_charge"] = in_charge
        return attrs

    def create(self, data):
        return self._save(HealthWorker(), data)

    def update(self, worker, data):
        return self._save(worker, data)

    def _save(self, worker, data):
        in_charge = data.pop("in_charge", None)
        moved = worker.pk and "facility" in data and data["facility"] != worker.facility
        for name, value in data.items():
            setattr(worker, name, value)
        worker.save()
        user = getattr(worker, "user", None)
        if user is None:
            user = User(username=f"staff-{worker.pk}", health_worker=worker)
            user.set_unusable_password()
        if user.is_active and "telephone" in data and user.telephone != worker.telephone:
            user.telephone = worker.telephone
            if user.pk:
                StaffCode.objects.filter(user=user).delete()
        user.first_name = worker.full_name[:150]
        user.save()
        if not user.is_superuser:
            if moved:
                Token.objects.filter(user=user).delete()  # the website still has the old facility in this login
            user.groups.add(role(HEALTH_WORKER))
            if in_charge is not None:
                (user.groups.add if in_charge else user.groups.remove)(role(IN_CHARGE))
        return worker


class StaffViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """The staff of your facility, or everyone for an administrator. Adding someone also makes their login. Their records stay when they leave."""

    queryset = HealthWorker.objects.select_related("user").prefetch_related("user__groups").order_by("full_name", "pk")
    serializer_class = StaffSerializer
    permission_classes = [ManagesStaff]
    filterset_fields = ["facility", "cadre"]
    search_fields = ["full_name", "telephone"]

    def get_queryset(self):
        people = super().get_queryset()
        if self.request.user.is_superuser:
            return people
        facility = facility_of(self.request.user)
        return people.filter(facility=facility) if facility else people.none()

    def _save(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as error:  # someone else saved the same number in between
            raise ValidationError({"telephone": NUMBER_TAKEN}) from error
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)

    perform_create = _save

    def perform_update(self, serializer):
        user = self._user(serializer.instance, required=False)
        if user == self.request.user and not user.is_superuser and serializer.validated_data.get("in_charge") is False:
            raise ValidationError({"in_charge": "You cannot take this away from yourself."})
        self._save(serializer)

    def _user(self, worker, required=True):
        user = getattr(worker, "user", None)
        if user is None and required:
            raise ValidationError("This person has no login yet.")
        if user and user.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Only an administrator can change an administrator.")
        return user

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=["post"], url_path="remove-access")
    def remove_access(self, request, pk=None):
        """End their login at once. What they wrote stays."""
        user = self._user(self.get_object())
        if user == request.user:
            raise ValidationError("You cannot remove your own access.")
        with transaction.atomic():
            user.is_active = False
            user.telephone = None  # free for whoever gets this number next
            user.set_unusable_password()
            user.save()
            end_logins(user)
        return self.retrieve(request)

    @extend_schema(request=None, responses=StaffSerializer)
    @action(detail=True, methods=["post"], url_path="give-access")
    def give_access(self, request, pk=None):
        """Let someone in again. They choose a new password with a texted code."""
        worker = self.get_object()
        user = self._user(worker)
        if user.is_active:
            return self.retrieve(request)
        serializer = self.get_serializer(worker, data={"telephone": worker.telephone}, partial=True)
        serializer.is_valid(raise_exception=True)
        user.is_active = True
        self._save(serializer)
        return self.retrieve(request)


# ---- choosing a password, the first time or when it is forgotten


class NewPassword(CodeLogin):
    password = serializers.CharField(trim_whitespace=False, max_length=128)


def staff_with(telephone):
    """Administrators are left out: a phone alone must never open their login."""
    return User.objects.filter(telephone=telephone, is_active=True, is_superuser=False, health_worker__isnull=False)


class StaffCodeView(APIView):
    """Text a code to someone on the staff. The reply is the same when the number is unknown."""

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
        user = staff_with(telephone).first()
        account = account_of(user) if user else f"no-staff-{telephone}"
        devices.limit_codes(request, self, devices.count_for(account, serializer.validated_data.get("device")))
        code = StaffCode.new_for(telephone, user=user) if user else None
        if code:
            transaction.on_commit(partial(sms.send_in_background, telephone, code))
        return Response({"detail": "If this number is on the staff list, a code is on its way. Wait a minute before you ask again."}, status=202)


class SetPasswordView(APIView):
    """Choose a password with the texted code, and log in with it at once."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "code_login"

    @extend_schema(request=NewPassword, responses={200: LoginResponse, 400: MessageReply})
    def post(self, request):
        serializer = NewPassword(data=request.data)
        serializer.is_valid(raise_exception=True)
        telephone, code, password = (serializer.validated_data[name] for name in ("telephone", "code", "password"))
        with transaction.atomic():
            # Locked, so that many guesses at once are still counted one by one
            asked = StaffCode.objects.select_for_update().filter(telephone=telephone).first()
            user = asked and staff_with(telephone).filter(pk=asked.user_id).first()
            if user is None or not asked.accepts(code):
                # Returned and not raised: an exception would undo the count of wrong tries
                return Response({"detail": "This code is wrong or has expired."}, status=400)
            try:
                validate_password(password, user)
            except DjangoValidationError as error:
                return Response({"password": error.messages}, status=400)  # the code can be used again
            request.user = user  # for the audit trail
            user.set_password(password)
            user.save(update_fields=["password"])
            end_logins(user)  # whoever knew the old password is out, and the code works once
            device = serializer.validated_data.get("device")
            for count in {password_count(user.username), password_count(user.username, device)}:
                devices.password_was_right(count)  # not locked out any more
            return Response(login_reply(user, device))
