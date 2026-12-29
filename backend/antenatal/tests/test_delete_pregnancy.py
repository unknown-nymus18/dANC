"""Deleting a pregnancy together with everything recorded on it."""

from django.contrib.auth import get_user_model

from accounts.models import AuditEntry
from antenatal import models as m

from .test_api import ApiTestCase


class DeletePregnancyTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.mother, self.current = self.register()
        visit = self.visit(self.current, "2016-05-17")["id"]
        self.post("progress-notes", {"visit": visit, "note": "Nausea"})
        self.post("nutrition-counselling", {"visit": visit})
        self.post("visit-counselling", {"visit": visit, "topic": m.CounsellingTopic.objects.first().pk})
        self.post("scans", {"registration": self.current, "scanned_on": "2016-06-28"})
        self.post("lab-results", {"registration": self.current, "test": m.LabTest.objects.first().pk, "sampled_on": "2016-05-17"})
        self.post("checklist-answers", {"registration": self.current, "item": m.ChecklistItem.objects.first().pk, "is_flagged": False})
        self.post("td-vaccinations", {"pregnancy": self.current, "dose_no": 1})
        babies = [{"outcome": "live_birth"}, {"outcome": "live_birth"}]
        history = self.post(f"pregnancies/{self.current}/history", {"pregnancy_no": 1, "babies": babies})
        self.first = history["previous_pregnancies"][0]["id"]
        self.admin = get_user_model().objects.create_superuser("boss", password="boss-pass-1")

    def delete(self, pregnancy, total=None):
        query = "" if total is None else f"?with_records={total}"
        return self.client.delete(f"/api/pregnancies/{pregnancy}/{query}")

    def test_lists_first_then_deletes_only_this_one(self):
        self.client.force_authenticate(self.admin)
        reply = self.delete(self.first)
        self.assertEqual((reply.status_code, reply.data["records"]), (409, {"baby": 2, "delivery": 1}))
        self.assertEqual(self.delete(self.first, 2).status_code, 409)  # not the number that is there
        self.assertEqual(m.Baby.objects.count(), 2)
        self.assertEqual(self.delete(self.first, 3).status_code, 204)
        self.assertEqual((m.Baby.objects.count(), m.Delivery.objects.count()), (0, 0))
        self.assertEqual(self.get(f"pregnancies/{self.current}")["pregnancy_no"], 3)
        self.assertEqual(m.AncVisit.objects.count(), 1)
        self.assertEqual(AuditEntry.objects.filter(action="delete", user=self.admin).count(), 4)

    def test_registered_with_everything(self):
        self.client.force_authenticate(self.admin)
        total = self.delete(self.current).data["total"]
        self.assertEqual(total, 9)
        self.assertEqual(self.delete(self.current, total).status_code, 204)
        self.assertEqual(m.AntenatalRegistration.objects.count(), 0)
        self.assertEqual(list(m.Pregnancy.objects.values_list("pk", flat=True)), [self.first])
        self.assertTrue(m.Mother.objects.filter(pk=self.mother).exists())

    def test_empty_one_goes_at_once(self):
        self.client.force_authenticate(self.admin)
        empty = m.Pregnancy.objects.create(mother_id=self.mother, pregnancy_no=4).pk
        self.assertEqual(self.delete(empty).status_code, 204)

    def test_health_worker_may_not(self):
        self.assertEqual(self.delete(self.first, 3).status_code, 403)
        self.assertEqual(m.Pregnancy.objects.count(), 2)
