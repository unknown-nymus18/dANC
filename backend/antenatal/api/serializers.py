from copy import copy
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from accounts import access, audit

from .. import models, services
from ..cautions import cautions
from ..phones import standard_phone


def limit_links(serializer, fields):
    """A record can only be linked to patients whom this person can open. Others are answered as if they do not exist."""
    user = getattr(serializer.context.get("request"), "user", None)
    for field in fields.values():
        if isinstance(field, serializers.PrimaryKeyRelatedField) and not field.read_only:
            field.queryset = access.visible(field.queryset.all(), user)
    return fields


class RecordSerializer(serializers.ModelSerializer):
    """Runs the model's own rules, so the API, the admin site and the database agree.

    When something is unusual but possible, the reply is 400 with a list of `cautions`. Send the record again with that
    list as `confirmed_cautions` and with a `caution_reason`. Both are written to the audit trail.
    """

    # The link to the mother or pregnancy the record belongs to. Moving a record to someone else mixes up two
    # patients, so it is refused here. An administrator can correct a mistake in the admin site.
    belongs_to = None

    def get_fields(self):
        return limit_links(self, super().get_fields())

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
        self._check_cautions(record)
        return attrs

    def _check_cautions(self, record):
        mothers = access.mothers_of(self.context["request"].user)
        found = cautions(record, mothers)
        if found and self.instance is not None:
            before = cautions(self.instance, mothers)  # an edit of something else does not ask again
            found = [text for text in found if text not in before]
        self._confirmed = None
        if not found:
            return
        sent = self.context["request"].data
        sent = sent if hasattr(sent, "get") else {}
        reason, confirmed = str(sent.get("caution_reason") or "").strip()[:500], sent.get("confirmed_cautions")
        if len(reason) < 3 or not isinstance(confirmed, list) or any(text not in confirmed for text in found):
            raise serializers.ValidationError({"cautions": found})
        self._confirmed = {"cautions": [None, found], "reason": [None, reason]}

    def save(self, **kwargs):
        record = super().save(**kwargs)
        if getattr(self, "_confirmed", None):
            audit.write(record, "confirm", self._confirmed)
        return record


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


class OpenMotherSerializer(serializers.Serializer):
    number = serializers.CharField(max_length=50, help_text="Her exact phone or NHIS number")
    reason = serializers.CharField(max_length=500, min_length=5, help_text="Why you need her record. It is kept")


class OpenedMotherSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    full_name = serializers.CharField()
    open_until = serializers.DateTimeField(help_text="Longer when your facility records her registration or a visit")


class MotherSerializer(RecordSerializer):
    age = serializers.ReadOnlyField()
    emergency_contact = EmergencyContactSerializer(read_only=True)
    spouses = SpouseSerializer(many=True, read_only=True)

    class Meta:
        model = models.Mother
        fields = "__all__"
        read_only_fields = ["added_by_facility"]

    def get_fields(self):
        fields = super().get_fields()
        for name in ("telephone", "nhis_no"):
            for validator in fields[name].validators:
                if isinstance(validator, UniqueValidator):
                    validator.message = "Another mother already has this number. If it is her, search for this number instead."
        return fields

    def create(self, data):
        user = self.context["request"].user
        facility = access.facility_of(user)
        if facility is None and not user.is_superuser:
            raise serializers.ValidationError("Your login has no facility yet. Ask an administrator to add it.")
        return super().create({**data, "added_by_facility_id": facility})

    def to_internal_value(self, data):
        # Before the field checks, so that a number in use is reported on the telephone field
        if isinstance(data, dict) and isinstance(data.get("telephone"), str):
            data = data.copy()
            data["telephone"] = standard_phone(data["telephone"])
        return super().to_internal_value(data)


class AlertSerializer(serializers.Serializer):
    level = serializers.ChoiceField(["high", "watch"])
    group = serializers.ChoiceField(["now", "history"], help_text="This pregnancy, or her history")
    title = serializers.CharField()
    value = serializers.CharField(allow_blank=True, help_text="The reading, such as 165/100 or ++")
    unit = serializers.CharField(allow_blank=True)
    detail = serializers.CharField(allow_blank=True)
    date = serializers.DateField(allow_null=True)
    pregnancy = serializers.IntegerField(allow_null=True)
    pregnancy_no = serializers.IntegerField(allow_null=True)
    visit = serializers.IntegerField(allow_null=True)
    section = serializers.CharField(help_text="Where it is written: the path of the record, or summary or history")
    record = serializers.IntegerField(allow_null=True)
    field = serializers.CharField(allow_null=True)


