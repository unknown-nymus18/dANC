"""The MCH Record Book as the mother reads it on her phone. She can only read: health workers write in the book.

Every field is named here, so that a new column does not reach her before somebody has decided that it should. HIV is
given as the book writes it: 279 or 280. The dangers are the alerts that staff see, in words for her.
"""

from django.db.models import Prefetch
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import MotherTokenAuthentication

from .. import models, services
from ..mother_dangers import dangers
from ..models.birth import AttendantType, PlaceType
from .serializers import BookingBmiSerializer, CocCardSerializer, EmergencyContactSerializer, ObstetricSummarySerializer

HIV_ITEM = "HIV infection"


class ReadableSerializer(serializers.ModelSerializer):
    """Gives choices as words, because she cannot look them up."""

    def build_standard_field(self, field_name, model_field):
        if model_field.choices:
            return serializers.CharField, {"source": f"get_{field_name}_display", "read_only": True}
        return super().build_standard_field(field_name, model_field)


def name_and_job(worker):
    return worker and f"{worker.full_name} ({worker.get_cadre_display()})"


class WorkerField(serializers.CharField):
    def to_representation(self, worker):
        return name_and_job(worker)


# ---- her pregnancy


class NoteSerializer(ReadableSerializer):
    health_worker = WorkerField(read_only=True)

    class Meta:
        model = models.ProgressNote
        fields = ["id", "note", "health_worker"]


class NutritionSerializer(ReadableSerializer):
    health_worker = WorkerField(read_only=True)

    class Meta:
        model = models.NutritionCounselling
        fields = ["feeding_history", "analysis", "agreed_actions", "remarks", "health_worker"]


class VisitSerializer(ReadableSerializer):
    anc_no = serializers.IntegerField(allow_null=True)
    ipt_dose_no = serializers.IntegerField(allow_null=True)
    gestation_weeks = serializers.IntegerField(allow_null=True)
    facility = serializers.CharField(source="facility.name")
    health_worker = WorkerField(read_only=True)
    progress_notes = NoteSerializer(many=True)
    nutrition = NutritionSerializer(source="nutrition_counselling", default=None)
    counselling = serializers.SerializerMethodField()

    class Meta:
        model = models.AncVisit
        fields = [
            "id", "visit_date", "visit_type", "anc_no", "gestation_weeks", "facility", "health_worker", "weight_kg",
            "bp_systolic", "bp_diastolic", "urine_protein", "urine_sugar", "fundal_height_cm", "presentation",
            "descent_fifths", "fetal_heart_rate", "ifa_days_supplied", "ipt_sp_given", "ipt_dose_no", "dewormer_given",
            "llin_supplied", "complaints_remarks", "next_visit_date", "progress_notes", "nutrition", "counselling",
        ]  # fmt: skip

    def get_counselling(self, visit) -> list[str]:
        return [covered.topic.name for covered in visit.counselling.all()]


class ResultSerializer(ReadableSerializer):
    test = serializers.CharField(source="test.name")
    result = serializers.SerializerMethodField()
    is_abnormal = serializers.BooleanField(allow_null=True)

    class Meta:
        model = models.LabResult
        fields = ["id", "test", "sampled_on", "result", "is_abnormal", "details"]

    def get_result(self, result) -> str | None:
        """Empty while the result is not back yet."""
        if result.option:
            return result.option.option_code.replace("_", " ")
        if result.numeric_value is None:
            return None
        return f"{result.numeric_value.normalize():f} {result.test.unit or ''}".strip()


class ScanSerializer(ReadableSerializer):
    class Meta:
        model = models.UltrasoundScan
        fields = [
            "id", "scanned_on", "placenta_location", "amniotic_fluid", "gestational_age_days", "presentation", "abnormality",
        ]  # fmt: skip


class DoseSerializer(ReadableSerializer):
    class Meta:
        model = models.TdVaccination
        fields = ["dose_no", "given_on", "batch_no"]


class AnswerSerializer(ReadableSerializer):
    category = serializers.CharField(source="item.get_category_display")
    name = serializers.CharField(source="item.name")
    answer = serializers.SerializerMethodField()

    class Meta:
        model = models.ChecklistAnswer
        fields = ["id", "category", "name", "answer", "details"]

    def get_answer(self, answer) -> str:
        if answer.item.name == HIV_ITEM:
            words = ("280", "279")
        elif answer.item.category == "physical_exam":
            words = ("Normal", "Abnormal")
        else:
            words = ("No", "Yes")
        return words[answer.is_flagged]


