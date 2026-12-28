from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.settings import api_settings

from .. import models, services
from ..phones import standard_search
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
            serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)

    perform_create = perform_update = _save

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as error:
            raise Conflict() from error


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


class MotherViewSet(RecordViewSet):
    filter_backends = [
        MotherSearchFilter if backend is SearchFilter else backend for backend in api_settings.DEFAULT_FILTER_BACKENDS
    ]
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


class SpouseViewSet(RecordViewSet):
    queryset = models.Spouse.objects.all()
    serializer_class = serializers.SpouseSerializer
    filterset_fields = ["mother", "is_current"]


class TdVaccinationViewSet(RecordViewSet):
    queryset = models.TdVaccination.objects.all()
    serializer_class = serializers.TdVaccinationSerializer
    filterset_fields = ["mother"]


# ---- pregnancy


class PregnancyViewSet(RecordViewSet):
    queryset = models.Pregnancy.objects.select_related("registration")
    serializer_class = serializers.PregnancySerializer
    filterset_fields = ["mother"]


class AntenatalRegistrationViewSet(RecordViewSet):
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
        }
        return Response(serializers.RegistrationSummarySerializer(data).data)


class ChecklistItemViewSet(RecordViewSet):
    queryset = models.ChecklistItem.objects.all()
    serializer_class = serializers.ChecklistItemSerializer
    filterset_fields = ["category"]


class ChecklistAnswerViewSet(BulkCreateMixin, RecordViewSet):
    queryset = models.ChecklistAnswer.objects.all()
    serializer_class = serializers.ChecklistAnswerSerializer
    filterset_fields = ["registration", "item__category", "is_flagged"]


# ---- visits


class AncVisitViewSet(RecordViewSet):
    queryset = models.AncVisit.objects.with_numbers().select_related("registration", "health_worker")
    read_back = True
    serializer_class = serializers.AncVisitSerializer
    filterset_fields = {
        "registration": ["exact"],
        "facility": ["exact"],
        "visit_date": ["exact", "gte", "lte"],
        "next_visit_date": ["exact", "gte", "lte"],
    }


class ProgressNoteViewSet(RecordViewSet):
    queryset = models.ProgressNote.objects.all()
    serializer_class = serializers.ProgressNoteSerializer
    filterset_fields = ["visit", "visit__registration"]


class CounsellingTopicViewSet(RecordViewSet):
    queryset = models.CounsellingTopic.objects.prefetch_related("trimesters")
    serializer_class = serializers.CounsellingTopicSerializer
    filterset_fields = ["trimesters__trimester"]


class VisitCounsellingViewSet(BulkCreateMixin, RecordViewSet):
    queryset = models.VisitCounselling.objects.all()
    serializer_class = serializers.VisitCounsellingSerializer
    filterset_fields = ["visit", "visit__registration", "topic"]


class NutritionCounsellingViewSet(RecordViewSet):
    queryset = services.with_latest_hb(models.NutritionCounselling.objects.all())
    read_back = True
    serializer_class = serializers.NutritionCounsellingSerializer
    filterset_fields = ["visit__registration"]


# ---- tests and scans


class LabTestViewSet(RecordViewSet):
    queryset = models.LabTest.objects.prefetch_related("options")
    serializer_class = serializers.LabTestSerializer
    filterset_fields = ["code"]


class LabResultViewSet(RecordViewSet):
    queryset = models.LabResult.objects.select_related("test", "option")
    serializer_class = serializers.LabResultSerializer
    filterset_fields = ["registration", "test", "test__code"]


class UltrasoundScanViewSet(RecordViewSet):
    queryset = models.UltrasoundScan.objects.all()
    serializer_class = serializers.UltrasoundScanSerializer
    filterset_fields = ["registration"]


class BmiCategoryViewSet(RecordViewSet):
    queryset = models.BmiCategory.objects.all()
    serializer_class = serializers.BmiCategorySerializer


# ---- birth


class DeliveryViewSet(RecordViewSet):
    queryset = models.Delivery.objects.select_related(
        "facility", "attendant_worker", "pregnancy__registration"
    ).prefetch_related("babies")
    serializer_class = serializers.DeliverySerializer
    filterset_fields = ["pregnancy__mother", "facility"]


class BabyViewSet(RecordViewSet):
    queryset = models.Baby.objects.all()
    serializer_class = serializers.BabySerializer
    filterset_fields = ["delivery", "delivery__pregnancy__mother"]
