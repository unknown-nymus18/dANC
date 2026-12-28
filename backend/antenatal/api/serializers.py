from copy import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .. import models, services
from ..phones import standard_phone


class RecordSerializer(serializers.ModelSerializer):
    """Runs the model's own rules, so the API, the admin site and the database agree."""

    # The link to the mother or pregnancy the record belongs to. Moving a record to someone else mixes up two
    # patients, so it is refused here. An administrator can correct a mistake in the admin site.
    belongs_to = None

    def validate(self, attrs):
        Model = self.Meta.model
        if self.instance is not None:
            for name in {Model._meta.pk.name, self.belongs_to} & set(attrs):
                if attrs[name] != getattr(self.instance, name):
                    raise serializers.ValidationError({name: "This cannot be changed after the record is created."})
        record = copy(self.instance) if self.instance is not None else Model()
        for name, value in attrs.items():
            setattr(record, name, value)
        record.blank_text_to_null()
        try:
            record.clean()
            record.validate_constraints()
        except DjangoValidationError as error:
            raise serializers.ValidationError(serializers.as_serializer_error(error)) from error
        return attrs


class SignedSerializer(RecordSerializer):
    """For records that name the health worker who made them. People sign only as themselves.

    Whoever may edit the staff list may name any health worker, for example to copy in an old paper book.
    """

    def validate(self, attrs):
        user = self.context["request"].user
        own = user.health_worker
        given = attrs.get("health_worker")
        signed = self.instance.health_worker if self.instance is not None else own
        if given and given != signed and not user.has_perm("antenatal.change_healthworker"):
            raise serializers.ValidationError({"health_worker": "You can only sign with your own name."})
        if not given and signed is None:
            raise serializers.ValidationError({"health_worker": "Your login is not linked to a health worker."})
        attrs["health_worker"] = given or signed
        return super().validate(attrs)


# ---- places and staff


class HealthFacilitySerializer(RecordSerializer):
    class Meta:
        model = models.HealthFacility
        fields = "__all__"


class HealthWorkerSerializer(RecordSerializer):
    class Meta:
        model = models.HealthWorker
        fields = "__all__"


# ---- people


class EmergencyContactSerializer(serializers.Serializer):
    name = serializers.CharField(allow_null=True)
    phone = serializers.CharField(allow_null=True)


class SpouseSerializer(RecordSerializer):
    belongs_to = "mother"
    age = serializers.ReadOnlyField()

    class Meta:
        model = models.Spouse
        fields = "__all__"


class MotherSerializer(RecordSerializer):
    age = serializers.ReadOnlyField()
    emergency_contact = EmergencyContactSerializer(read_only=True)
    spouses = SpouseSerializer(many=True, read_only=True)

    class Meta:
        model = models.Mother
        fields = "__all__"

    def to_internal_value(self, data):
        # Before the field checks, so that a number in use is reported on the telephone field
        if isinstance(data, dict) and isinstance(data.get("telephone"), str):
            data = data.copy()
            data["telephone"] = standard_phone(data["telephone"])
        return super().to_internal_value(data)


class TdVaccinationSerializer(RecordSerializer):
    belongs_to = "mother"

    class Meta:
        model = models.TdVaccination
        fields = "__all__"


# ---- pregnancy


class PregnancySerializer(RecordSerializer):
    belongs_to = "mother"
    is_registered = serializers.SerializerMethodField()

    class Meta:
        model = models.Pregnancy
        fields = "__all__"

    def get_is_registered(self, pregnancy) -> bool:
        return hasattr(pregnancy, "registration")


class AntenatalRegistrationSerializer(RecordSerializer):
    mother = serializers.PrimaryKeyRelatedField(source="pregnancy.mother", read_only=True)
    edd = serializers.ReadOnlyField()

    class Meta:
        model = models.AntenatalRegistration
        fields = "__all__"


class BookingBmiSerializer(serializers.Serializer):
    anc1_weight_kg = serializers.DecimalField(max_digits=4, decimal_places=1)
    bmi = serializers.DecimalField(max_digits=4, decimal_places=1)
    category = serializers.CharField(allow_null=True)
    desired_weight_min_kg = serializers.DecimalField(max_digits=5, decimal_places=1, allow_null=True)
    desired_weight_max_kg = serializers.DecimalField(max_digits=5, decimal_places=1, allow_null=True)


