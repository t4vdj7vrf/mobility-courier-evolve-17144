"""Mutation testing over the reference implementation.

Each mutant is one small semantic change applied to a throwaway
copy of the reference tree. A mutant is killed when the behaviour
suite fails on it. The gate is at least 30 mutants with a kill
rate of at least 0.95, which proves the suite detects boundary
drift rather than rubber stamping the reference. Results are
written to --out-dir when given, else beside this script.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import make_case, run_behaviour  # noqa: E402

APP = "environment/app"

MUTANTS = [
    ("slack_boundary_inclusive", APP + "/sla_engine.py",
     "if slack_for(parcel, eta) < SLA_ALERT_SLACK_MIN:",
     "if slack_for(parcel, eta) <= SLA_ALERT_SLACK_MIN:"),
    ("urgent_deadline_reversed", APP + "/sla_engine.py",
     'urgent.sort(key=lambda p: (float(p["deadline_min"]), p["seq"],',
     'urgent.sort(key=lambda p: (-float(p["deadline_min"]), p["seq"],'),
    ("economy_sequence_reversed", APP + "/sla_engine.py",
     'return sorted(parcels, key=lambda p: (p["seq"], p["parcel_id"]))',
     'return sorted(parcels, key=lambda p: (-p["seq"], p["parcel_id"]))'),
    ("economy_alerts_enabled", APP + "/sla_engine.py",
     'if parcel["priority"] != URGENT_PRIORITY:',
     'if parcel["priority"] == URGENT_PRIORITY:'),
    ("slack_sign_flipped", APP + "/sla_engine.py",
     'return round_minutes(float(parcel["deadline_min"]) - float(eta_min))',
     'return round_minutes(float(eta_min) - float(parcel["deadline_min"]))'),
    ("plan_start_ignored", APP + "/sla_engine.py",
     "cursor_min = float(now_min)",
     "cursor_min = 0.0"),
    ("urgent_economy_swapped", APP + "/sla_engine.py",
     "return urgent + sequence_order(economy)",
     "return sequence_order(economy) + urgent"),
    ("alert_threshold_raised", APP + "/sla_engine.py",
     "SLA_ALERT_SLACK_MIN = 10.0",
     "SLA_ALERT_SLACK_MIN = 20.0"),
    ("cap_exact_rejected", APP + "/thermal.py",
     "return projected > cap + EPSILON",
     "return projected >= cap"),
    ("compartment_caps_swapped", APP + "/thermal.py",
     'return float(van["chilled_cap_kg"])',
     'return float(van["frozen_cap_kg"])'),
    ("ambient_capped", APP + "/thermal.py",
     "    if temp_class == \"frozen\":\n        return float(van[\"frozen_cap_kg\"])\n    return None",
     "    if temp_class == \"frozen\":\n        return float(van[\"frozen_cap_kg\"])\n    return 0.0"),
    ("cap_epsilon_huge", APP + "/thermal.py",
     "EPSILON = 1e-9",
     "EPSILON = 100.0"),
    ("duplicate_replay_rejected", APP + "/cargo_packer.py",
     "                    if existing[\"van_id\"] == van_id:\n                        return 201, {",
     "                    if existing[\"van_id\"] == van_id:\n                        return 409, {"),
    ("cross_van_duplicate_allowed", APP + "/cargo_packer.py",
     "                    return ParcelConflict(",
     "                    return 201, {\"parcel_id\": parcel[\"parcel_id\"], \"van_id\": van_id} or ParcelConflict("),
    ("unknown_van_status", APP + "/errors.py",
     "class UnknownVan(DomainError):\n    code = \"unknown_van\"\n    status = 404",
     "class UnknownVan(DomainError):\n    code = \"unknown_van\"\n    status = 200"),
    ("webhook_boundary_exclusive", APP + "/closure_webhooks.py",
     "webhook_sent = delta >= WEBHOOK_MIN_DELTA_MIN",
     "webhook_sent = delta > WEBHOOK_MIN_DELTA_MIN"),
    ("webhook_threshold_raised", APP + "/closure_webhooks.py",
     "WEBHOOK_MIN_DELTA_MIN = 5.0",
     "WEBHOOK_MIN_DELTA_MIN = 13.0"),
    ("delta_sign_flipped", APP + "/closure_webhooks.py",
     "return round_minutes(float(new_minutes) - float(old_minutes))",
     "return round_minutes(float(old_minutes) - float(new_minutes))"),
    ("revision_not_recorded", APP + "/closure_webhooks.py",
     "stored, _created = self._revisions.append(revision)",
     "stored = revision"),
    ("revision_id_constant", APP + "/closure_webhooks.py",
     '"revision_id": "rev-" + str(closure_id),',
     '"revision_id": "rev-constant",'),
    ("webhook_always_fires", APP + "/closure_webhooks.py",
     "webhook_sent = delta >= WEBHOOK_MIN_DELTA_MIN",
     "webhook_sent = True"),
    ("detour_path_reversed", APP + "/closure_webhooks.py",
     '"path": list(new_path),\n            "webhook_sent": webhook_sent,',
     '"path": list(reversed(new_path)),\n            "webhook_sent": webhook_sent,'),
    ("blocked_edge_ignored", APP + "/router.py",
     "if edge_key(node, neighbour) in blocked:",
     "if False and edge_key(node, neighbour) in blocked:"),
    ("travel_minutes_inflated", APP + "/router.py",
     "return dist[dest], path",
     "return dist[dest] + 1.0, path"),
    ("manifest_order_reversed", APP + "/manifest.py",
     "for parcel in parcels:\n        entries.append(ordered_subset(parcel, MANIFEST_PARCEL_KEYS))",
     "for parcel in reversed(parcels):\n        entries.append(ordered_subset(parcel, MANIFEST_PARCEL_KEYS))"),
    ("manifest_total_halved", APP + "/manifest.py",
     '"total_weight_kg": round_weight(total),',
     '"total_weight_kg": round_weight(total / 2),'),
    ("manifest_count_off_by_one", APP + "/manifest.py",
     '"parcel_count": len(entries),',
     '"parcel_count": len(entries) + 1,'),
    ("alerts_not_stored", APP + "/api.py",
     'added = self._alert_store.record(plan["alerts"])',
     "added = self._alert_store.record([])"),
    ("no_route_status_ok", APP + "/errors.py",
     "class NoRoute(DomainError):\n    code = \"no_route\"\n    status = 422",
     "class NoRoute(DomainError):\n    code = \"no_route\"\n    status = 200"),
    ("seed_parcel_count_changed", APP + "/seed_data.py",
     "PARCEL_COUNT = 900",
     "PARCEL_COUNT = 800"),
    ("manifest_unknown_van_ok", APP + "/api.py",
     "        if self._packer.van(van_id) is None:\n            return unknown_van_pair(van_id)\n        parcels = self._packer.parcels_for(van_id)",
     "        parcels = self._packer.parcels_for(van_id)"),
    ("plan_order_not_returned", APP + "/api.py",
     '"order": plan["order"],',
     '"order": list(reversed(plan["order"])),'),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()
    results = []
    for name, rel, old, new in MUTANTS:
        tmp, case = make_case("reference")
        try:
            target = case / rel
            text = target.read_text(encoding="utf-8")
            if old not in text:
                results.append({
                    "mutant": name, "killed": False,
                    "detail": "pattern not found in %s" % rel,
                })
                print("mutant %s pattern missing" % name)
                continue
            target.write_text(text.replace(old, new, 1), encoding="utf-8")
            rc, _output, seconds = run_behaviour(case)
            killed = rc != 0
            results.append({
                "mutant": name, "killed": killed,
                "exit_code": rc, "seconds": round(seconds, 3),
            })
            print("mutant %s %s" % (name, "killed" if killed else "SURVIVED"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    total = len(results)
    killed = sum(1 for r in results if r["killed"])
    rate = killed / total if total else 0.0
    report = {
        "mutants_total": total,
        "mutants_killed": killed,
        "kill_rate": round(rate, 4),
        "kill_rate_percent": round(rate * 100, 2),
        "results": results,
    }
    out_dir = Path(args.out_dir) if args.out_dir else Path(__file__).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "mutation_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print("mutation gate killed %d of %d rate %.4f" % (killed, total, rate))
    return 0 if total >= 30 and rate >= 0.95 else 1


if __name__ == "__main__":
    raise SystemExit(main())
