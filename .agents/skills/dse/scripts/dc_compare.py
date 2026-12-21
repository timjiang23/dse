"""Read one private four-cell comparison from stdin. No files or network."""
import json
import math
import sys


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("expected a finite number")
    return value


def cell(data):
    for key in ("design", "flow"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError("missing design or flow identifier")
    timing = data["setup_ps"]
    if not isinstance(timing, dict) or "global" not in timing:
        raise ValueError("missing global setup slack")
    for value in timing.values():
        number(value)
    if data.get("area") is not None and number(data["area"]) <= 0:
        raise ValueError("area must be positive")
    return data


def compare(pair):
    sides = ("proxy", "dc")
    versions = ("base", "candidate")
    rows = {s: [cell(pair[s][v]) for v in versions] for s in sides}
    for a, b in rows.values():
        if a["flow"] != b["flow"]:
            raise ValueError("flow mismatch within a side")
    for p, d in zip(*rows.values()):
        if p["design"] != d["design"]:
            raise ValueError("design mismatch across sides")

    keys = [set(c["setup_ps"]) for row in rows.values() for c in row]
    shared = set.intersection(*keys)
    result = {"unpaired_groups": sorted(set.union(*keys) - shared)}
    for side, (a, b) in rows.items():
        setup = {k: number(b["setup_ps"][k] - a["setup_ps"][k]) for k in shared}
        area = None
        if a.get("area") is not None and b.get("area") is not None:
            area = number(100 * (b["area"] - a["area"]) / a["area"])
        result[side] = {"delta_setup_ps": setup, "delta_area_pct": area}
    proxy, dc = (result[s]["delta_setup_ps"] for s in sides)
    result["dc_minus_proxy_ps"] = {k: number(dc[k] - proxy[k]) for k in shared}
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(compare(json.load(sys.stdin)), sort_keys=True, allow_nan=False))
    except (KeyError, ValueError, TypeError, OverflowError):
        sys.exit("Uncalibrated: check four cells, matching designs, fixed flows and units.")
