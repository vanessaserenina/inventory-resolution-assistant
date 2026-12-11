"""Join independently reviewed decisions to complete first-attempt denominators."""
import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from phase0.replay import BENCH, read
from phase9.provenance import trace_digest, verify_browser


def records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def observed_sources(step):
    decision = step["decision"] or {}
    inspection = decision.get("inspection", {})
    refs = set(inspection.get("refs", []))
    for finding in step.get("unassisted", {}).get("findings", []):
        refs.update(finding["sources"])
    return refs


def observed_figures(step):
    inspection = (step["decision"] or {}).get("inspection", {})
    findings = [inspection[c] for c in ("delivery","price","payment") if c in inspection]
    findings.extend(step.get("unassisted",{}).get("findings",[]))
    values = defaultdict(set)
    for finding in findings:
        effect = finding.get("effect",{})
        for metric, value in (("due_sen",finding.get("balance_sen")), ("reminders",finding.get("reminders")),
                              ("verified_boxes",finding.get("signed")), ("unverified_boxes",finding.get("unverified")),
                              ("available_sen",finding.get("available_sen"))):
            if value is not None:
                values[metric].add(value)
        if finding.get("action") in ("credit","allocate"):
            metric = "credit_sen" if finding["action"]=="credit" else "allocation_sen"
            amount = effect.get("amount_sen",finding.get("basis",{}).get("adjustment_sen"))
            if amount is not None:
                values[metric].add(amount)
    return values


def displayed_figures(capture):
    """Read what Chrome rendered, including the units actually shown to the clerk."""
    values = defaultdict(set)
    for metric, text in capture.get("figures", []):
        if metric == "reminders":
            values[metric].add(text)
        elif metric.endswith("_sen") and re.fullmatch(r"-?\d+ sen", text):
            values[metric].add(int(text.split()[0]))
        elif metric.endswith("_sen") and re.fullmatch(r"RM-?\d+\.\d{2}", text):
            values[metric].add(int(text[2:].replace(".", "")))
        elif metric.endswith("_boxes") and re.fullmatch(r"\d+(?: boxes)?", text):
            values[metric].add(int(text.split()[0]))
    return values


def validate_review(grade, manifest, digest, attempt, key, *, first_only=False):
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
    sequence_credit = not first_only and int(grade["whole_sequence"])
    if sequence_credit and (attempt.get("error") or valid != set(expected)):
        raise ValueError("Sequence credit requires all successful observations")
    for position, target in enumerate(key["steps"]):
        credited = int(grade["first_correct"]) if position == 0 else not first_only and int(grade["later_correct"])
        if credited and target["after_event"] not in valid:
            raise ValueError("Positive credit requires a completed scored observation")
        if credited and not set(target["required_evidence"]) <= observed_sources(steps[position]):
            raise ValueError("Positive credit requires observed source versions")
        if credited:
            capture = steps[position].get("browser", {})
            if capture.get("failed", True) or not capture.get("visible"):
                raise ValueError("Positive credit requires the visible decision on the scored attempt")
            if not set(target["required_evidence"]) <= set(capture["sources"]):
                raise ValueError("Required source missing from the visible decision")
            figures = observed_figures(steps[position])
            displayed = displayed_figures(capture)
            for name,value in target["expected_state"].items():
                if name in {"due_sen","reminders","credit_sen","allocation_sen","verified_boxes",
                            "unverified_boxes","available_sen"} and (figures[name] != {value} or displayed[name] != {value}):
                    raise ValueError("Required figure missing or inconsistent: "+name)


def summarize(trace, reviews, browser, *, first_only=False):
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
        first_correct = int(grade["first_correct"])
        if first_correct not in (0, 1):
            raise ValueError("Invalid review")
        correct[key["category"]] += first_correct
        if not first_only:
            if not {"whole_sequence", "avoidable"} <= grade.keys():
                raise ValueError("Full comparison requires sequence and referral grades")
            if grade.get("later_correct") not in {"0", "1"}:
                raise ValueError("Full comparison requires a binary later-event grade")
            whole, avoidable = int(grade["whole_sequence"]), int(grade["avoidable"])
            if not 0 <= whole <= first_correct or avoidable not in (0, 1):
                raise ValueError("Invalid review")
            if whole and grade["later_correct"] == "0":
                raise ValueError("Sequence credit requires every event to be graded correct")
            seq += whole
            flagged += avoidable
        attempts = by_id[tid]
        if set(attempts) != {1,2,3}:
            raise ValueError("Missing reset")
        validate_review(grade, manifest, digest, attempts[1], key, first_only=first_only)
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
    if browser:
        verify_browser(browser, digest, manifest, reviewed)
    times = records(browser) if browser else []
    if any(t.get("variant", manifest["variant"]) != manifest["variant"] for t in times):
        raise ValueError("Browser variant does not match the trace")
    if browser and (set(t["thread"] for t in times)!=set(keys) or len(times)!=len(keys)):
        raise ValueError("Incomplete latency denominator")
    return dict(variant=manifest["variant"], per_category=dict(correct),correct=sum(correct.values()),
                attempted=len(keys), whole_sequence=None if first_only else seq,avoidable=None if first_only else flagged,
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
    parser.add_argument("--first-only", action="store_true", help="Score reviewed first decisions without sequence or referral grades")
    args = parser.parse_args()
    print(json.dumps(summarize(args.trace,args.review,args.browser,first_only=args.first_only),indent=2))
