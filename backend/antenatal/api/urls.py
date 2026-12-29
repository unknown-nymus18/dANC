from rest_framework.routers import DefaultRouter

from accounts.staff import StaffViewSet

from . import views

router = DefaultRouter()
router.register("facilities", views.HealthFacilityViewSet)
router.register("health-workers", views.HealthWorkerViewSet)
router.register("staff", StaffViewSet, basename="staff")
router.register("mothers", views.MotherViewSet)
router.register("spouses", views.SpouseViewSet)
router.register("td-vaccinations", views.TdVaccinationViewSet)
router.register("pregnancies", views.PregnancyViewSet)
router.register("registrations", views.AntenatalRegistrationViewSet)
router.register("checklist-items", views.ChecklistItemViewSet)
router.register("checklist-answers", views.ChecklistAnswerViewSet)
router.register("visits", views.AncVisitViewSet)
router.register("progress-notes", views.ProgressNoteViewSet)
router.register("counselling-topics", views.CounsellingTopicViewSet)
router.register("visit-counselling", views.VisitCounsellingViewSet)
router.register("nutrition-counselling", views.NutritionCounsellingViewSet)
router.register("lab-tests", views.LabTestViewSet)
router.register("lab-results", views.LabResultViewSet)
router.register("scans", views.UltrasoundScanViewSet)
router.register("bmi-categories", views.BmiCategoryViewSet)
router.register("deliveries", views.DeliveryViewSet)
router.register("babies", views.BabyViewSet)

urlpatterns = router.urls
