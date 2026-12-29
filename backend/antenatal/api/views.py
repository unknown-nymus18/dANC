from collections import Counter

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.throttling import ScopedRateThrottle

from accounts import access
from accounts.models import AccessEntry

from .. import alerts, models, services
from ..cautions import latest_result
from ..phones import standard_phone, standard_search
from . import serializers


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Other records use this one, so it cannot be deleted."


class RecordViewSet(viewsets.ModelViewSet):
    read_back = False  # True when the reply needs values that the queryset calculates

    def _save(self, serializer):
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as error:  # the rules passed, so someone else saved in between
            raise Conflict("This clashes with a record that was just saved. Reload and try again.") from error
        if self.read_back:
            serializer.instance = self.queryset.all().get(pk=serializer.instance.pk)

    perform_create = perform_update = _save

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as error:
            raise Conflict() from error


class PatientViewSet(RecordViewSet):
    """For records of patients: only of the mothers whom this person can open, and with a log of who saw them."""

    def get_queryset(self):
        return access.visible(super().get_queryset(), self.request.user)

    def get_object(self):
        try:
            record = super().get_object()
        except Http404 as error:  # the same words, whether or not the record exists
            message = "Not found at your facility. If she comes from another one, open her record with her phone or NHIS number."
            raise NotFound(message) from error
        access.log(self.request.user, [record], AccessEntry.How.OPEN)
        return record

    def paginate_queryset(self, queryset):
        page = super().paginate_queryset(queryset)
        access.log(self.request.user, page, AccessEntry.How.LIST)
        return page


class BulkCreateMixin:
    """Lets a POST send either one record or a list. A list is saved in full or not at all."""

    def create(self, request, *args, **kwargs):
        if not isinstance(request.data, list):
            return super().create(request, *args, **kwargs)
        serializer = self.get_serializer(data=request.data, many=True)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as error:
            raise ValidationError("The list has the same entry twice.") from error
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# ---- places and staff


class HealthFacilityViewSet(RecordViewSet):
    queryset = models.HealthFacility.objects.all()
    serializer_class = serializers.HealthFacilitySerializer
    filterset_fields = ["facility_type", "region", "district"]
    search_fields = ["name"]


class HealthWorkerViewSet(RecordViewSet):
    queryset = models.HealthWorker.objects.all()
    serializer_class = serializers.HealthWorkerSerializer
    filterset_fields = ["cadre", "facility"]
    search_fields = ["full_name"]


# ---- people


class MotherSearchFilter(SearchFilter):
    """Finds a phone number however it is typed."""

    def get_search_terms(self, request):
        text = request.query_params.get(self.search_param, "")
        number = standard_search(text)
        return super().get_search_terms(request) if number == text else [number]


