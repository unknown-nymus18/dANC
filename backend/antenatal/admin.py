from django.contrib import admin

from accounts import access
from accounts.models import AccessEntry

from . import models
from .phones import standard_search


class ReadableAdmin(admin.ModelAdmin):
    """Picks related records with a search box, since the drop-downs would list every patient."""

    def get_autocomplete_fields(self, request):
        return [f.name for f in self.model._meta.fields if f.is_relation]

    def get_object(self, request, object_id, from_field=None):
        record = super().get_object(request, object_id, from_field)
        if record is not None:
            access.log(request.user, [record], AccessEntry.How.OPEN)
        return record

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


@admin.register(models.AntenatalRegistration)
class AntenatalRegistrationAdmin(ReadableAdmin):
    list_display = ["register_serial_no", "facility_registration_no", "pregnancy", "facility", "book_issued_on", "edd"]
    list_select_related = ["pregnancy__mother", "facility"]
    search_fields = ["register_serial_no", "facility_registration_no", "pregnancy__mother__full_name"]
    inlines = [ChecklistAnswerInline]


@admin.register(models.AncVisit)
class AncVisitAdmin(ReadableAdmin):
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
