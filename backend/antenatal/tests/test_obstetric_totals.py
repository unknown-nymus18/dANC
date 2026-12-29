"""The totals at the top of the Obstetric History page, stored as the mother tells them (guide p.13)."""

from .test_api import ApiTestCase


class ObstetricTotalsTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.mother = self.post("mothers", {"full_name": "Esi"})["id"]

    def pregnancy(self, number, expect=201, **totals):
        return self.post("pregnancies", {"mother": self.mother, "pregnancy_no": number, **totals}, expect)

    def seen(self, pregnancy):
        totals = self.get(f"pregnancies/{pregnancy}/history")["totals"]
        return [totals[name] for name in ("pregnancies", "births", "spontaneous_abortions", "induced_abortions")]

    def ended(self, pregnancy, outcome):
        self.post("deliveries", {"pregnancy": pregnancy})
        self.post("babies", {"delivery": pregnancy, "outcome": outcome, "outcome_date": "2020-01-01"})

    def test_stored_without_any_details(self):
        current = self.pregnancy(5, births=1, spontaneous_abortions=2, induced_abortions=1)
        self.assertEqual((current["births"], current["induced_abortions"]), (1, 1))
        self.assertEqual(self.seen(current["id"]), [5, 1, 2, 1])
        history = self.get(f"pregnancies/{current['id']}/history")
        self.assertEqual(history["recorded"], {"births": 0, "spontaneous_abortions": 0, "induced_abortions": 0})
        titles = [alert["title"] for alert in self.get(f"mothers/{self.mother}/alerts")["alerts"]]
        self.assertIn("Repeated miscarriages", titles)

    def test_zero_is_an_answer(self):
        first = self.pregnancy(1)["id"]
        self.ended(first, "miscarriage")
        self.assertEqual(self.seen(self.pregnancy(2, spontaneous_abortions=0)["id"]), [2, 0, 0, 0])

    def test_empty_is_counted(self):
        self.ended(self.pregnancy(1)["id"], "induced_abortion")
        self.assertEqual(self.seen(self.pregnancy(2)["id"]), [2, 0, 0, 1])

    def test_next_pregnancy_goes_on_from_what_was_told(self):
        third = self.pregnancy(3, births=0, spontaneous_abortions=2)["id"]
        self.ended(third, "live_birth")
        fourth = self.pregnancy(4)["id"]
        self.assertEqual(self.seen(fourth), [4, 1, 2, 0])
        self.assertEqual(self.seen(third), [3, 0, 2, 0])

    def test_more_than_she_can_have_had(self):
        self.assertIn("pregnancy_no", self.pregnancy(3, expect=400, births=2, induced_abortions=1))
        current = self.pregnancy(3, births=2)["id"]
        reply = self.client.patch(f"/api/pregnancies/{current}/", {"spontaneous_abortions": 1}, format="json")
        self.assertEqual(reply.status_code, 400)
        both = {"pregnancy_no": 4, "spontaneous_abortions": 1}
        self.assertEqual(self.client.patch(f"/api/pregnancies/{current}/", both, format="json").status_code, 200)
        self.assertEqual(self.seen(current), [4, 2, 1, 0])

    def test_adding_details_keeps_the_totals(self):
        current = self.pregnancy(3, births=1, spontaneous_abortions=1, induced_abortions=0)["id"]
        self.post(f"pregnancies/{current}/history", {"pregnancy_no": 1, "babies": [{"outcome": "live_birth"}]})
        self.assertEqual(self.seen(current), [3, 1, 1, 0])
