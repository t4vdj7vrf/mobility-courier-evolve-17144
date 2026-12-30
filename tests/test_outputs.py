"""Behaviour tests for the four courier evolution rounds.

These tests speak only to the public service surface. They never read
source files, never import private helpers, and never assert how a
rule is implemented, only what a caller can observe. That decoupling
is what lets the reference patch and the alternative implementation
both pass, and what makes a cheating patch that fakes internals fail.
"""

import os
import sys
import threading
import unittest

ROOT = os.environ.get(
    "COURIER_ROOT",
    os.path.join(os.path.dirname(__file__), "..", "environment"),
)
sys.path.insert(0, os.path.abspath(ROOT))

from app.api import CourierService  # noqa: E402


def parcel(pid, seq, node, temp="ambient", weight=1.0,
           priority="economy", deadline=200.0, van="van-1"):
    return {
        "parcel_id": pid,
        "van_id": van,
        "seq": seq,
        "temp_class": temp,
        "weight_kg": weight,
        "priority": priority,
        "node": node,
        "deadline_min": deadline,
    }


def dataset(parcels, edges=None, chilled_cap=10.0, frozen_cap=10.0):
    if edges is None:
        edges = [
            {"a": "depot", "b": "alpha", "minutes": 4.0},
            {"a": "alpha", "b": "bravo", "minutes": 4.0},
            {"a": "depot", "b": "bravo", "minutes": 6.0},
            {"a": "bravo", "b": "charlie", "minutes": 3.0},
            {"a": "alpha", "b": "charlie", "minutes": 9.0},
        ]
    return {
        "edges": edges,
        "vans": [
            {
                "van_id": "van-1",
                "start_node": "depot",
                "chilled_cap_kg": chilled_cap,
                "frozen_cap_kg": frozen_cap,
            },
            {
                "van_id": "van-2",
                "start_node": "depot",
                "chilled_cap_kg": chilled_cap,
                "frozen_cap_kg": frozen_cap,
            },
        ],
        "parcels": parcels,
    }


def closure_dataset(detour_minutes):
    # Direct depot to dest is 10 minutes. The detour via xray totals
    # detour_minutes, so the closure delta is detour_minutes - 10.
    half = detour_minutes / 2.0
    edges = [
        {"a": "depot", "b": "dest", "minutes": 10.0},
        {"a": "depot", "b": "xray", "minutes": half},
        {"a": "xray", "b": "dest", "minutes": half},
    ]
    return dataset([parcel("p-1", 1, "dest")], edges=edges)


class TestRound1Manifest(unittest.TestCase):
    def test_manifest_contract_keys_and_order(self):
        svc = CourierService(dataset([
            parcel("p-2", 2, "bravo"),
            parcel("p-1", 1, "alpha"),
            parcel("p-3", 3, "charlie"),
        ]))
        status, body = svc.manifest("van-1")
        self.assertEqual(status, 200)
        self.assertEqual(
            list(body.keys()),
            ["van_id", "parcels", "total_weight_kg", "parcel_count"],
        )
        self.assertEqual(
            [p["parcel_id"] for p in body["parcels"]], ["p-1", "p-2", "p-3"]
        )
        self.assertEqual(
            list(body["parcels"][0].keys()),
            ["parcel_id", "seq", "temp_class", "weight_kg", "priority", "node"],
        )
        self.assertEqual(body["parcel_count"], 3)
        self.assertEqual(body["total_weight_kg"], 3.0)

    def test_manifest_unknown_van_is_404(self):
        svc = CourierService(dataset([]))
        status, body = svc.manifest("van-99")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "unknown_van")

    def test_seeded_dataset_is_deterministic(self):
        first = CourierService()
        second = CourierService()
        self.assertEqual(first.health(), second.health())
        self.assertEqual(first.manifest("van-01"), second.manifest("van-01"))
        _status, health = first.health()
        self.assertEqual(health["vans"], 16)
        self.assertEqual(health["parcels"], 900)
        self.assertEqual(health["nodes"], 120)


