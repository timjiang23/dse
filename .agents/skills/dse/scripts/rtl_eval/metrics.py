"""ORFS/OpenSTA report readers and public relative scoring. No policy for choosing RTL."""
import hashlib
import math
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def score(metrics, base, weights, limits):
    """Signed weights. Positive rewards larger values. Gate failures remain diagnostic."""
    require(isinstance(weights, dict) and weights, "define nonempty weights")
    total = 0
    parts = {}
    for key, weight in weights.items():
        require(type(weight) in (float, int) and math.isfinite(weight) and weight,
                f"invalid weight: {key}")
        require(positive(metrics[key]) and positive(base[key]), f"nonpositive metric: {key}")
        total += abs(weight)
        parts[key] = weight * math.log(metrics[key] / base[key])
    errors = [k for k in ("setup_ns", "hold_ns") if metrics[k] < 0]
    for key, bounds in limits.items():
        require(isinstance(bounds, dict) and bounds, f"invalid limits for {key}")
        for rule, bound in bounds.items():
            require(rule in ("min", "max", "min_ratio", "max_ratio"), f"unknown limit: {rule}")
            require(type(bound) in (float, int) and math.isfinite(bound), "invalid bound")
            if rule.endswith("_ratio"):
                require(positive(base[key]), f"invalid ratio reference: {key}")
                bound *= base[key]
            if (metrics[key] < bound if rule.startswith("min") else metrics[key] > bound):
                errors.append(f"{key}.{rule}")
    return 100 * math.exp(sum(parts.values()) / total), errors


def reports(stats, sta, period_ps, platform=""):
    def value(pattern):
        match = re.search(pattern, sta, re.M)
        require(match, "missing OpenSTA report field: " + pattern)
        return match[1]

    diagnostics = re.findall(r"^\s*((?:Warning|Error)(?: \d+)?:.*)$", sta, re.M)
    # ORFS asap7/liberty_suppressions.tcl documents intentional CON -> SN arcs.
    # Keep even those lines in sta.log, and reject every other diagnostic.
    for line in diagnostics:
        require(platform == "asap7" and re.fullmatch(
            r"Warning 1212: .*/asap7sc7p5t_SIMPLE_\S+\.lib(?:\.gz)? line \d+, timing group from output port\.",
            line), "OpenSTA diagnostic: " + line)
    unit = value(r"^\s*time\s+1(ns|ps)\s*$")
    ns = {"ns": 1, "ps": 0.001}[unit]
    period = float(value(r"^EVAL_PERIOD\s+(\S+)")) * ns
    require(math.isclose(period * 1000, period_ps, abs_tol=0.001), "SDC and simulation clock differ")
    data = {}
    for name, label in [("setup_ns", "worst slack max"), ("hold_ns", "worst slack min"),
                        ("setup_tns_ns", "tns max"), ("hold_tns_ns", "tns min")]:
        data[name] = float(value("^" + label + r"\s+(\S+)")) * ns
    data["period_ns"] = period - data["setup_ns"]
    areas = re.findall(r"Chip area for (?:top )?module .*?:\s*([0-9.]+)", stats)
    require(areas and "unknown area" not in stats.lower(), "missing or incomplete ORFS cell area")
    data["area_um2"] = float(areas[-1])
    pins = int(value(r"^vcd\s+(\d+)"))
    unannotated = int(value(r"^unannotated\s+(\d+)"))
    require(pins > 0 and not unannotated, "insufficient VCD annotation")
    require("Power (Watts)" in sta, "unknown power unit")
    power = value(r"^Total\s+(.+)$").split()
    for i, key in enumerate(("internal_mw", "switching_mw", "leakage_mw", "power_mw")):
        data[key] = 1000 * float(power[i])
    require(all(math.isfinite(v) for v in data.values()), "non-finite STA measurement")
    require(all(positive(data[k]) for k in ("area_um2", "period_ns", "power_mw")), "invalid PPA")
    return data, {"annotated": pins, "unannotated": unannotated, "library_notes": len(diagnostics)}


def wave(path, scope, clock, inputs, cycles, period_ps):
    """Audit the DUT window and hash top-level inputs independently of VCD identifier order."""
    stack, symbols, events = [], {}, []
    timestamps = []
    first = now = None
    stream = hashlib.sha256()
    seen = set()
    header = ""
    with path.open("rb") as f:
        for line in f:
            if line.startswith(b"$var "):
                if "/".join(stack) == scope:
                    code, name = line.split()[3:5]
                    symbols[code] = name.decode()
            elif line.startswith(b"$scope "):
                stack.append(line.split()[2].decode())
            elif line.startswith(b"$upscope"):
                stack.pop()
            elif line.startswith(b"$enddefinitions"):
                break
            elif not stack:
                header += line.decode()
        scale = re.search(r"\$timescale\s+(1|10|100)\s*(fs|ps|ns)\s+\$end", header)
        require(scale, "missing VCD timescale")
        factor = int(scale[1]) * {"fs": .001, "ps": 1, "ns": 1000}[scale[2]]
        require(clock in inputs and inputs <= set(symbols.values()), "missing DUT inputs in VCD")
        for line in f:
            if line.startswith(b"#"):
                if events:
                    stream.update("".join(sorted(events)).encode())
                    events.clear()
                now = int(line[1:])
                if first is None:
                    first = now
                continue
            if line[:1] in (b"0", b"1", b"x", b"z"):
                val, code = line[:1], line[1:].strip()
            elif line.startswith(b"b"):
                val, code = line[1:].split()
            else:
                continue
            if code not in symbols:
                continue
            name = symbols[code]
            require(b"x" not in val and b"z" not in val, f"X/Z in VCD at {name}")
            if name in inputs:
                seen.add(name)
                events.append(f"{now-first} {name} {val.decode()}\n")
                if name == clock and val == b"1":
                    timestamps.append(now)
        stream.update("".join(sorted(events)).encode())
    require(first is not None and seen == inputs, "incomplete VCD input activity")
    require((now - first) * factor == cycles * period_ps, "wrong VCD window")
    require(len(timestamps) == cycles and all((b-a)*factor == period_ps
            for a, b in zip(timestamps, timestamps[1:])), "wrong VCD clock")
    return {"cycles": cycles, "input_sha256": stream.hexdigest(), "scope": scope}
