"""Canonical serialisation helpers shared by every layer.

Rounding, copying, and JSON encoding rules are defined once here so a
value written to Postgres, cached in Redis, returned over HTTP, and
hashed for a checkpoint is byte identical in each place. That property
is what makes replay comparisons and checksum manifests meaningful.
"""

import copy
import hashlib
import json

MINUTES_PLACES = 3
WEIGHT_PLACES = 3


def round_minutes(value):
    return round(float(value), MINUTES_PLACES)


def round_weight(value):
    return round(float(value), WEIGHT_PLACES)


def deep_copy(value):
    return copy.deepcopy(value)


def canonical_json(value):
    """Encode with sorted keys and tight separators, deterministically."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def pretty_json(value):
    return json.dumps(value, indent=2, sort_keys=True)


def parse_json(text):
    if isinstance(text, (bytes, bytearray)):
        text = text.decode("utf-8")
    return json.loads(text)


def digest_of(value):
    """SHA-256 of the canonical encoding, used for seed manifests."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def ordered_subset(record, keys):
    """Copy exactly the named keys, in the named order, from a record."""
    return {key: record[key] for key in keys}


def float_or_none(value):
    if value is None:
        return None
    return float(value)