class ObstetricSummarySerializer(serializers.Serializer):
    pregnancies = serializers.IntegerField()
    births = serializers.IntegerField()
    spontaneous_abortions = serializers.IntegerField()
    induced_abortions = serializers.IntegerField()


class CocCardSerializer(serializers.Serializer):
    anc_visits = serializers.IntegerField()
    anc1_by_12_weeks = serializers.BooleanField()
    ipt_doses = serializers.IntegerField()
    td_doses = serializers.IntegerField()
    hb_tests = serializers.IntegerField()
    hiv_tests = serializers.IntegerField()


class RegistrationSummarySerializer(serializers.Serializer):
    edd = serializers.DateField(allow_null=True)
    booking_bmi = BookingBmiSerializer(allow_null=True)
    obstetric_history = ObstetricSummarySerializer()
    coc_card = CocCardSerializer()


class ChecklistItemSerializer(RecordSerializer):
    class Meta:
        model = models.ChecklistItem
        fields = "__all__"


class ChecklistAnswerSerializer(RecordSerializer):
    belongs_to = "registration"

    class Meta:
        model = models.ChecklistAnswer
        fields = "__all__"


# ---- visits


class AncVisitSerializer(SignedSerializer):
    belongs_to = "registration"
    anc_no = serializers.IntegerField(read_only=True, allow_null=True)
    ipt_dose_no = serializers.IntegerField(read_only=True, allow_null=True)
    gestation_weeks = serializers.ReadOnlyField()
    trimester = serializers.ReadOnlyField()

    class Meta:
        model = models.AncVisit
        fields = "__all__"
        extra_kwargs = {"health_worker": {"required": False}}


class ProgressNoteSerializer(SignedSerializer):
    belongs_to = "visit"

    class Meta:
        model = models.ProgressNote
        fields = "__all__"
        extra_kwargs = {"health_worker": {"required": False}}


class CounsellingTopicSerializer(RecordSerializer):
    trimesters = serializers.SlugRelatedField(slug_field="trimester", many=True, read_only=True)

    class Meta:
        model = models.CounsellingTopic
        fields = "__all__"


class VisitCounsellingSerializer(RecordSerializer):
    belongs_to = "visit"

    class Meta:
        model = models.VisitCounselling
        fields = "__all__"


class HaemoglobinSerializer(serializers.Serializer):
    value = serializers.DecimalField(max_digits=6, decimal_places=2)
    category = serializers.ChoiceField(["normal", "moderate_anaemia", "severe_anaemia"])
    sampled_on = serializers.DateField()


class NutritionCounsellingSerializer(SignedSerializer):
    haemoglobin = serializers.SerializerMethodField()

    class Meta:
        model = models.NutritionCounselling
        fields = "__all__"
        extra_kwargs = {"health_worker": {"required": False}}

    @extend_schema_field(HaemoglobinSerializer(allow_null=True))
    def get_haemoglobin(self, record):
        if record.hb_value is None:
            return None
        hb = {
            "value": record.hb_value,
            "category": services.hb_category(record.hb_value),
            "sampled_on": record.hb_sampled_on,
        }
        return HaemoglobinSerializer(hb).data


# ---- tests and scans


class LabTestOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.LabTestOption
        fields = ["id", "option_code", "is_abnormal"]


class LabTestSerializer(RecordSerializer):
    options = LabTestOptionSerializer(many=True, read_only=True)

    class Meta:
        model = models.LabTest
        fields = "__all__"


class LabResultSerializer(RecordSerializer):
    belongs_to = "registration"
    is_pending = serializers.ReadOnlyField()
    is_abnormal = serializers.ReadOnlyField()

    class Meta:
        model = models.LabResult
        fields = "__all__"


class UltrasoundScanSerializer(RecordSerializer):
    belongs_to = "registration"

    class Meta:
        model = models.UltrasoundScan
        fields = "__all__"


class BmiCategorySerializer(RecordSerializer):
    class Meta:
        model = models.BmiCategory
        fields = "__all__"


# ---- birth


class BabySerializer(RecordSerializer):
    belongs_to = "delivery"

    class Meta:
        model = models.Baby
        fields = "__all__"


class DeliverySerializer(RecordSerializer):
    babies = BabySerializer(many=True, read_only=True)
    number_of_babies = serializers.ReadOnlyField()
    place = serializers.ReadOnlyField()
    attendant = serializers.ReadOnlyField()
    gestation_weeks = serializers.ReadOnlyField()

    class Meta:
        model = models.Delivery
        fields = "__all__"