class MotherViewSet(PatientViewSet):
    filter_backends = [
        MotherSearchFilter if backend is SearchFilter else backend for backend in api_settings.DEFAULT_FILTER_BACKENDS
    ]
    throttle_scope = None  # only `open` has a limit
    queryset = models.Mother.objects.prefetch_related("spouses")
    serializer_class = serializers.MotherSerializer
    filterset_fields = ["nhis_no", "region", "district"]
    search_fields = [
        "full_name",
        "nhis_no",
        "telephone",
        "pregnancies__registration__register_serial_no",
        "pregnancies__registration__facility_registration_no",
    ]

    @extend_schema(
        request=serializers.OpenMotherSerializer,
        responses={200: serializers.OpenedMotherSerializer, 404: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["post"], throttle_classes=[ScopedRateThrottle], throttle_scope="open_record")
    def open(self, request):
        """Open the record of a mother from another facility for a day, with her exact number and a reason."""
        if access.facility_of(request.user) is None and not request.user.is_superuser:
            raise PermissionDenied("Your login has no facility yet. Ask an administrator to add it.")
        serializer = serializers.OpenMotherSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        number, reason = serializer.validated_data["number"], serializer.validated_data["reason"]
        mother = (
            models.Mother.objects.filter(telephone=standard_phone(number)).first()
            or models.Mother.objects.filter(nhis_no__iexact=number).first()
        )
        if mother is None:
            raise NotFound("No mother has this exact phone or NHIS number.")
        entry = AccessEntry.objects.create(user=request.user, mother=mother, how=AccessEntry.How.REASON, reason=reason)
        reply = {"id": mother.pk, "full_name": mother.full_name, "open_until": entry.at + access.OPEN_FOR}
        return Response(serializers.OpenedMotherSerializer(reply).data)

    @extend_schema(responses=serializers.MotherAlertsSerializer)
    @action(detail=True)
    def alerts(self, request, pk=None):
        """Danger signs in this pregnancy and risks in her history, the most serious first."""
        read = ["pregnancy", "antenatalregistration", "ancvisit", "labresult", "ultrasoundscan", "checklistanswer"]
        if not request.user.has_perms([f"antenatal.view_{name}" for name in [*read, "delivery", "baby"]]):
            self.permission_denied(request)
        return Response(serializers.MotherAlertsSerializer(alerts.mother_alerts(self.get_object())).data)


class SpouseViewSet(PatientViewSet):
    queryset = models.Spouse.objects.all()
    serializer_class = serializers.SpouseSerializer
    filterset_fields = ["mother", "is_current"]


class TdVaccinationViewSet(PatientViewSet):
    queryset = models.TdVaccination.objects.all()
    serializer_class = serializers.TdVaccinationSerializer
    filterset_fields = ["pregnancy", "pregnancy__mother"]


# ---- pregnancy


class PregnancyViewSet(PatientViewSet):
    queryset = models.Pregnancy.objects.select_related("registration")
    serializer_class = serializers.PregnancySerializer
    filterset_fields = ["mother"]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "with_records",
                OpenApiTypes.INT,
                description="How many other records to delete with it: the total that the 409 reply gave",
            )
        ]
    )
    def destroy(self, request, *args, **kwargs):
        """Delete a pregnancy. With other records on it, the reply is 409 and lists them, until you confirm how many."""
        with transaction.atomic():
            pregnancy = self.get_object()
            models.Mother.objects.select_for_update().get(pk=pregnancy.mother_id)
            *others, _ = records = services.with_records(pregnancy)
            self._need(request, *{f"delete_{record._meta.model_name}" for record in records})
            if others and request.query_params.get("with_records") != str(len(others)):
                counts = Counter(str(record._meta.verbose_name) for record in others)
                reply = {
                    "detail": "This pregnancy has other records, which would be deleted with it.",
                    "records": counts,
                    "total": len(others),
                }
                return Response(reply, status=status.HTTP_409_CONFLICT)
            for record in records:  # one by one, so that each is written to the audit trail
                record.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(responses=serializers.ObstetricHistorySerializer)
    @action(detail=True)
    def history(self, request, pk=None):
        """The obstetric history of this pregnancy: only the pregnancies before it."""
        self._need(request, "view_pregnancy", "view_delivery", "view_baby")
        return Response(self._history(self.get_object()))

    @extend_schema(
        request=serializers.PreviousPregnancySerializer, responses={201: serializers.ObstetricHistorySerializer}
    )
    @history.mapping.post
    def add_history(self, request, pk=None):
        """Add an earlier pregnancy, or complete one that is in the system. Saved in full or not at all."""
        self._need(request, "add_pregnancy", "change_pregnancy", "add_delivery", "add_baby")
        if "pregnancy" in request.data:
            self._need(request, "change_delivery", "change_baby")
        pregnancy = self.get_object()
        context = {**self.get_serializer_context(), "pregnancy": pregnancy}
        serializer = serializers.PreviousPregnancySerializer(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        self._save(serializer)
        pregnancy.refresh_from_db()  # its number may have moved up
        return Response(self._history(pregnancy), status=status.HTTP_201_CREATED)

    def _need(self, request, *names):
        if not request.user.has_perms([f"antenatal.{name}" for name in names]):
            self.permission_denied(request)

    def _history(self, pregnancy):
        data = services.obstetric_history(pregnancy)
        return serializers.ObstetricHistorySerializer(data, context=self.get_serializer_context()).data


class AntenatalRegistrationViewSet(PatientViewSet):
    queryset = models.AntenatalRegistration.objects.select_related("pregnancy")
    serializer_class = serializers.AntenatalRegistrationSerializer
    filterset_fields = ["pregnancy__mother", "facility", "register_serial_no", "facility_registration_no"]
    search_fields = ["register_serial_no", "facility_registration_no", "pregnancy__mother__full_name"]

    @extend_schema(responses=serializers.RegistrationSummarySerializer)
    @action(detail=True)
    def summary(self, request, pk=None):
        """Due date, BMI at booking, obstetric totals and the CoC card."""
        registration = self.get_object()
        data = {
            "edd": registration.edd,
            "booking_bmi": services.booking_bmi(registration),
            "obstetric_history": services.obstetric_summary(registration.pregnancy),
            "coc_card": services.coc_card(registration),
            "malaria": {
                "g6pd": latest_result(registration.pregnancy.mother_id, "G6PD"),
                "on_co_trimoxazole": registration.on_co_trimoxazole,
            },
        }
        return Response(serializers.RegistrationSummarySerializer(data).data)


class ChecklistItemViewSet(RecordViewSet):
    queryset = models.ChecklistItem.objects.all()
    serializer_class = serializers.ChecklistItemSerializer
    filterset_fields = ["category"]


class ChecklistAnswerViewSet(BulkCreateMixin, PatientViewSet):
    queryset = models.ChecklistAnswer.objects.all()
    serializer_class = serializers.ChecklistAnswerSerializer
    filterset_fields = ["registration", "item__category", "is_flagged"]


# ---- visits


class AncVisitViewSet(PatientViewSet):
    queryset = models.AncVisit.objects.with_numbers().select_related("registration", "health_worker")
    read_back = True
    serializer_class = serializers.AncVisitSerializer
    filterset_fields = {
        "registration": ["exact"],
        "facility": ["exact"],
        "visit_date": ["exact", "gte", "lte"],
        "next_visit_date": ["exact", "gte", "lte"],
    }

    def filter_queryset(self, queryset):
        """A list across mothers holds only your own visits. One mother's list is complete, for the sake of her care."""
        visits = super().filter_queryset(queryset)
        if self.action != "list" or self.request.query_params.get("registration"):
            return visits
        return access.own_visits(visits, self.request.user)


class ProgressNoteViewSet(PatientViewSet):
    queryset = models.ProgressNote.objects.all()
    serializer_class = serializers.ProgressNoteSerializer
    filterset_fields = ["visit", "visit__registration"]


class CounsellingTopicViewSet(RecordViewSet):
    queryset = models.CounsellingTopic.objects.prefetch_related("trimesters")
    serializer_class = serializers.CounsellingTopicSerializer
    filterset_fields = ["trimesters__trimester"]


class VisitCounsellingViewSet(BulkCreateMixin, PatientViewSet):
    queryset = models.VisitCounselling.objects.all()
    serializer_class = serializers.VisitCounsellingSerializer
    filterset_fields = ["visit", "visit__registration", "topic"]


class NutritionCounsellingViewSet(PatientViewSet):
    queryset = services.with_latest_hb(models.NutritionCounselling.objects.all())
    read_back = True
    serializer_class = serializers.NutritionCounsellingSerializer
    filterset_fields = ["visit__registration"]


# ---- tests and scans


class LabTestViewSet(RecordViewSet):
    queryset = models.LabTest.objects.prefetch_related("options")
    serializer_class = serializers.LabTestSerializer
    filterset_fields = ["code"]


class LabResultViewSet(PatientViewSet):
    queryset = models.LabResult.objects.select_related("test", "option")
    serializer_class = serializers.LabResultSerializer
    filterset_fields = ["registration", "test", "test__code"]


class UltrasoundScanViewSet(PatientViewSet):
    queryset = models.UltrasoundScan.objects.all()
    serializer_class = serializers.UltrasoundScanSerializer
    filterset_fields = ["registration"]


class BmiCategoryViewSet(RecordViewSet):
    queryset = models.BmiCategory.objects.all()
    serializer_class = serializers.BmiCategorySerializer


# ---- birth


class DeliveryViewSet(PatientViewSet):
    queryset = models.Delivery.objects.select_related(
        "facility", "attendant_worker", "pregnancy__registration"
    ).prefetch_related("babies")
    serializer_class = serializers.DeliverySerializer
    filterset_fields = ["pregnancy__mother", "facility"]


class BabyViewSet(PatientViewSet):
    queryset = models.Baby.objects.all()
    serializer_class = serializers.BabySerializer
    filterset_fields = ["delivery", "delivery__pregnancy__mother"]