# ---- births


class BookBabySerializer(ReadableSerializer):
    class Meta:
        model = models.Baby
        fields = [
            "id", "baby_no", "outcome", "outcome_date", "outcome_time", "delivery_mode", "delivery_mode_other",
            "mode_indication", "sex", "birth_weight_kg", "length_cm", "head_circumference_cm", "apgar_1min", "apgar_5min",
            "resuscitated", "resuscitation_type", "congenital_malformation", "malformation_diagnosis",
            "birth_complication", "complication_diagnosis", "breastfed_within_30min", "skin_to_skin", "present_health",
        ]  # fmt: skip


class BookDeliverySerializer(ReadableSerializer):
    place = serializers.SerializerMethodField()
    attendant = serializers.SerializerMethodField()
    gestation_weeks = serializers.IntegerField(allow_null=True)
    babies = BookBabySerializer(many=True)

    class Meta:
        model = models.Delivery
        fields = [
            "place", "attendant", "gestation_weeks", "complications", "labour_duration_minutes", "anaesthesia",
            "blood_loss_ml", "blood_transfusion", "placenta_delivered_at", "placenta_state", "placenta_state_other",
            "placenta_manual_removal", "perineum_state", "babies",
        ]  # fmt: skip

    def get_place(self, delivery) -> str | None:
        if delivery.facility:
            return delivery.facility.name
        return delivery.place_other or (delivery.place_type and PlaceType(delivery.place_type).label)

    def get_attendant(self, delivery) -> str | None:
        kind = delivery.attendant_type and AttendantType(delivery.attendant_type).label
        return name_and_job(delivery.attendant_worker) or ", ".join(filter(None, [delivery.attendant_name, kind])) or None


class EarlierPregnancySerializer(serializers.ModelSerializer):
    delivery = BookDeliverySerializer(default=None)

    class Meta:
        model = models.Pregnancy
        fields = ["id", "pregnancy_no", "pregnancy_problems", "delivery"]


class BookHistorySerializer(serializers.Serializer):
    totals = ObstetricSummarySerializer()
    previous_pregnancies = EarlierPregnancySerializer(many=True)


# ---- the book


class BookSerializer(ReadableSerializer):
    """One book for one pregnancy."""

    id = serializers.IntegerField(source="pk")
    pregnancy_no = serializers.IntegerField(source="pregnancy.pregnancy_no")
    pregnancy_problems = serializers.CharField(source="pregnancy.pregnancy_problems", allow_null=True)
    facility = serializers.CharField(source="facility.name")
    primary_health_worker = WorkerField(read_only=True)
    edd = serializers.DateField(allow_null=True)
    next_visit_date = serializers.SerializerMethodField()
    booking_bmi = serializers.SerializerMethodField()
    coc_card = serializers.SerializerMethodField()
    history = serializers.SerializerMethodField()
    visits = VisitSerializer(many=True)
    lab_results = ResultSerializer(source="labresults", many=True)
    scans = ScanSerializer(source="ultrasoundscans", many=True)
    td_vaccinations = DoseSerializer(source="pregnancy.td_vaccinations", many=True)
    checklist = AnswerSerializer(source="checklistanswers", many=True)
    delivery = BookDeliverySerializer(source="pregnancy.delivery", default=None)

    class Meta:
        model = models.AntenatalRegistration
        fields = [
            "id", "pregnancy_no", "pregnancy_problems", "facility", "register_serial_no", "facility_registration_no",
            "book_issued_on", "primary_health_worker", "lmp_date", "edd", "height_cm", "prior_contraception",
            "last_child_breastfed", "last_child_exclusive_bf", "exclusive_bf_months", "exclusive_bf_short_reason",
            "total_bf_months", "next_visit_date", "booking_bmi", "coc_card", "history", "visits", "lab_results", "scans",
            "td_vaccinations", "checklist", "delivery",
        ]  # fmt: skip

    @extend_schema(responses=serializers.DateField(allow_null=True))
    def get_next_visit_date(self, book) -> str | None:
        """The date given at her last visit. Empty once the pregnancy has ended."""
        delivery = getattr(book.pregnancy, "delivery", None)
        visits = list(book.visits.all())
        if not visits or (delivery and delivery.babies.all()):
            return None
        return max(visits, key=lambda visit: visit.visit_date).next_visit_date

    def get_booking_bmi(self, book) -> BookingBmiSerializer(allow_null=True):
        bmi = services.booking_bmi(book)
        return bmi and BookingBmiSerializer(bmi).data

    def get_coc_card(self, book) -> CocCardSerializer:
        return CocCardSerializer(services.coc_card(book)).data

    def get_history(self, book) -> BookHistorySerializer:
        return BookHistorySerializer(services.obstetric_history(book.pregnancy)).data


