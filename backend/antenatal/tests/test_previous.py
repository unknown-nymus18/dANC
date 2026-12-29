"""Earlier pregnancies, told by the mother and entered in one go (guide p.13-14 and exercise 1)."""

from django.contrib.auth.models import Permission

from accounts.models import AuditEntry
from antenatal import models as m

from .test_api import ApiTestCase


class PreviousPregnancyTest(ApiTestCase):
    def previous(self, current, number, babies, expect=201, **extra):
        return self.post(f"pregnancies/{current}/history", {"pregnancy_no": number, "babies": babies, **extra}, expect)

    def pregnancy(self, number=1):
        """A pregnancy that is not registered yet."""
        mother = self.post("mothers", {"full_name": "Esi"})["id"]
        return self.post("pregnancies", {"mother": mother, "pregnancy_no": number})["id"]

    def totals(self, pregnancy):
        return self.get(f"registrations/{pregnancy}/summary")["obstetric_history"]

    def test_nancys_history(self):
        mother, current = self.register()
        self.assertEqual(self.totals(current)["pregnancies"], 3)  # also before the earlier ones are recorded
        son = {"outcome": "live_birth", "outcome_date": "2010-05-12", "delivery_mode": "assisted_vaginal", "sex": "male"}
        history = self.previous(
            current, 1, [{**son, "birth_weight_kg": "3.0", "present_health": "good"}],
            delivery={"place_type": "health_centre", "reported_gestation_weeks": 38, "complications": "Prolonged labour"},
        )
        self.previous(
            current, 2, [{"outcome": "miscarriage", "outcome_date": "2013-10-20"}],
            delivery={"place_type": "home", "reported_gestation_weeks": 12},
        )
        self.assertEqual(
            self.totals(current), {"pregnancies": 3, "births": 1, "spontaneous_abortions": 1, "induced_abortions": 0}
        )
        delivery = history["previous_pregnancies"][0]["delivery"]
        self.assertEqual((delivery["gestation_weeks"], delivery["place"]), (38, "health_centre"))
        self.assertEqual(AuditEntry.objects.filter(table="baby", user=self.user).count(), 2)

    def test_little_is_known(self):
        self.previous(self.pregnancy(2), 1, [{"outcome": "live_birth"}])

    def test_twins_are_one_birth(self):
        mother, current = self.register()
        self.previous(current, 1, [{"outcome": "live_birth", "sex": "male"}, {"outcome": "live_birth", "sex": "female"}])
        self.assertEqual(list(m.Baby.objects.values_list("baby_no", flat=True)), [1, 2])
        self.assertEqual(self.totals(current)["births"], 1)

    def test_registered_pregnancy_moves_up(self):
        mother, current = self.register()
        self.client.patch(f"/api/pregnancies/{current}/", {"pregnancy_no": 1}, format="json")
        self.previous(current, 1, [{"outcome": "live_birth"}])
        self.assertEqual(self.get(f"pregnancies/{current}")["pregnancy_no"], 2)
        self.previous(current, 1, [{"outcome": "live_birth"}], expect=400)  # that one is history already
        self.assertEqual(m.Pregnancy.objects.count(), 2)

    def test_pregnancy_not_yet_registered_moves_up_too(self):
        current = self.pregnancy(1)
        self.previous(current, 1, [{"outcome": "live_birth"}])
        self.assertEqual(self.get(f"pregnancies/{current}")["pregnancy_no"], 2)

    def test_unfinished_entry_is_not_moved(self):
        first = self.pregnancy(1)
        mother = self.get(f"pregnancies/{first}")["mother"]
        current = m.Pregnancy.objects.create(mother_id=mother, pregnancy_no=2).pk
        self.assertIn("pregnancy_no", self.previous(current, 1, [{"outcome": "live_birth"}], expect=400))
        self.assertEqual(self.get(f"pregnancies/{current}/history")["not_recorded"], [1])

    def test_each_pregnancy_has_its_own_history(self):
        mother, third = self.register()
        self.previous(third, 1, [{"outcome": "live_birth", "outcome_date": "2010-05-12"}])
        rows = self.previous(third, 2, [{"outcome": "miscarriage"}])["previous_pregnancies"]
        first, second = [row["id"] for row in rows]
        self.post("deliveries", {"pregnancy": third})
        self.post("babies", {"delivery": third, "outcome": "live_birth", "outcome_date": "2016-12-13"})
        fourth = self.post("pregnancies", {"mother": mother, "pregnancy_no": 4})["id"]

        def seen(pregnancy):
            history = self.get(f"pregnancies/{pregnancy}/history")
            totals = history["totals"]
            numbers = [row["pregnancy_no"] for row in history["previous_pregnancies"]]
            return numbers, totals["pregnancies"], totals["births"], totals["spontaneous_abortions"]

        self.assertEqual(seen(first), ([], 1, 0, 0))
        self.assertEqual(seen(second), ([1], 2, 1, 0))
        self.assertEqual(seen(third), ([1, 2], 3, 1, 1))  # its own birth is not part of its history
        self.assertEqual(seen(fourth), ([1, 2, 3], 4, 2, 1))

    def complete(self, current, past, babies, expect=201, **extra):
        return self.post(f"pregnancies/{current}/history", {"pregnancy": past, "babies": babies, **extra}, expect)

    def test_completing_one_that_was_cared_for_here(self):
        mother, third = self.register()  # its birth was never recorded
        fourth = m.Pregnancy.objects.create(mother_id=mother, pregnancy_no=4).pk  # from before this was refused
        self.assertEqual(self.get(f"pregnancies/{fourth}/history")["not_recorded"], [1, 2, 3])
        birth = {"outcome": "live_birth", "outcome_date": "2016-12-13", "birth_weight_kg": "3.1"}
        history = self.complete(
            fourth, third, [birth], pregnancy_problems="PIH", delivery={"place_type": "home", "complications": "PPH"}
        )
        row = history["previous_pregnancies"][0]
        self.assertEqual((history["not_recorded"], history["totals"]["births"]), ([1, 2], 1))
        self.assertEqual((row["is_registered"], row["pregnancy_problems"]), (True, "PIH"))
        self.assertEqual(row["delivery"]["gestation_weeks"], 38)  # from the due date in its own record

        # Later only the health of the child is asked. The rest stays, and a second baby can still be added
        babies = [{"outcome": "live_birth", "present_health": "good"}, {"outcome": "stillbirth"}]
        delivery = self.complete(fourth, third, babies)["previous_pregnancies"][0]["delivery"]
        first, second = delivery["babies"]
        self.assertEqual((delivery["complications"], delivery["place"]), ("PPH", "home"))
        self.assertEqual((first["present_health"], first["birth_weight_kg"]), ("good", "3.10"))
        self.assertEqual((first["outcome_date"], second["baby_no"]), ("2016-12-13", 2))

    def test_completing_refuses_what_is_wrong(self):
        mother, third = self.register()
        fourth = m.Pregnancy.objects.create(mother_id=mother, pregnancy_no=4).pk
        stranger = self.pregnancy(1)
        birth = {"outcome": "live_birth"}
        for current, past in [(fourth, stranger), (third, fourth), (third, third)]:
            self.assertIn("pregnancy", self.complete(current, past, [birth], expect=400))
        self.complete(fourth, third, [birth], expect=400, pregnancy_no=1)
        self.post(f"pregnancies/{fourth}/history", {"babies": [birth]}, 400)
        # A date outside the pregnancy, so the rest is not saved either
        wrong = {**birth, "outcome_date": "2019-01-01"}
        errors = self.complete(fourth, third, [wrong], expect=400, pregnancy_problems="PIH")
        self.assertEqual(list(errors["babies"][0]), ["outcome_date"])
        self.assertIsNone(self.get(f"pregnancies/{third}")["pregnancy_problems"])
        self.assertEqual(m.Delivery.objects.count(), 0)

    def test_only_what_came_before(self):
        mother, current = self.register()  # pregnancy 3, last period 20 March 2016
        birth = {"outcome": "live_birth"}
        self.assertIn("pregnancy_no", self.previous(current, 4, [birth], expect=400))
        errors = self.previous(current, 1, [{**birth, "outcome_date": "2016-06-01"}], expect=400)
        self.assertEqual(list(errors["babies"][0]), ["outcome_date"])
        self.previous(current, 2, [{"outcome": "miscarriage", "outcome_date": "2016-02-20"}])

    def test_a_mistake_saves_nothing(self):
        mother, current = self.register()
        self.client.patch(f"/api/pregnancies/{current}/", {"pregnancy_no": 1}, format="json")
        good = {"outcome": "live_birth"}
        errors = self.previous(current, 1, [good, {**good, "outcome_date": "2999-01-01"}], expect=400)
        self.assertEqual(list(errors["babies"][1]), ["outcome_date"])
        errors = self.previous(current, 1, [good], expect=400, delivery={"place_type": "home", "place_other": "Taxi"})
        self.assertIn("delivery", errors)
        errors = self.previous(current, 1, [good, {}], expect=400)
        self.assertEqual(list(errors["babies"][1]), ["outcome"])
        self.previous(current, 1, [], expect=400)
        self.assertEqual(self.get(f"pregnancies/{current}")["pregnancy_no"], 1)
        self.assertEqual((m.Pregnancy.objects.count(), m.Delivery.objects.count(), m.Baby.objects.count()), (1, 0, 0))

    def test_every_permission_is_needed(self):
        current = self.pregnancy(2)
        group = self.user.groups.get()
        group.permissions.remove(Permission.objects.get(codename="add_baby"))
        self.user = type(self.user).objects.get(pk=self.user.pk)  # without the remembered permissions
        self.client.force_authenticate(self.user)
        self.previous(current, 1, [{"outcome": "live_birth"}], expect=403)
