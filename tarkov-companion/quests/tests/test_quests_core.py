import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import quests_core as qc  # noqa: E402

A, B, C, D, E, F = (f"{i:024x}" for i in range(0xa1, 0xa7))


def api_task(tid, name, trader="prapor", reqs=(), lvl=1, faction="Any", mapname="Customs", kappa=True):
    return {"id": tid, "name": name, "minPlayerLevel": lvl, "factionName": faction, "kappaRequired": kappa,
            "trader": {"normalizedName": trader, "name": trader.title()},
            "map": {"name": mapname} if mapname else None,
            "taskRequirements": [{"task": {"id": r}, "status": st} for r, st in reqs],
            "objectives": [{"id": tid + "o", "description": "Kill " + name, "optional": False,
                            "maps": [{"name": "Woods"}]}]}


EN = [api_task(A, "Debut"), api_task(B, "Checking", reqs=[(A, ["complete"])]),
      api_task(C, "Shootout", reqs=[(B, ["complete"])], lvl=5),
      api_task(D, "Sanitary", trader="therapist", reqs=[(A, ["active", "complete"])], mapname=None),
      api_task(E, "BearOnly", trader="skier", faction="BEAR"),
      api_task(F, "HighLvl", trader="skier", lvl=40)]
# Legacy French API response: old downloaded data may still contain "fr" labels.
FR = [{"id": A, "name": "Les débuts", "trader": {"name": "Prapor"}, "objectives": [{"id": A + "o", "description": "Tuer"}]}]

LOG = """2026-11-30 20:00:00.000 -05:00|1.0.0.0.1|Info|push-notifications|Got notification | ChatMessageReceived
{
  "type": "new_message",
  "message": {
    "_id": "x",
    "type": 10,
    "templateId": "%s description 54cb50c76803fa8b248b4571 0",
    "dt": 1
  }
}
2026-11-30 20:05:00.000 -05:00|1.0.0.0.1|Info|push-notifications|Got notification | ChatMessageReceived
{
  "type": "new_message",
  "message": {
    "type": 12,
    "templateId": "%s successMessageText 54cb50c76803fa8b248b4571 0"
  }
}
2026-11-30 20:06:00.000 -05:00|1.0.0.0.1|Info|push-notifications|Got notification | ChatMessageReceived
{
  "type": "new_message",
  "message": {
    "type": 1,
    "templateId": "%s whatever"
  }
}
2026-11-30 20:07:00.000 -05:00|1.0.0.0.1|Info|push-notifications|Got notification | ChatMessageReceived
{
  "type": "new_message",
  "message": {
    "type": 10,
    "templateId": "%s description 54cb50c76803fa8b248b4571 0"
  }
}
""" % (B, B, D, C)


