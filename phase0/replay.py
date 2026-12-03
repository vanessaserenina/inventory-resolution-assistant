"""Print only the requested evidence prefix. This reader never opens an answer key."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEV = ROOT / "development"
BENCH = ROOT / "benchmark/v1"
RUNNER = BENCH / "runner"


def read(path):
    return json.loads(path.read_bytes())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def catalog(folder):
    sources = {}
    for path in sorted((folder / "exports").glob("*.csv")):
        with path.open(encoding="utf8", newline="") as stream:
            for row_number, row in enumerate(csv.DictReader(stream), 2):
                ref = row["source_id"] + "@" + row["version"]
                check(ref not in sources, f"Duplicate source version {ref}")
                sources[ref] = dict(adapter=path.stem, export=path.name, row=row_number, fields=row)
    return sources


def snapshot(thread, sources, through):
    events = thread["events"]
    check(1 <= through <= len(events), "Event outside thread")
    records = {}
    for event in events[:through]:
        for ref in event["source_refs"]:
            record = sources[ref]
            check(record["fields"]["account"] == thread["account"], f"Scope violation {ref}")
            records[ref] = record
    return dict(thread_id=thread["thread_id"], account=thread["account"],
                messages=events[:through], records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=["development", "benchmark"])
    parser.add_argument("thread")
    parser.add_argument("through", type=int)
    args = parser.parse_args()
    folder = DEV if args.suite == "development" else RUNNER
    paths = {p.stem: p for p in (folder / "threads").glob("*.json")}
    path = paths[args.thread]
    if args.suite == "development":
        manifest = read(DEV / "manifest.json")
        for relative, expected in manifest["files"].items():
            check(digest(DEV / relative) == expected, f"Development manifest mismatch: {relative}")
    print(json.dumps(snapshot(read(path), catalog(folder), args.through), indent=2))

