#!/usr/bin/env python3
"""Validate model profiles: schema structure plus cross-field invariants.

Deliberately stdlib-only. `jsonschema` is unavailable to the system Python on
this machine (3.9 with a leaked 3.14 site-packages path), and the NERV image
ships Python 3.9 with no pip, so a validator that needs a package cannot run
where the profiles are meant to be read.

Enforced here:
  - required keys, types, enums, string patterns from model-profile.schema.json
  - invariants JSON Schema cannot express:
      params_active_b <= params_total_b
      local_viable implies resident_bytes_estimate <= 20 GiB card budget
      tokens_per_sec.kind == measured implies measured_at is a date string
      local_viable implies placement.gpus <= cluster GPU count (3)

Usage: python3 validate_profile.py [profile.json ...]
Exit 0 when every profile passes, 1 otherwise.
"""
import datetime
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "model-profile.schema.json"
CARD_BUDGET_BYTES = 20 * 1024**3
CLUSTER_GPUS = 3

TYPES = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}


def type_ok(value, declared):
    names = declared if isinstance(declared, list) else [declared]
    for name in names:
        py = TYPES.get(name)
        if py is None:
            continue
        if name in ("number",) and isinstance(value, bool):
            continue
        if name == "integer" and isinstance(value, bool):
            continue
        if name == "integer":
            # JSON Schema counts numeric values with no fractional part (1.0, 1e0)
            # as integers; json.loads turns them into floats.
            if isinstance(value, int) or (isinstance(value, float) and value.is_integer()):
                return True
            continue
        if isinstance(value, py):
            return True
    return False


def check_node(value, spec, path, errors):
    if "enum" in spec:
        if value not in spec["enum"]:
            errors.append(f"{path}: {value!r} not in {spec['enum']}")
        return
    declared = spec.get("type")
    if declared and not type_ok(value, declared):
        errors.append(f"{path}: expected {declared}, got {type(value).__name__}")
        return
    if isinstance(value, str):
        if "minLength" in spec and len(value) < spec["minLength"]:
            errors.append(f"{path}: shorter than {spec['minLength']}")
        if "pattern" in spec and not re.search(spec["pattern"], value):
            errors.append(f"{path}: does not match {spec['pattern']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in spec and value < spec["minimum"]:
            errors.append(f"{path}: below minimum {spec['minimum']}")
        if "exclusiveMinimum" in spec and value <= spec["exclusiveMinimum"]:
            errors.append(f"{path}: not above {spec['exclusiveMinimum']}")
        if "maximum" in spec and value > spec["maximum"]:
            errors.append(f"{path}: above maximum {spec['maximum']}")
    if isinstance(value, dict):
        props = spec.get("properties", {})
        for key in spec.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required key {key!r}")
        if spec.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}: unexpected key {key!r}")
        for key, sub in props.items():
            if key in value:
                check_node(value[key], sub, f"{path}.{key}", errors)
    if isinstance(value, list) and "items" in spec:
        for i, item in enumerate(value):
            check_node(item, spec["items"], f"{path}[{i}]", errors)


def is_iso_date(value):
    """True for a complete, calendar-valid YYYY-MM-DD string."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def cross_field_errors(profile):
    errs = []
    total = profile.get("params_total_b")
    active = profile.get("params_active_b")
    if isinstance(total, (int, float)) and isinstance(active, (int, float)):
        if active > total * 1.0001:
            errs.append(f"params_active_b {active} exceeds params_total_b {total}")
    if profile.get("local_viable"):
        resident = profile.get("resident_bytes_estimate", 0)
        if isinstance(resident, (int, float)) and resident > CARD_BUDGET_BYTES:
            errs.append(
                f"local_viable true but resident_bytes_estimate {resident} exceeds "
                f"the {CARD_BUDGET_BYTES} byte card budget"
            )
        placement = profile.get("placement")
        gpus = placement.get("gpus", 0) if isinstance(placement, dict) else 0
        if isinstance(gpus, (int, float)) and gpus > CLUSTER_GPUS:
            errs.append(f"local_viable true but placement.gpus {gpus} exceeds {CLUSTER_GPUS}")
    tps = profile.get("tokens_per_sec")
    tps = tps if isinstance(tps, dict) else {}
    if tps.get("kind") == "measured":
        when = tps.get("measured_at")
        if not is_iso_date(when):
            errs.append("tokens_per_sec.kind measured requires measured_at as YYYY-MM-DD")
    return errs


def validate(path, schema):
    profile = json.loads(Path(path).read_text())
    errors = []
    check_node(profile, schema, "$", errors)
    if isinstance(profile, dict):
        errors.extend(cross_field_errors(profile))
    return errors


def main(argv):
    schema = json.loads(SCHEMA_PATH.read_text())
    targets = argv or [str(HERE / "model-profile.example.json")]
    failed = 0
    for path in targets:
        try:
            errors = validate(path, schema)
        except json.JSONDecodeError as exc:
            print(f"FAIL {path}\n  not valid JSON: {exc}")
            failed += 1
            continue
        if errors:
            failed += 1
            print(f"FAIL {path}")
            for err in errors:
                print(f"  {err}")
        else:
            print(f"OK   {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
