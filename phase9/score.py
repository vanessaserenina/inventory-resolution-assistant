"""Join independently reviewed decisions to complete first-attempt denominators."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from phase0.replay import BENCH, read


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def trace_digest(path):
    # Git checkouts may convert LF to CRLF on Windows.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def validate_review(grade, manifest, digest, attempt, key):
    event = key["first_scored_event"]
    if (grade.get("variant"), grade.get("trace_sha256"), grade.get("attempt"), grade.get("event")) != (
        manifest["variant"], digest, "1", str(event)
    ):
        raise ValueError("Review does not match the variant, trace, attempt and scored event")
    expected = [step["after_event"] for step in key["steps"]]
    steps = attempt["steps"]
    if [step["event"] for step in steps] != expected[:len(steps)]:
        raise ValueError("Invalid event order")
    valid = {step["event"] for step in steps if step["status"] == "completed"
             and step.get("decision") and not step.get("error")
             and all(row["status"] == 200 for row in step["imports"])}
    if int(grade["first_correct"]) and event not in valid:
        raise ValueError("Positive credit requires a completed scored observation")
    if int(grade["whole_sequence"]) and (attempt.get("error") or valid != set(expected)):
        raise ValueError("Sequence credit requires all successful observations")


def summarize(trace, reviews, browser):
    manifest, *runs = records(trace)
    if manifest["suite"] != "benchmark":
        raise ValueError("Expected benchmark observations")
    digest = trace_digest(trace)
    by_id = defaultdict(dict)
    for run in runs:
        group = by_id[run["thread"]]
        if run["attempt"] in group:
            raise ValueError("Duplicate attempt")
        group[run["attempt"]] = run
    with reviews.open(encoding="utf-8-sig", newline="") as f:
        reviewed = list(csv.DictReader(f))
    grades = {r["thread"]:r for r in reviewed}
    keys = {p.stem:read(p) for p in (BENCH/"evaluator/key").glob("*.json")}
    if set(keys) != set(by_id) or set(keys) != set(grades) or len(reviewed) != len(keys):
        raise ValueError("Incomplete or duplicated 24-thread denominator")
    correct = Counter()
    seq = flagged = included = category_hits = 0
    unstable = []
    adapters = defaultdict(list)
    for tid, key in keys.items():
        grade = grades[tid]
        flags = [int(grade[name]) for name in ("first_correct","whole_sequence","avoidable")]
        if any(f not in (0,1) for f in flags) or flags[1]>flags[0]:
            raise ValueError("Invalid review")
        correct[key["category"]] += flags[0]
        seq += flags[1]
        flagged += flags[2]
        attempts = by_id[tid]
        if set(attempts) != {1,2,3}:
            raise ValueError("Missing reset")
        validate_review(grade, manifest, digest, attempts[1], key)
        steps = attempts[1]["steps"]
        if steps:
            first = steps[0]
            invoice = "INV-"+tid
            candidates = {c["handle"] for c in first["shortlist"]["candidates"]}
            included += invoice in candidates
            category_hits += any(c["category"]==key["category"].replace("pricing","price")
                                 and c["handle"]==invoice for c in (first["decision"] or {}).get("claims",[]))
        for step in steps:
            for row in step["imports"]:
                adapters[row["adapter"]].append(row)
        if key["repeat_three"]:
            signatures = [json.dumps([(s["status"],s["decision"]) for s in r["steps"]],sort_keys=True)
                          for r in attempts.values()]
            if len(set(signatures))>1:
                unstable.append(tid)
    times = records(browser) if browser else []
    if any(t.get("variant", manifest["variant"]) != manifest["variant"] for t in times):
        raise ValueError("Browser variant does not match the trace")
    if browser and (set(t["thread"] for t in times)!=set(keys) or len(times)!=len(keys)):
        raise ValueError("Incomplete latency denominator")
    return dict(variant=manifest["variant"], per_category=dict(correct),correct=sum(correct.values()),
                attempted=len(keys), whole_sequence=seq,avoidable=flagged,
                primary_invoice_shortlisted=included, correct_category_and_primary_handle=category_hits,
                unstable_ambiguous=unstable, browser_attempts=len(times),
                within_30s=sum(0<t.get("ms",31000)<=30000 and not t.get("failed") and not t.get("rejected") for t in times),
                adapter_imports={k:dict(rows=len(v),rejected=sum(r["status"]!=200 for r in v),
                                         median_import_ms=median(r["ms"] for r in v)) for k,v in adapters.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace",type=Path)
    parser.add_argument("review",type=Path)
    parser.add_argument("--browser",type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.trace,args.review,args.browser),indent=2))