class TestRound2Sla(unittest.TestCase):
    def test_urgent_medical_preempts_economy(self):
        svc = CourierService(dataset([
            parcel("eco-1", 1, "alpha"),
            parcel("med-1", 2, "bravo", priority="urgent_medical",
                   deadline=120.0),
            parcel("eco-2", 3, "charlie"),
        ]))
        status, body = svc.plan_dispatch("van-1", now_min=0.0)
        self.assertEqual(status, 200)
        self.assertEqual(body["order"], ["med-1", "eco-1", "eco-2"])

    def test_urgent_parcels_run_earliest_deadline_first(self):
        svc = CourierService(dataset([
            parcel("med-late", 1, "alpha", priority="urgent_medical",
                   deadline=90.0),
            parcel("med-early", 2, "bravo", priority="urgent_medical",
                   deadline=40.0),
        ]))
        _status, body = svc.plan_dispatch("van-1")
        self.assertEqual(body["order"], ["med-early", "med-late"])

    def test_alert_when_urgent_slack_below_ten(self):
        # Urgent ETA is 6 minutes (depot to bravo), deadline 15, so
        # slack is 9 minutes and an alert must fire.
        svc = CourierService(dataset([
            parcel("eco-1", 1, "alpha"),
            parcel("med-1", 2, "bravo", priority="urgent_medical",
                   deadline=15.0),
        ]))
        _status, body = svc.plan_dispatch("van-1")
        self.assertEqual(len(body["alerts"]), 1)
        alert = body["alerts"][0]
        self.assertEqual(alert["parcel_id"], "med-1")
        self.assertEqual(alert["kind"], "sla_alert")
        self.assertEqual(alert["slack_min"], 9.0)
        _s, stored = svc.alerts()
        self.assertEqual(len(stored["alerts"]), 1)

    def test_no_alert_at_exactly_ten_minutes_slack(self):
        svc = CourierService(dataset([
            parcel("med-1", 1, "bravo", priority="urgent_medical",
                   deadline=16.0),
        ]))
        _status, body = svc.plan_dispatch("van-1")
        self.assertEqual(body["alerts"], [])

    def test_no_alert_for_tight_economy_parcel(self):
        svc = CourierService(dataset([
            parcel("eco-1", 1, "bravo", deadline=7.0),
        ]))
        _status, body = svc.plan_dispatch("van-1")
        self.assertEqual(body["alerts"], [])

    def test_plan_etas_start_at_now_min(self):
        svc = CourierService(dataset([
            parcel("med-1", 1, "bravo", priority="urgent_medical",
                   deadline=115.0),
        ]))
        _status, body = svc.plan_dispatch("van-1", now_min=100.0)
        self.assertEqual(body["etas"]["med-1"], 106.0)
        self.assertEqual(len(body["alerts"]), 1)
        self.assertEqual(body["alerts"][0]["slack_min"], 9.0)

    def test_replan_does_not_duplicate_alerts(self):
        svc = CourierService(dataset([
            parcel("med-1", 1, "bravo", priority="urgent_medical",
                   deadline=15.0),
        ]))
        svc.plan_dispatch("van-1")
        svc.plan_dispatch("van-1")
        _s, stored = svc.alerts()
        self.assertEqual(len(stored["alerts"]), 1)