class Core(unittest.TestCase):
    def setUp(self):
        self.tasks = qc.load_tasks(qc.merge_api_tasks(EN, FR))

    def test_merge(self):
        t = self.tasks[A]
        self.assertEqual(t.label("fr"), "Les débuts")
        self.assertEqual(t.label("en"), "Debut")
        self.assertEqual(self.tasks[B].label("fr"), "Checking")  # English fallback
        self.assertEqual(self.tasks[D].maps_label(), "Woods")
        en_only = qc.load_tasks(qc.merge_api_tasks(EN, None))  # what setup_quests now downloads
        self.assertEqual(en_only[A].label(), "Debut")

    def test_map_variants_merged(self):
        gz = {"en": "Ground Zero", "fr": "Ground Zero"}
        t = qc.load_tasks([{
            "id": "x", "name": {"en": "Delivery"}, "trader": "prapor", "trader_name": {"en": "Prapor"},
            "map": None, "objectives": [
                {"desc": {"en": "Plant"}, "maps": [{"en": "Factory"}, {"en": "Night Factory"}]},
                {"desc": {"en": "Find"}, "maps": [gz, {"en": "Ground Zero 21+"}, {"en": "Customs"}]}]}])["x"]
        self.assertEqual(t.maps_label(), "Factory, Ground Zero, Customs")
        t2 = qc.load_tasks([{"id": "y", "name": {"en": "First"}, "trader": "therapist", "trader_name": {"en": "T"},
                             "map": {"en": "Ground Zero 21+"}, "objectives": []}])["y"]
        self.assertEqual(t2.map["en"], "Ground Zero")

    def test_normalize_mode(self):
        self.assertEqual(qc.normalize_mode("Pve"), "pve")
        self.assertEqual(qc.normalize_mode("Regular"), "regular")
        self.assertEqual(qc.normalize_mode("PvP"), "regular")
        self.assertEqual(qc.normalize_mode("Seasonal"), "seasonal")
        self.assertEqual(qc.normalize_mode("RegularSeasonal"), "seasonal")
        self.assertEqual(qc.normalize_mode("deathmatch"), "")

    def test_parse_and_status(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "log_2026.11.30_19-59-00_1.0")
            os.mkdir(f)
            with open(os.path.join(f, "2026.11.30_19-59-00_1.0 push-notifications_000.log"), "w") as fh:
                fh.write(LOG)
            with open(os.path.join(f, "2026.11.30_19-59-00_1.0 application_000.log"), "w") as fh:
                fh.write("2026-11-30 19:59:30.000 -05:00|1.0|Info|application|Session mode: Regular\n")
            sc = qc.LogScanner()
            ev = sc.scan([d])
        self.assertEqual([(e.quest_id, e.status, e.mode) for e in ev],
                         [(B, qc.ACTIVE, "regular"), (B, qc.DONE, "regular"), (C, qc.ACTIVE, "regular")])
        self.assertEqual(qc.latest_from_events(ev, mode="pve"), {})
        latest = qc.latest_from_events(ev, mode="regular")
        st = qc.compute_statuses(self.tasks, latest, {}, level=10, faction="USEC")
        self.assertEqual(st[A], qc.DONE)        # inferred (prerequisite of B)
        self.assertEqual(st[B], qc.DONE)
        self.assertEqual(st[C], qc.ACTIVE)
        self.assertEqual(st[D], qc.AVAILABLE)   # A active OR completed is enough
        self.assertEqual(st[E], qc.LOCKED)      # BEAR only
        self.assertEqual(st[F], qc.LOCKED)      # level 40
        # Manual correction: mark B as done
        st2 = qc.compute_statuses(self.tasks, {}, {B: qc.MANUAL_DONE}, level=10)
        self.assertEqual((st2[A], st2[B], st2[C]), (qc.DONE, qc.DONE, qc.AVAILABLE))
        st3 = qc.compute_statuses(self.tasks, latest, {C: qc.MANUAL_TODO}, level=1)
        self.assertEqual(st3[C], qc.LOCKED)     # level 5 required

    def test_code_and_common(self):
        me = {A: qc.DONE, B: qc.ACTIVE, C: qc.LOCKED, D: qc.AVAILABLE, E: qc.LOCKED, F: qc.LOCKED}
        friend = {A: qc.ACTIVE, B: qc.LOCKED, C: qc.LOCKED, D: qc.ACTIVE, E: qc.AVAILABLE, F: qc.LOCKED}
        c1 = qc.encode_code("Goat", 12, "USEC", "regular", me)
        c2 = qc.encode_code("Buddy", 8, "BEAR", "regular", friend)
        p1 = qc.decode_code("here is my code: " + c1[:30] + "\n" + c1[30:] + " thanks")
        p2 = qc.decode_code(c2)
        self.assertEqual((p1.name, p1.level, p1.status_of(B), p1.status_of(D), p1.status_of(A), p1.done_count), ("Goat", 12, qc.ACTIVE, qc.AVAILABLE, "", 1))
        common = qc.common_quests(self.tasks, [p1, p2])
        self.assertEqual([(t.id, s) for t, s in common], [(D, [qc.AVAILABLE, qc.ACTIVE])])
        self.assertEqual(qc.common_quests(self.tasks, [p1, p2], include_available=False), [])
        with self.assertRaises(ValueError):
            qc.decode_code("TQ2.abc")
        # 180 active/available quests: the code stays under Discord's 2000-character limit
        import secrets
        many = {secrets.token_hex(12): qc.AVAILABLE for _ in range(180)}
        code = qc.encode_code("Goat", 30, "USEC", "regular", many)
        self.assertLess(len(code), 2000)
        back = qc.decode_code(code)
        self.assertTrue(all(back.status_of(q) == qc.AVAILABLE for q in many))


if __name__ == "__main__":
    unittest.main()
