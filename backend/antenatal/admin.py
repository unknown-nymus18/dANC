from copy import copy

from django import forms
from django.contrib import admin, messages

from accounts import access, audit
from accounts.models import AccessEntry

from . import models
from .cautions import cautions
from .phones import standard_search


class CautionForm(forms.ModelForm):
    """Asks for a reason when something is unusual but possible, as the website does."""

    caution_reason = forms.CharField(
        label="Reason, if unusual", required=False, max_length=500, help_text="Only needed when a warning asks for it. It is kept"
    )

    def _post_clean(self):
        before = cautions(copy(self.instance)) if self.instance.pk else []
        super()._post_clean()  # puts what was typed on the record, and checks the rules
        self.found = [] if self.errors else [text for text in cautions(self.instance) if text not in before]
        if self.found and len(self.cleaned_data.get("caution_reason", "").strip()) < 3:
            for text in self.found:
                self.add_error(None, text)
            self.add_error("caution_reason", "Correct the record, or write here why this is right and save again.")


class ReadableAdmin(admin.ModelAdmin):
    """Picks related records with a search box, since the drop-downs would list every patient."""

    def get_autocomplete_fields(self, request):
        return [f.name for f in self.model._meta.fields if f.is_relation]

    def get_object(self, request, object_id, from_field=None):
        record = super().get_object(request, object_id, from_field)
        if record is not None:
            access.log(request.user, [record], AccessEntry.How.OPEN)
        return record

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if getattr(form, "found", None):
            reason = form.cleaned_data["caution_reason"].strip()
            audit.write(obj, "confirm", {"cautions": [None, form.found], "reason": [None, reason]})

    def get_readonly_fields(self, request, obj=None):
        """A registration's id is its pregnancy. Changing it would save a second copy, not move the record."""
        fixed = [self.model._meta.pk.name] if obj and self.model._meta.pk.is_relation else []
        return [*super().get_readonly_fields(request, obj), *fixed]


class SpouseInline(admin.StackedInline):
    model = models.Spouse
    extra = 0


class TdInline(admin.TabularInline):
    model = models.TdVaccination
    extra = 0


class LabTestOptionInline(admin.TabularInline):
    model = models.LabTestOption
    extra = 0


class TopicTrimesterInline(admin.TabularInline):
    model = models.CounsellingTopicTrimester
    extra = 0


class ChecklistAnswerInline(admin.TabularInline):
    model = models.ChecklistAnswer
    extra = 0


class VisitCounsellingInline(admin.TabularInline):
    model = models.VisitCounselling
    extra = 0


class ProgressNoteInline(admin.TabularInline):
    model = models.ProgressNote
    extra = 0
    autocomplete_fields = ["health_worker"]


class BabyInline(admin.StackedInline):
    model = models.Baby
    extra = 0
    autocomplete_fields = ["referred_to_facility"]


@admin.register(models.HealthFacility)
class HealthFacilityAdmin(ReadableAdmin):
    list_display = ["name", "facility_type", "district", "region"]
    list_filter = ["facility_type", "region"]
    search_fields = ["name"]


@admin.register(models.HealthWorker)
class HealthWorkerAdmin(ReadableAdmin):
    list_display = ["full_name", "cadre", "facility", "telephone"]
    list_filter = ["cadre"]
    search_fields = ["full_name"]


@admin.register(models.Mother)
class MotherAdmin(ReadableAdmin):
    form = CautionForm
    list_display = ["full_name", "age", "nhis_no", "telephone", "district"]
    list_filter = ["region"]
    search_fields = ["full_name", "nhis_no", "telephone"]
    inlines = [SpouseInline]

    def get_search_results(self, request, queryset, search_term):
        return super().get_search_results(request, queryset, standard_search(search_term))


@admin.register(models.Pregnancy)
class PregnancyAdmin(ReadableAdmin):
    list_display = ["mother", "pregnancy_no"]
    list_select_related = ["mother"]
    search_fields = ["mother__full_name", "mother__nhis_no"]
    inlines = [TdInline]

    def save_related(self, request, form, formsets, change):
        """Doses are saved together with the pregnancy, so what is unusual about them is told afterwards."""
        super().save_related(request, form, formsets, change)
        for dose in form.instance.td_vaccinations.all():
            for text in cautions(dose):
                self.message_user(request, f"Please check dose {dose.dose_no}. {text}", messages.WARNING)


@admin.register(models.AntenatalRegistration)
class AntenatalRegistrationAdmin(ReadableAdmin):
    list_display = ["register_serial_no", "facility_registration_no", "pregnancy", "facility", "book_issued_on", "edd"]
    list_select_related = ["pregnancy__mother", "facility"]
    search_fields = ["register_serial_no", "facility_registration_no", "pregnancy__mother__full_name"]
    inlines = [ChecklistAnswerInline]


@admin.register(models.AncVisit)
class AncVisitAdmin(ReadableAdmin):
    form = CautionForm
    list_display = ["registration", "visit_date", "gestation_weeks", "weight_kg", "next_visit_date"]
    list_select_related = ["registration__pregnancy__mother"]
    list_filter = ["facility"]
    date_hierarchy = "visit_date"
    search_fields = ["registration__register_serial_no", "registration__pregnancy__mother__full_name"]
    inlines = [VisitCounsellingInline, ProgressNoteInline]


@admin.register(models.NutritionCounselling)
class NutritionCounsellingAdmin(ReadableAdmin):
    list_display = ["visit", "health_worker"]
    list_select_related = ["visit__registration__pregnancy__mother", "health_worker"]


@admin.register(models.LabResult)
class LabResultAdmin(ReadableAdmin):
    list_display = ["registration", "test", "sampled_on", "option", "numeric_value", "is_abnormal"]
    list_select_related = ["registration__pregnancy__mother", "test", "option__test"]
    list_filter = ["test"]


@admin.register(models.UltrasoundScan)
class UltrasoundScanAdmin(ReadableAdmin):
    list_display = ["registration", "scanned_on", "presentation"]
    list_select_related = ["registration__pregnancy__mother"]


@admin.register(models.Delivery)
class DeliveryAdmin(ReadableAdmin):
    list_display = ["pregnancy", "place", "gestation_weeks", "number_of_babies"]
    list_select_related = ["pregnancy__mother", "pregnancy__registration", "facility"]
    search_fields = ["pregnancy__mother__full_name"]
    inlines = [BabyInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("babies")


@admin.register(models.ChecklistItem)
class ChecklistItemAdmin(admin.ModelAdmin):
    list_display = ["name", "category"]
    list_filter = ["category"]


@admin.register(models.CounsellingTopic)
class CounsellingTopicAdmin(admin.ModelAdmin):
    inlines = [TopicTrimesterInline]


@admin.register(models.LabTest)
class LabTestAdmin(admin.ModelAdmin):
    list_display = ["name", "result_type", "unit", "lower_limit"]
    search_fields = ["name", "code"]
    inlines = [LabTestOptionInline]


@admin.register(models.LabTestOption)
class LabTestOptionAdmin(admin.ModelAdmin):
    list_display = ["test", "option_code", "is_abnormal"]
    list_filter = ["test"]
    search_fields = ["option_code", "test__name"]


@admin.register(models.BmiCategory)
class BmiCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "bmi_from", "min_gain_kg", "max_gain_kg"]