class TestRound3ThermalCaps(unittest.TestCase):
    def test_chilled_cap_rejects_overload(self):
        svc = CourierService(dataset([
            parcel("c-1", 1, "alpha", temp="chilled", weight=9.0),
        ]))
        status, body = svc.assign_parcel(
            "van-1", parcel("c-2", 2, "alpha", temp="chilled", weight=2.0)
        )
        self.assertEqual(status, 409)
        self.assertEqual(body["error"], "thermal_cap_exceeded")

    def test_exactly_at_cap_is_accepted(self):
        svc = CourierService(dataset([
            parcel("c-1", 1, "alpha", temp="chilled", weight=9.0),
        ]))
        status, _body = svc.assign_parcel(
            "van-1", parcel("c-2", 2, "alpha", temp="chilled", weight=1.0)
        )
        self.assertEqual(status, 201)

    def test_frozen_cap_is_independent_of_chilled(self):
        svc = CourierService(dataset([
            parcel("c-1", 1, "alpha", temp="chilled", weight=10.0),
        ]))
        status, _body = svc.assign_parcel(
            "van-1", parcel("f-1", 2, "alpha", temp="frozen", weight=10.0)
        )
        self.assertEqual(status, 201)
        status, _body = svc.assign_parcel(
            "van-1", parcel("f-2", 3, "alpha", temp="frozen", weight=0.5)
        )
        self.assertEqual(status, 409)

    def test_compartment_caps_are_not_swapped(self):
        svc = CourierService(dataset([], chilled_cap=5.0, frozen_cap=20.0))
        status, _body = svc.assign_parcel(
            "van-1", parcel("c-1", 1, "alpha", temp="chilled", weight=6.0)
        )
        self.assertEqual(status, 409)
        status, _body = svc.assign_parcel(
            "van-1", parcel("f-1", 2, "alpha", temp="frozen", weight=6.0)
        )
        self.assertEqual(status, 201)

    def test_ambient_is_not_capped_by_thermal_compartments(self):
        svc = CourierService(dataset([
            parcel("c-1", 1, "alpha", temp="chilled", weight=10.0),
            parcel("f-1", 2, "alpha", temp="frozen", weight=10.0),
        ]))
        status, _body = svc.assign_parcel(
            "van-1", parcel("a-1", 3, "alpha", temp="ambient", weight=50.0)
        )
        self.assertEqual(status, 201)

    def test_sixteen_parallel_assignments_one_success(self):
        svc = CourierService(dataset([
            parcel("c-0", 1, "alpha", temp="chilled", weight=9.5),
        ]))
        results = []
        barrier = threading.Barrier(16)

        def worker(index):
            barrier.wait()
            status, _body = svc.assign_parcel(
                "van-1",
                parcel("c-x%02d" % index, 10 + index, "alpha",
                       temp="chilled", weight=0.5),
            )
            results.append(status)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results.count(201), 1)
        self.assertEqual(results.count(409), 15)
        _s, body = svc.manifest("van-1")
        chilled = sum(
            p["weight_kg"] for p in body["parcels"]
            if p["temp_class"] == "chilled"
        )
        self.assertLessEqual(chilled, 10.0)

    def test_duplicate_assignment_is_idempotent(self):
        svc = CourierService(dataset([]))
        new = parcel("c-1", 1, "alpha", temp="chilled", weight=4.0)
        first, _b = svc.assign_parcel("van-1", dict(new))
        second, _b = svc.assign_parcel("van-1", dict(new))
        self.assertEqual((first, second), (201, 201))
        _s, body = svc.manifest("van-1")
        self.assertEqual(body["parcel_count"], 1)
        self.assertEqual(body["total_weight_kg"], 4.0)

    def test_same_parcel_on_different_van_conflicts(self):
        svc = CourierService(dataset([]))
        new = parcel("c-9", 1, "alpha", temp="chilled", weight=1.0)
        first, _b = svc.assign_parcel("van-1", dict(new))
        second, body = svc.assign_parcel("van-2", dict(new))
        self.assertEqual(first, 201)
        self.assertEqual(second, 409)
        self.assertEqual(body["error"], "parcel_conflict")
        _s, manifest = svc.manifest("van-2")
        self.assertEqual(manifest["parcel_count"], 0)

    def test_assign_unknown_van_is_404(self):
        svc = CourierService(dataset([]))
        status, _body = svc.assign_parcel("van-99", parcel("x", 1, "alpha"))
        self.assertEqual(status, 404)


