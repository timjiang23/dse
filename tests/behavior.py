"""Print exactly one turn for an isolated model session. Never read the rubrics."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def first(suite, key):
    case = suite["tests"][key]
    return "\n\n".join((suite["common_prefix"], case["prompt"], case["input"]))


def follow(case, reply, dest):
    if len(case["follow_ups"]) != 1:
        raise ValueError("no second turn")
    content = reply.read_bytes()
    if not content.decode("utf-8").strip():
        raise ValueError("empty first answer")
    # No overwrite or reserialization of the model response.
    with dest.open("xb") as f:
        f.write(content)
    print("sealed sha256", hashlib.sha256(content).hexdigest(), file=sys.stderr)
    return case["follow_ups"][0]


def main():
    suite = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=suite["tests"])
    parser.add_argument("--follow", type=Path, nargs=2, metavar=("FIRST_REPLY", "NEW_ARCHIVE"))
    args = parser.parse_args()
    try:
        if args.follow:
            message = follow(suite["tests"][args.case], *args.follow)
        else:
            message = first(suite, args.case)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.write(message)


if __name__ == "__main__":
    main()
