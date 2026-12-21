"""Evaluate an RTL directory with an ORFS synthesis config and public testbench."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys

from metrics import reports, require, score, wave

HERE = Path(__file__).resolve().parent


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for data in iter(lambda: f.read(1 << 20), b""):
            h.update(data)
    return h.hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def tool(env, var, default):
    name = env.get(var, str(default))
    found = shutil.which(name, path=env.get("PATH"))
    require(found, f"missing {var}: {name}")
    return str(Path(found).absolute())


def summary(log):
    require(not re.search(r"^(?:ERROR|FATAL):", log, re.M), "simulation reported an error")
    lines = [s[9:] for s in log.splitlines() if s.startswith("RTL_EVAL ")]
    require(len(lines) == 1, "testbench must emit one RTL_EVAL JSON line")
    data = json.loads(lines[0])
    require(isinstance(data, dict) and data.get("pass") is True, "testbench did not pass")
    require(isinstance(data.get("workload"), str) and data["workload"], "missing workload ID")
    for name in ("cycles", "completed"):
        require(type(data.get(name)) is int and data[name] > 0, f"invalid {name}")
    for name, value in data.get("metrics", {}).items():
        require(type(value) in (int, float) and math.isfinite(value), f"invalid {name}")
    return data


class Run:
    def __init__(self, args):
        self.args = args
        self.out = args.out.resolve()
        self.out.mkdir(parents=True, exist_ok=False)
        self.data = {"schema": 1, "eligible": False, "status": "failed",
                     "role": "reference" if args.reference else "candidate", "commands": []}
        self.env = {k: v for k, v in os.environ.items() if k in (
            "PATH", "HOME", "LD_LIBRARY_PATH", "PYTHONPATH", "VERILATOR_ROOT",
            "YOSYS_DATDIR", "YOSYS_EXE", "OPENSTA_EXE", "ORFS_ROOT", "TCL_LIBRARY")}
        self.env.update(LC_ALL="C", PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1")

    def run(self, name, command, extra=None):
        argv = list(map(str, command))
        rec = {"step": name, "argv": argv, "exit": None}
        self.data["commands"].append(rec)
        log = self.out / (name + ".log")
        with log.open("w") as f:
            proc = subprocess.Popen(argv, cwd=self.out, env={**self.env, **(extra or {})},
                                    stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                rec["exit"] = proc.wait(timeout=self.args.timeout)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                raise ValueError(f"{name} timeout, see {log}")
        require(rec["exit"] == 0, f"{name} failed, see {log}")
        return log.read_text(errors="replace")

    def evaluate(self):
        a, out, env, data = self.args, self.out, self.env, self.data
        cfg = json.loads(a.config.read_text())
        require(isinstance(cfg, dict), "expected a JSON configuration")
        unknown = set(cfg) - {"design_config", "tb_files", "scope", "clock", "period_ps",
                              "weights", "limits", "replay", "plusargs", "fixed_files", "cell_models"}
        require(not unknown, f"unknown settings: {sorted(unknown)}")
        period = cfg["period_ps"]
        require(self.args.timeout > 0, "timeout must be positive")
        require(type(period) is int and period > 0 and period % 2 == 0, "expected even period_ps")
        scope = cfg["scope"]
        require(re.fullmatch(r"\w+/\w+", scope), "scope must be testbench/instance")
        replay = cfg.get("replay", "fixed")
        require(replay in ("fixed", "closed_loop"), "invalid replay policy")
        require(env.get("ORFS_ROOT"), "set ORFS_ROOT to the ORFS repository")
        root = Path(env["ORFS_ROOT"]).resolve()
        flow = root / "flow"
        require((flow / "Makefile").is_file(), "set ORFS_ROOT to the ORFS repository")
        rtl = a.rtl.resolve(strict=True)
        design = (a.config.parent / cfg["design_config"]).resolve(strict=True)
        for p in (root, out, rtl, design, HERE):
            require(re.fullmatch(r"[-+./_a-zA-Z0-9]+", str(p)), f"unsupported Make path: {p}")
        require(rtl.is_dir() and rtl != out and rtl not in out.parents, "use separate RTL/output dirs")
        yosys = tool(env, "YOSYS_EXE", root / "tools/install/yosys/bin/yosys")
        sta = tool(env, "OPENSTA_EXE", root / "tools/install/OpenROAD/bin/sta")
        env.update(YOSYS_EXE=yosys, OPENSTA_EXE=sta, RTL_EVAL_PERIOD_PS=str(period))
        versions = {}
        for name, exe, flag in (("yosys", yosys, "-V"), ("sta", sta, "-version"),
                                ("iverilog", "iverilog", "-V"), ("vvp", "vvp", "-V"),
                                ("verilator", "verilator", "--version")):
            versions[name] = self.run("version-" + name, [exe, flag]).splitlines()[0]
        if (root / ".git").exists():
            data["orfs_commit"] = self.run("revision", ["git", "-C", root, "rev-parse", "HEAD"]).strip()
        make = ["make", "-C", flow, f"DESIGN_CONFIG={design}", f"WORK_HOME={out}",
                f"RTL_DIR={rtl}", f"RTL_EVAL_PERIOD_PS={period}", "FLOW_VARIANT=eval",
                "NUM_CORES=1", f"PYTHON_EXE={sys.executable}"]
        self.run("resolve", [*make, "-f", "Makefile", "-f", HERE / "resolve.mk", "rtl-eval-settings"])
        settings = dict(line.split("=", 1) for line in (out / "settings.txt").read_text().splitlines())
        top = settings["DESIGN_NAME"]
        require(re.fullmatch(r"[A-Za-z_]\w*", top), "unsupported top module name")
        net = Path(settings["RESULTS_DIR"]) / "1_2_yosys.v"
        stats = Path(settings["REPORTS_DIR"]) / "synth_stat.txt"
        require(all(out in f.resolve().parents for f in (net, stats)), "ORFS WORK_HOME escaped")
        libs = [(flow / p).resolve(strict=True) for p in settings["LIB_FILES"].split()]
        sdc = (flow / settings["SDC_FILE"]).resolve(strict=True)
        sources = [(flow / p).resolve(strict=True) for p in settings["VERILOG_FILES"].split()]
        require(libs, "ORFS resolved no LIB_FILES")
        require(sources and all(rtl in f.parents for f in sources),
                "VERILOG_FILES must resolve inside --rtl")
        inc = [(flow / p).resolve(strict=True) for p in settings["VERILOG_INCLUDE_DIRS"].split()]
        require(all(p == rtl or rtl in p.parents for p in inc), "keep RTL includes under --rtl")
        defines = settings["VERILOG_DEFINES"].split()
        require(all(d.startswith("-D") for d in defines), "use -DNAME[=value] defines")
        params = settings["VERILOG_TOP_PARAMS"].split()
        require(len(params) % 2 == 0, "expected name/value pairs in VERILOG_TOP_PARAMS")
        params = [f"{k}={v}" for k, v in zip(params[::2], params[1::2])]
        tb, models, fixed = [[(a.config.parent / p).resolve(strict=True) for p in cfg.get(key, [])]
                             for key in ("tb_files", "cell_models", "fixed_files")]
        require(tb, "missing self-checking testbench")
        for path in [*sources, *libs, *inc, *models, *tb, sdc]:
            require(re.fullmatch(r"[-+./_a-zA-Z0-9]+", str(path)), f"unsupported input path: {path}")
        # Hash flow and public evaluation inputs, leaving only the agent RTL mutable.
        common = [a.config.resolve(), design, sdc, *tb, *libs, *models, *fixed, flow / "Makefile",
                  flow / "platforms" / settings["PLATFORM"] / "config.mk"]
        common += sorted(p for p in (flow / "scripts").rglob("*") if p.is_file()
                         and p.suffix in (".py", ".tcl", ".v", ".mk", ".yaml", ".script", ".sh"))
        common += sorted(p for p in HERE.iterdir() if p.suffix in (".py", ".mk", ".tcl"))
        if (flow / "settings.mk").exists():
            common.append(flow / "settings.mk")
        for key in ("SYNTH_SCRIPT", "ADDER_MAP_FILE", "LATCH_MAP_FILE", "CLKGATE_MAP_FILE"):
            if settings[key]:
                common.append(flow / settings[key])
        config = {k: v.replace(str(rtl), "@RTL").replace(str(root), "@ORFS")
                  for k, v in settings.items() if k not in ("RESULTS_DIR", "REPORTS_DIR", "VERILOG_FILES")}
        hashes = [sha(p) for p in common]
        binaries = [Path(yosys), Path(sta), Path(yosys).with_name("yosys-abc")]
        binaries.extend(Path(shutil.which(n, path=env["PATH"])) for n in ("verilator", "iverilog", "vvp"))
        data["binaries"] = {p.name: sha(p) for p in binaries if p.is_file()}
        contract = {"tools": versions, "settings": config, "files": hashes,
                    "binaries": data["binaries"], "orfs": data.get("orfs_commit")}
        fingerprint = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
        data.update(tools=versions, contract=fingerprint, platform=settings["PLATFORM"], top=top,
                    corner=settings["CORNER"], clock_period_ps=period,
                    liberty=[str(p) for p in libs], files={str(p): v for p, v in zip(common, hashes)},
                    rtl_order=[str(p.relative_to(rtl)) for p in sources])

        def rtl_files():
            return {str(p.relative_to(rtl)): sha(p) for p in sorted(rtl.rglob("*")) if p.is_file()}
        data["rtl_sha256"] = rtl_files()
        base = None
        if a.baseline:
            base_bytes = a.baseline.read_bytes()
            base = json.loads(base_bytes)
            require(base["role"] == "reference" and base["status"] == "measured"
                    and base["contract"] == fingerprint, "incompatible reference or evaluation contract")
            data["baseline_sha256"] = hashlib.sha256(base_bytes).hexdigest()
        flags = [*defines, *(f"-I{p}" for p in inc)]
        lint = ["verilator", "--lint-only", "--sv", "-Wall", "--top-module", top,
                *flags, *(f"-G{p}" for p in params), *sources]
        require("%Warning" not in self.run("lint", lint), "strict lint failed")
        plus = cfg.get("plusargs", [])
        require(all(re.fullmatch(r"\+[A-Za-z_]\w*(=[-+\w.]+)?", p) and
                    p.split("=")[0] not in ("+period_ps", "+gate") for p in plus), "bad plusargs")

        overrides = []
        if params:
            # Icarus -P only affects roots. Apply the same parameters to the DUT instance.
            statements = [f"defparam {scope.replace('/', '.')}.{p};" for p in params]
            (out / "params.sv").write_text("module rtl_eval_params;\n" +
                                          "\n".join(statements) + "\nendmodule\n")
            overrides = ["-s", "rtl_eval_params", "params.sv"]

        def simulate(kind, files):
            gate = kind == "gate"
            self.run(kind + "-compile", ["iverilog", "-g2012", "-s", scope.split("/")[0],
                     "-o", kind + ".vvp", *flags, *(["-DPOST_MAP"] if gate else overrides), *files, *tb])
            build = (out / (kind + "-compile.log")).read_text(errors="replace")
            require("defparam" not in build.lower(), "parameter override failed")
            return summary(self.run(kind, ["vvp", kind + ".vvp", f"+period_ps={period}",
                                           *plus, *(["+gate"] if gate else [])]))

        data["rtl_test"] = simulate("rtl", sources)
        self.run("synth", [*make, net])
        data.update(netlist=str(net.relative_to(out)), net_sha256=sha(net))
        if models:
            gate_sources = [net, *models]
        else:
            # Flatten only the simulation copy. STA always uses the actual ORFS mapping.
            script = [f"read_verilog {net}"]
            script += [f"read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch {p}"
                       for p in libs]
            script += [f"hierarchy -check -top {top}", "proc", f"setattr -set keep 1 {top}/w:*",
                       "flatten", "opt_clean -purge", "write_verilog -noattr -norename sim.v"]
            (out / "model.ys").write_text("\n".join(script) + "\n")
            self.run("model", [yosys, "-Q", "-s", "model.ys"])
            gate_sources = ["sim.v"]
        vcd = out / "activity.vcd"
        require(not vcd.exists(), "activity.vcd must only be emitted in gate simulation")
        test = data["gate_test"] = simulate("gate", gate_sources)
        require(test == data["rtl_test"], "RTL/gate summary mismatch")
        net_text = net.read_text()
        require(len(re.findall(r"^module ", net_text, re.M)) == 1,
                "expected a flattened ORFS netlist")
        inputs = set(re.findall(r"^\s*input\s+(?:\[[^]]+\]\s+)?(\w+);", net_text, re.M))
        require(len(inputs) == len(re.findall(r"^\s*input\s+", net_text, re.M)),
                "unsupported mapped input declaration")
        activity = data["activity"] = wave(vcd, scope, cfg["clock"], inputs, test["cycles"], period)
        activity["vcd_sha256"] = sha(vcd)
        if base:
            require(test["workload"] == base["gate_test"]["workload"], "workload mismatch")
            require(test["completed"] == base["gate_test"]["completed"], "completed count mismatch")
            if replay == "fixed":
                require(activity["input_sha256"] == base["activity"]["input_sha256"] and
                        test["cycles"] == base["gate_test"]["cycles"], "input replay mismatch")
        report = self.run("sta", [sta, "-no_init", "-exit", HERE / "measure.tcl"],
                          {"EVAL_LIBS": " ".join(map(str, libs)), "EVAL_NET": str(net),
                           "EVAL_TOP": top, "EVAL_SDC": str(sdc), "EVAL_SCOPE": scope})
        metrics, coverage = reports(stats.read_text(), report, period, settings["PLATFORM"])
        activity.update(coverage)
        metrics["throughput"] = test["completed"] / test["cycles"]
        metrics["energy_pj"] = metrics["power_mw"] * period / 1000 / metrics["throughput"]
        extras = test.get("metrics", {})
        require(not set(extras).intersection(metrics), "testbench cannot replace measured PPA")
        metrics.update(extras)
        points, failures = score(metrics, base["metrics"] if base else metrics,
                                 cfg["weights"], cfg.get("limits", {}))
        require("%Warning" not in self.run("lint-final", lint), "final lint failed")
        if a.baseline:
            require(data["baseline_sha256"] == sha(a.baseline), "baseline changed during measurement")
        require(data["rtl_sha256"] == rtl_files() and data["net_sha256"] == sha(net)
                and hashes == [sha(p) for p in common], "inputs changed during measurement")
        data.update(status="measured", metrics=metrics, score=points, eligible=not failures,
                    reject=failures, replay=replay, weights=cfg["weights"], limits=cfg.get("limits", {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--rtl", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="new, unique output directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reference", action="store_true")
    mode.add_argument("--baseline", type=Path, help="reference measure.json")
    parser.add_argument("--timeout", type=int, default=900, help="timeout per command in seconds")
    args = parser.parse_args()
    try:
        run = Run(args)
    except OSError as exc:
        parser.error(str(exc))
    try:
        run.evaluate()
    except (ValueError, KeyError, OSError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        run.data.update(error=str(exc))
    write(run.out / "measure.json", run.data)
    print(json.dumps({k: run.data.get(k) for k in
                      ("status", "eligible", "reject", "error", "score", "metrics")}, ensure_ascii=False))
    return 1 if "error" in run.data else 0 if run.data["eligible"] else 2


if __name__ == "__main__":
    sys.exit(main())