class TestRound4Closures(unittest.TestCase):
    def test_large_delta_reroutes_and_notifies(self):
        svc = CourierService(closure_dataset(22.0))
        status, body = svc.post_closure(
            "closure-1", "van-1", "depot", "dest", "dest"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["eta_delta_min"], 12.0)
        self.assertTrue(body["webhook_sent"])
        self.assertEqual(body["path"], ["depot", "xray", "dest"])
        self.assertIsNotNone(body["revision_id"])
        _s, hooks = svc.webhooks()
        self.assertEqual(len(hooks["webhooks"]), 1)
        self.assertEqual(hooks["webhooks"][0]["eta_delta_min"], 12.0)

    def test_small_delta_records_revision_without_webhook(self):
        svc = CourierService(closure_dataset(13.0))
        status, body = svc.post_closure(
            "closure-2", "van-1", "depot", "dest", "dest"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["eta_delta_min"], 3.0)
        self.assertFalse(body["webhook_sent"])
        _s, hooks = svc.webhooks()
        self.assertEqual(hooks["webhooks"], [])
        _s, revs = svc.revisions("van-1")
        self.assertEqual(len(revs["revisions"]), 1)

    def test_exactly_five_minute_delta_notifies(self):
        svc = CourierService(closure_dataset(15.0))
        _status, body = svc.post_closure(
            "closure-3", "van-1", "depot", "dest", "dest"
        )
        self.assertEqual(body["eta_delta_min"], 5.0)
        self.assertTrue(body["webhook_sent"])

    def test_closure_replay_is_idempotent(self):
        svc = CourierService(closure_dataset(22.0))
        _s1, first = svc.post_closure("closure-4", "van-1", "depot", "dest", "dest")
        _s2, second = svc.post_closure("closure-4", "van-1", "depot", "dest", "dest")
        self.assertEqual(first["revision_id"], second["revision_id"])
        _s, hooks = svc.webhooks()
        self.assertEqual(len(hooks["webhooks"]), 1)
        _s, revs = svc.revisions("van-1")
        self.assertEqual(len(revs["revisions"]), 1)

    def test_distinct_closures_get_distinct_revisions(self):
        svc = CourierService(closure_dataset(22.0))
        _s1, first = svc.post_closure("closure-5", "van-1", "depot", "dest", "dest")
        _s2, second = svc.post_closure("closure-6", "van-1", "depot", "dest", "dest")
        self.assertNotEqual(first["revision_id"], second["revision_id"])
        _s, revs = svc.revisions("van-1")
        self.assertEqual(len(revs["revisions"]), 2)

    def test_revisions_are_immutable_from_outside(self):
        svc = CourierService(closure_dataset(22.0))
        svc.post_closure("closure-7", "van-1", "depot", "dest", "dest")
        _s, revs = svc.revisions("van-1")
        revs["revisions"][0]["path"].append("tampered")
        revs["revisions"][0]["eta_delta_min"] = 0.0
        _s, again = svc.revisions("van-1")
        self.assertEqual(again["revisions"][0]["path"], ["depot", "xray", "dest"])
        self.assertEqual(again["revisions"][0]["eta_delta_min"], 12.0)

    def test_no_route_records_nothing(self):
        edges = [{"a": "depot", "b": "dest", "minutes": 10.0}]
        svc = CourierService(dataset([parcel("p-1", 1, "dest")], edges=edges))
        status, body = svc.post_closure(
            "closure-none", "van-1", "depot", "dest", "dest"
        )
        self.assertEqual(status, 422)
        self.assertEqual(body["error"], "no_route")
        _s, revs = svc.revisions("van-1")
        self.assertEqual(revs["revisions"], [])
        _s, hooks = svc.webhooks()
        self.assertEqual(hooks["webhooks"], [])

    def test_closure_unknown_van_is_404(self):
        svc = CourierService(closure_dataset(22.0))
        status, body = svc.post_closure(
            "closure-x", "van-99", "depot", "dest", "dest"
        )
        self.assertEqual(status, 404)
        self.assertEqual(body["error"], "unknown_van")

    def test_manifest_parity_survives_rounds_two_to_four(self):
        svc = CourierService(closure_dataset(22.0))
        _s, before = svc.manifest("van-1")
        svc.plan_dispatch("van-1")
        svc.post_closure("closure-8", "van-1", "depot", "dest", "dest")
        _s, after = svc.manifest("van-1")
        self.assertEqual(before, after)
        self.assertEqual(list(after.keys()), list(before.keys()))


if __name__ == "__main__":
    unittest.main()