class MotherAlertsSerializer(serializers.Serializer):
    current_pregnancy = serializers.IntegerField(allow_null=True)
    alerts = AlertSerializer(many=True)
    not_checked = serializers.ListField(
        child=serializers.CharField(), help_text="What has not been measured or asked, so no alert can come from it"
    )


class TdVaccinationSerializer(RecordSerializer):
    belongs_to = "pregnancy"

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


class ObstetricCountSerializer(serializers.Serializer):
    births = serializers.IntegerField()
    spontaneous_abortions = serializers.IntegerField()
    induced_abortions = serializers.IntegerField()


class ObstetricSummarySerializer(ObstetricCountSerializer):
    pregnancies = serializers.IntegerField()


class CocCardSerializer(serializers.Serializer):
    anc_visits = serializers.IntegerField()
    anc1_by_12_weeks = serializers.BooleanField()
    ipt_doses = serializers.IntegerField()
    td_doses = serializers.IntegerField()
    hb_tests = serializers.IntegerField()
    hiv_tests = serializers.IntegerField()


class MalariaSerializer(serializers.Serializer):
    g6pd = serializers.CharField(allow_null=True, help_text="Her last result, from any pregnancy")
    on_co_trimoxazole = serializers.BooleanField(allow_null=True)


class RegistrationSummarySerializer(serializers.Serializer):
    edd = serializers.DateField(allow_null=True)
    booking_bmi = BookingBmiSerializer(allow_null=True)
    obstetric_history = ObstetricSummarySerializer()
    coc_card = CocCardSerializer()
    malaria = MalariaSerializer()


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


# ---- a previous pregnancy in one go, like a row of the book's table (guide p.13-14)


class PastDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Delivery
        exclude = ["pregnancy"]


class PastBabySerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Baby
        exclude = ["delivery", "baby_no"]


def save_checked(record, name=None, index=None):
    """Save a record that keeps the model's rules. Errors are filed under the part of the request they are about."""
    record.blank_text_to_null()
    try:
        record.clean()
        record.validate_constraints()
    except DjangoValidationError as error:
        errors = serializers.as_serializer_error(error)
        if index is not None:
            errors = {index: errors}  # as REST framework itself does for lists
        raise serializers.ValidationError({name: errors} if name else errors) from error
    record.save()
    return record


