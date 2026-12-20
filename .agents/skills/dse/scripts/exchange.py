"""Parent-operated stage locks and releases for Codex DSE. Python 3.9+."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

REQUIRED = {"share.md", "result.json"}
CANDIDATES = {"candidate.patch", "candidate.txt"}
ALLOWED = REQUIRED | CANDIDATES | {"evidence.txt"}
MAX_BYTES = 4 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_file(path):
    require(not path.is_symlink() and path.is_file(), f"expected a regular file: {path}")
    require(path.stat().st_size <= MAX_BYTES, f"file exceeds 4 MiB: {path}")
    data = path.read_bytes()
    require(b"\0" not in data and data.decode("utf-8").strip(), f"empty or binary: {path}")
    return data


def directory(path):
    require(not path.is_symlink() and path.is_dir(), f"expected a directory: {path}")
    return path


def publish(dest, files):
    """Make the whole snapshot visible at once. Never replace an existing stage."""
    require(not dest.exists() and not dest.is_symlink(), f"already exists: {dest}")
    directory(dest.parent)
    tmp = Path(tempfile.mkdtemp(prefix=".pending-", dir=dest.parent))
    try:
        for name, data in files.items():
            target = tmp / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def check_agents(agents):
    require(isinstance(agents, list), "expected agent list")
    require(len(agents) >= 2 and len(set(agents)) == len(agents), "need distinct agents")
    for name in agents:
        require(re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name), "invalid agent name")


def init(root, rounds, every, agents):
    require(1 <= every < rounds, "need 1 <= every < rounds for an exchange")
    check_agents(agents)
    config = {"agents": agents, "stages": [*range(every, rounds, every), rounds]}
    root.mkdir(parents=True, exist_ok=False)
    for folder in ["locks", "released", *(f"arms/{a}/out" for a in agents)]:
        (root / folder).mkdir(parents=True)
    (root / "run.json").write_bytes(encode(config))
    return config


def packet(path, locked=False):
    names = {p.name for p in directory(path).iterdir()}
    if locked:
        names.remove("lock.json")
    require(REQUIRED <= names <= ALLOWED, f"{path}: need {sorted(REQUIRED)}, allowed {sorted(ALLOWED)}")
    return {name: read_file(path / name) for name in sorted(names)}


def validate(files, config, agent, start, end, passed, selected):
    result = json.loads(files["result.json"])
    require(isinstance(result, dict) and "pick" in result, "missing pick")
    trials = result.get("trials")
    require(isinstance(trials, list) and len(trials) == end - start, "wrong number of trials")
    for i, trial in enumerate(trials, start + 1):
        require(isinstance(trial, dict) and type(trial.get("round")) is int
                and trial["round"] == i, f"expected round {i}")
        parent = trial.get("parent")
        require((type(parent) is int and 0 < parent < i)
                or (isinstance(parent, str) and parent.strip()), f"invalid parent at {i}")
        for key in ("change", "check"):
            require(isinstance(trial.get(key), str) and trial[key].strip(), f"missing {key} at {i}")
        require(type(trial.get("pass")) is bool, f"missing pass boolean at {i}")
        if trial["pass"]:
            passed.add(i)
    feedback = result.get("feedback", {})
    peers = set(config["agents"]) - {agent} if start else set()
    require(isinstance(feedback, dict) and set(feedback) == peers
            and all(isinstance(v, str) and v.strip() for v in feedback.values()),
            f"feedback required from {agent} on {sorted(peers)}")
    pick = result["pick"]
    require(pick is None or (type(pick) is int and pick in passed), "pick must be a passing round or null")
    require(len(CANDIDATES.intersection(files)) == int(pick is not None),
            "include exactly one candidate for a pick, none for null")
    if pick is not None:
        candidate = next(iter(CANDIDATES.intersection(files)))
        signature = (candidate, digest(files[candidate]))
        require(selected.setdefault(pick, signature) == signature, "previous pick changed")
    return pick


def manifest(config, name, end, files, pick):
    return encode({"agent": name, "stage": end, "config": digest(encode(config)),
                   "pick": pick, "files": {k: digest(v) for k, v in files.items()}})


def advance(root, action, stage=None, agent=None):
    config = json.loads(read_file(directory(root) / "run.json"))
    agents, stages = config["agents"], config["stages"]
    check_agents(agents)
    require(isinstance(stages, list) and len(stages) >= 2
            and all(type(n) is int and n > 0 for n in stages)
            and stages == sorted(set(stages)), "invalid stage list")
    require(action in ("lock", "release", "status"), "invalid command")
    require(action != "lock" or agent in agents, "unknown agent")
    locks = directory(root / "locks")
    released = directory(root / "released")
    passed = {a: set() for a in agents}
    selected = {a: {} for a in agents}
    start = 0
    for end in stages:
        snapshots, hashes, picks = {}, {}, {}
        for name in agents:
            path = locks / f"{end}-{name}"
            if not path.exists():
                continue
            files = packet(path, locked=True)
            pick = validate(files, config, name, start, end, passed[name], selected[name])
            record = manifest(config, name, end, files, pick)
            require(record == read_file(path / "lock.json"), f"changed lock: {path}")
            hashes[name], picks[name] = digest(record), pick
            snapshots[name] = files
        final = end == stages[-1]
        dest = released / str(end)
        missing = [a for a in agents if a not in hashes]
        receipt = {"stage": end, "final": final, "locks": hashes, "picks": picks}
        payload = {"receipt.json": encode(receipt)}
        if not final:
            for name, files in snapshots.items():
                payload.update({f"{name}/{k}": v for k, v in files.items()})
        if dest.exists():
            require(not missing, f"missing locks for released stage {end}")
            directory(dest)
            expected = {"receipt.json"} if final else {"receipt.json", *agents}
            require({p.name for p in dest.iterdir()} == expected, f"changed release: {dest}")
            require(read_file(dest / "receipt.json") == payload["receipt.json"], "changed receipt")
            if not final:
                for name in agents:
                    files = packet(dest / name)
                    require(files == snapshots[name],
                            f"changed handoff: {dest / name}")
            start = end
            continue
        require(not any((released / str(n)).exists() for n in stages if n > end),
                "broken release sequence")
        if action == "status":
            return {"next": end, "locked": picks, "waiting_for": missing, "final": final}
        require(stage == end, f"next stage is {end}")
        if action == "lock":
            require(agent in missing, f"{agent} already locked")
            arm = directory(directory(root / "arms") / agent)
            files = packet(directory(arm / "out") / str(end))
            pick = validate(files, config, agent, start, end, passed[agent], selected[agent])
            record = manifest(config, agent, end, files, pick)
            publish(locks / f"{end}-{agent}", {**files, "lock.json": record})
            return {"locked": agent, "stage": end, "pick": pick, "sha256": digest(record)}
        require(not missing, f"waiting for {missing}")
        publish(dest, payload)
        return receipt
    require(action == "status", "run is already sealed")
    return {"sealed": True, "picks": picks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("init", "lock", "release", "status"):
        sub = commands.add_parser(cmd)
        sub.add_argument("run", type=Path)
        if cmd == "init":
            sub.add_argument("--rounds", type=int, default=2)
            sub.add_argument("--every", type=int, default=1)
            sub.add_argument("--agents", nargs="+", default=["a", "b"])
        if cmd in ("lock", "release"):
            sub.add_argument("stage", type=int)
        if cmd == "lock":
            sub.add_argument("agent")
    args = parser.parse_args()
    if args.cmd == "init":
        result = init(args.run, args.rounds, args.every, args.agents)
    else:
        result = advance(args.run, args.cmd, getattr(args, "stage", None), getattr(args, "agent", None))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"dse: {exc}")
