"""Dual temperature compartment accounting.

Chilled cargo rides at 2 to 8 degrees and frozen cargo at minus 18.
Each compartment has its own kilogram cap per van, and the two caps
are independent: chilled weight never consumes frozen capacity and
the reverse also holds. Ambient cargo is limited by neither cap.
These pure functions are the single definition of compartment load,
shared by the packer, the health surface, and the audit tooling.
"""

from app.serialization import round_weight

COMPARTMENTS = ("ambient", "chilled", "frozen")
THERMAL_COMPARTMENTS = ("chilled", "frozen")
EPSILON = 1e-9


def compartment_totals(parcels, van_id=None):
    """Sum weight per compartment, optionally for one van only."""
    totals = {name: 0.0 for name in COMPARTMENTS}
    for parcel in parcels:
        if van_id is not None and parcel["van_id"] != van_id:
            continue
        totals[parcel["temp_class"]] += float(parcel["weight_kg"])
    return {name: round_weight(value) for name, value in totals.items()}


def cap_for(van, temp_class):
    if temp_class == "chilled":
        return float(van["chilled_cap_kg"])
    if temp_class == "frozen":
        return float(van["frozen_cap_kg"])
    return None


def headroom_kg(van, parcels, temp_class):
    """Free kilograms in one compartment; None for ambient cargo."""
    cap = cap_for(van, temp_class)
    if cap is None:
        return None
    loaded = compartment_totals(parcels, van["van_id"])[temp_class]
    return round_weight(cap - loaded)


def would_exceed(van, parcels, candidate):
    """True when accepting candidate pushes its compartment over cap.

    A load exactly at cap is legal, so the comparison is strictly
    greater than the cap, with a small epsilon guarding float noise
    from repeated addition of decimal weights.
    """
    temp_class = candidate["temp_class"]
    cap = cap_for(van, temp_class)
    if cap is None:
        return False
    loaded = compartment_totals(parcels, van["van_id"])[temp_class]
    projected = loaded + float(candidate["weight_kg"])
    return projected > cap + EPSILON


def utilisation(van, parcels):
    """Per compartment load fraction, for health and capacity reports."""
    totals = compartment_totals(parcels, van["van_id"])
    report = {}
    for name in THERMAL_COMPARTMENTS:
        cap = cap_for(van, name)
        report[name] = {
            "loaded_kg": totals[name],
            "cap_kg": cap,
            "headroom_kg": round_weight(cap - totals[name]),
            "fraction": round(totals[name] / cap, 4) if cap else 0.0,
        }
    report["ambient"] = {"loaded_kg": totals["ambient"]}
    return report