class PreviousPregnancySerializer(serializers.Serializer):
    """Adds an earlier pregnancy, as the mother tells it, to the obstetric history of context["pregnancy"].

    With `pregnancy`, it completes one that is in the system already. Only what is sent changes, and the babies are
    matched in the order of their numbers.
    """

    pregnancy = serializers.PrimaryKeyRelatedField(
        queryset=models.Pregnancy.objects.all(), required=False, help_text="An earlier pregnancy to complete"
    )
    pregnancy_no = serializers.IntegerField(
        min_value=1, max_value=30, required=False, help_text="For one that is not in the system yet"
    )
    pregnancy_problems = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    delivery = PastDeliverySerializer(required=False)
    babies = PastBabySerializer(many=True, allow_empty=False, max_length=10)

    def get_fields(self):
        return limit_links(self, super().get_fields())

    def validate(self, attrs):
        if ("pregnancy" in attrs) == ("pregnancy_no" in attrs):
            raise serializers.ValidationError({"pregnancy_no": "Give either pregnancy_no or pregnancy."})
        return attrs

    def create(self, data):
        mother = models.Mother.objects.select_for_update().get(pk=self.context["pregnancy"].mother_id)
        current = mother.pregnancies.get(pk=self.context["pregnancy"].pk)
        self.check_dates(current, data["babies"])
        if "pregnancy" in data:
            return self.complete(current, data)
        self.make_room(mother, current, data["pregnancy_no"])
        pregnancy = save_checked(
            models.Pregnancy(
                mother=mother,
                pregnancy_no=data["pregnancy_no"],
                pregnancy_problems=data.get("pregnancy_problems"),
            )
        )
        delivery = save_checked(models.Delivery(pregnancy=pregnancy, **data.get("delivery", {})), "delivery")
        for index, baby in enumerate(data["babies"]):
            save_checked(models.Baby(delivery=delivery, baby_no=index + 1, **baby), "babies", index)
        return pregnancy

    def complete(self, current, data):
        past = data["pregnancy"]
        if past.mother_id != current.mother_id or past.pregnancy_no >= current.pregnancy_no:
            raise serializers.ValidationError({"pregnancy": "This is not an earlier pregnancy of the same mother."})

        def update(record, values, *place):
            for name, value in values.items():
                setattr(record, name, value)
            return save_checked(record, *place)

        if "pregnancy_problems" in data:
            update(past, {"pregnancy_problems": data["pregnancy_problems"]})
        delivery = getattr(past, "delivery", None)
        if delivery is None or data.get("delivery"):
            delivery = update(delivery or models.Delivery(pregnancy=past), data.get("delivery", {}), "delivery")
        known = list(delivery.babies.order_by("baby_no"))
        next_no = known[-1].baby_no + 1 if known else 1
        for index, values in enumerate(data["babies"]):
            if index < len(known):
                baby = known[index]
            else:
                baby = models.Baby(delivery=delivery, baby_no=next_no + index - len(known))
            update(baby, values, "babies", index)
        return past

    def check_dates(self, current, babies):
        """An earlier pregnancy ended before this one began."""
        registration = getattr(current, "registration", None)
        if registration is None or registration.edd is None:
            return
        conceived = registration.possible_days()[0] + timedelta(days=14)
        for index, baby in enumerate(babies):
            if baby.get("outcome_date") and baby["outcome_date"] > conceived:
                message = f"This is after pregnancy {current.pregnancy_no} began, so it was not an earlier pregnancy."
                raise serializers.ValidationError({"babies": {index: {"outcome_date": [message]}}})

    def make_room(self, mother, current, number):
        """The current pregnancy moves up, with any after it, when an earlier one turns out to have its number."""
        if number > current.pregnancy_no:
            raise serializers.ValidationError(
                {"pregnancy_no": f"This is the history of pregnancy {current.pregnancy_no}. Give a lower number."}
            )
        taken = {p.pregnancy_no: p for p in mother.pregnancies.select_related("delivery")}
        if number not in taken:
            return
        if number < current.pregnancy_no:
            if hasattr(taken[number], "delivery"):
                raise serializers.ValidationError({"pregnancy_no": f"Pregnancy {number} is already recorded."})
            raise serializers.ValidationError(
                {"pregnancy_no": f"Pregnancy {number} is already in the system, without an outcome. Import it instead."}
            )
        last = number
        while last + 1 in taken:
            last += 1
        for no in range(last, number - 1, -1):  # from the top, so that no two ever share a number
            taken[no].pregnancy_no = no + 1
            taken[no].save()


class HistoryRowSerializer(serializers.ModelSerializer):
    is_registered = serializers.BooleanField(read_only=True)
    delivery = DeliverySerializer(read_only=True, allow_null=True)

    class Meta:
        model = models.Pregnancy
        fields = ["id", "pregnancy_no", "pregnancy_problems", "is_registered", "delivery"]

    def to_representation(self, pregnancy):
        row = {name: getattr(pregnancy, name) for name in ["id", "pregnancy_no", "pregnancy_problems"]}
        delivery = getattr(pregnancy, "delivery", None)
        row["is_registered"] = hasattr(pregnancy, "registration")
        return {**row, "delivery": delivery and DeliverySerializer(delivery, context=self.context).data}


class ObstetricHistorySerializer(serializers.Serializer):
    totals = ObstetricSummarySerializer(help_text="As stored on this pregnancy, or else counted")
    recorded = ObstetricCountSerializer(help_text="Counted from the earlier pregnancies in the system only")
    not_recorded = serializers.ListField(
        child=serializers.IntegerField(), help_text="Earlier pregnancies whose outcome is not recorded"
    )
    previous_pregnancies = HistoryRowSerializer(many=True)