class DangerSerializer(serializers.Serializer):
    level = serializers.ChoiceField(["danger", "watch"])
    group = serializers.ChoiceField(["now", "history"], help_text="This pregnancy, or her history")
    title = serializers.CharField()
    value = serializers.CharField(allow_blank=True)
    unit = serializers.CharField(allow_blank=True)
    text = serializers.CharField(allow_blank=True)
    date = serializers.DateField(allow_null=True)
    pregnancy_no = serializers.IntegerField(allow_null=True)
    pregnancy = serializers.IntegerField(allow_null=True)
    section = serializers.CharField(help_text="Where it is written: the path of the record, or summary or history")
    record = serializers.IntegerField(allow_null=True)
    field = serializers.CharField(allow_null=True)


class BookSpouseSerializer(ReadableSerializer):
    class Meta:
        model = models.Spouse
        fields = ["full_name", "age", "telephone", "house_address", "landmark", "education_level", "occupation"]


class MotherBookSerializer(ReadableSerializer):
    emergency_contact = EmergencyContactSerializer()
    spouse = serializers.SerializerMethodField()
    dangers = serializers.SerializerMethodField()
    books = serializers.SerializerMethodField()

    class Meta:
        model = models.Mother
        fields = [
            "full_name", "age", "date_of_birth", "dob_is_estimated", "telephone", "nhis_no", "marital_status",
            "education_level", "occupation", "house_address", "landmark", "sub_district", "district", "region",
            "emergency_contact", "emergency_transport_name", "emergency_transport_phone", "spouse", "dangers", "books",
        ]  # fmt: skip

    def get_spouse(self, mother) -> BookSpouseSerializer(allow_null=True):
        spouse = next((s for s in mother.spouses.all() if s.is_current), None)
        return spouse and BookSpouseSerializer(spouse).data

    def get_dangers(self, mother) -> DangerSerializer(many=True):
        return DangerSerializer(dangers(mother), many=True).data

    def get_books(self, mother) -> BookSerializer(many=True):
        notes = models.ProgressNote.objects.filter(staff_only=False).select_related("health_worker")
        visits = (
            models.AncVisit.objects.with_numbers()
            .select_related("facility", "health_worker", "nutrition_counselling__health_worker")
            .prefetch_related(Prefetch("progress_notes", notes), "counselling__topic")
            .order_by("visit_date")
        )
        books = (
            models.AntenatalRegistration.objects.filter(pregnancy__mother=mother)
            .select_related(
                "facility",
                "primary_health_worker",
                "pregnancy__mother",
                "pregnancy__delivery__facility",
                "pregnancy__delivery__attendant_worker",
            )
            .prefetch_related(
                Prefetch("visits", visits),
                Prefetch("labresults", models.LabResult.objects.select_related("test", "option")),
                "ultrasoundscans",
                Prefetch("checklistanswers", models.ChecklistAnswer.objects.select_related("item").order_by("item")),
                "pregnancy__delivery__babies",
                "pregnancy__td_vaccinations",
            )
            .order_by("-pregnancy__pregnancy_no")
        )
        return BookSerializer(books, many=True).data


class MotherBookView(APIView):
    """Everything in the book of the mother who is logged in, the latest pregnancy first. Reading only.

    Whose book it is comes from the login alone, so there is no way to ask for another mother's.
    """

    authentication_classes = [MotherTokenAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=MotherBookSerializer)
    def get(self, request):
        # Not kept by the browser, because a phone is often shared
        return Response(MotherBookSerializer(request.user.mother).data, headers={"Cache-Control": "no-store"})
