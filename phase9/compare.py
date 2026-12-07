"""Compare reviewed first attempts and estimate token charges from logged usage."""
import argparse
import csv
import json
from pathlib import Path

from phase0.replay import BENCH, read
from phase9.provenance import check_pair
from phase9.score import records, summarize


def flags(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {r["thread"]: int(r["avoidable"]) for r in csv.DictReader(stream)}


def browser_metrics(observation, attempt, event):
    if attempt != 1:
        return {}
    if event == 1:
        timing = observation
        ms, failure = "first_attempt_browser_ms", "first_attempt_browser_technical_failure"
    else:
        timing = next((row for row in observation.get("events", []) if row["event"] == event), None)
        ms, failure = "reply_to_visible_outcome_ms", "reply_technical_failure"
    if timing is None:
        return {}
    return {ms: timing.get("ms"), failure: bool(timing.get("failed") or timing.get("error") or timing.get("rejected"))}


def decision_findings(step):
    """Describe the confirmed investigations and routing cards before any clerk action."""
    decision = step.get("decision") or {}
    inspection = decision.get("inspection", {})
    before = step.get("unassisted", {})
    issues = {issue["id"]: issue for issue in before.get("issues", [])}
    result = []

    def add(origin, category, finding, owner):
        result.append(dict(origin=origin, category=category, issue=finding.get("issue"),
                           invoice=finding.get("invoice"), line=finding.get("line"), scope=finding.get("scope"),
                           state=finding.get("state"), owner=owner, action=finding.get("action"),
                           reason=finding.get("reason"), sources=finding.get("sources", [])))

    for f in before.get("findings", []):
        category = issues.get(f["issue"], {}).get("category", f.get("category"))
        add("confirmed", category, f, f.get("owner"))
    for category in ("price", "delivery", "payment"):
        if category in inspection:
            f = inspection[category]
            add("inspection", category, f, inspection.get("decision_owner", f.get("owner")))
    if not inspection.get("receipt_lookup") and decision.get("operation") in ("clarify_link","refer_to_clerk","propose_issues"):
        add("handoff", None, dict(action=decision["operation"], sources=inspection.get("refs", [])), "AR clerk")
    return result


def export_metrics(folder, output):
    result = compare(folder)
    columns = ["variant","thread","attempt","event","category","case_type","primary_in_shortlist",
               "operation","claim_scopes","owner","action","decisive_sources","decision_findings","api_ms","run_status",
               "input_tokens","output_tokens","standard_uncached_usd","rejected_sources","complaint_state",
               "recorded_decisions","first_attempt_browser_ms","first_attempt_browser_technical_failure",
               "reply_to_visible_outcome_ms","reply_technical_failure","clerk_operations","post_clerk_state",
               "post_clerk_receipts","post_clerk_findings","closure_receipts"]
    with output.open("x", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream,fieldnames=columns,lineterminator="\n")
        writer.writeheader()
        for variant in ("fixed","hosted"):
            latency = {r["thread"]:r for r in records(folder/(variant+"-browser.jsonl"))}
            for run in records(folder/(variant+"-initial.jsonl"))[1:]:
                tid = run["thread"]
                key = read(BENCH/"evaluator/key"/(tid+".json"))
                by_event = {step["event"]:step for step in run["steps"]}
                for expected in key["steps"]:
                    event = expected["after_event"]
                    row = dict(variant=variant, thread=tid, attempt=run["attempt"], event=event,
                               category=key["category"], case_type=key["case_type"],
                               **browser_metrics(latency[tid], run["attempt"], event))
                    if event not in by_event:
                        writer.writerow(dict(**row, run_status="missing observation",
                            operation=run.get("error") or "Unknown failure"))
                        continue
                    step = by_event[event]
                    decision = step["decision"] or {}
                    findings = decision_findings(step)
                    trace = step["trace"]
                    i, o = trace.get("input_tokens"), trace.get("output_tokens")
                    after = step.get("after_clerk",{})
                    writer.writerow(dict(**row,
                        primary_in_shortlist=any(c["handle"]=="INV-"+tid for c in step["shortlist"]["candidates"]),
                        operation=decision.get("operation"),claim_scopes=json.dumps(decision.get("claims",[])),
                        owner=", ".join(dict.fromkeys(f["owner"] for f in findings if f["owner"])),
                        action=", ".join(dict.fromkeys(f["action"] or f["reason"] for f in findings
                                                     if f["action"] or f["reason"])),
                        decisive_sources=json.dumps(sorted({ref for f in findings for ref in f["sources"]})),
                        decision_findings=json.dumps(findings),api_ms=step["api_ms"],
                        run_status=step["status"],input_tokens=i,output_tokens=o,
                        standard_uncached_usd=None if i is None or o is None else (.75*i+4.50*o)/1e6,
                        rejected_sources=" ".join(r["ref"] for r in step["imports"] if r["status"]!=200),
                        complaint_state=step["state"],recorded_decisions=step["receipts"],
                        clerk_operations=json.dumps(step.get("interventions")) if after else None,
                        post_clerk_state=after.get("state"), post_clerk_receipts=json.dumps(after.get("receipts")),
                        post_clerk_findings=json.dumps(after.get("findings")),closure_receipts=json.dumps(after.get("closure"))))
    return result


def compare(folder):
    with (folder/"fixed-initial.jsonl").open(encoding="utf8") as fixed_trace, (
            folder/"hosted-initial.jsonl").open(encoding="utf8") as hosted_trace:
        check_pair(json.loads(fixed_trace.readline()), json.loads(hosted_trace.readline()))
    scores = {}
    for prefix in ("fixed","hosted"):
        scores[prefix] = summarize(folder/(prefix+"-initial.jsonl"),folder/(prefix+"-review.csv"),
                                   folder/(prefix+"-browser.jsonl"))
    fixed, hosted = (flags(folder/(name+"-review.csv")) for name in ("fixed","hosted"))
    wins = sorted(k for k in fixed if fixed[k] and not hosted[k])
    losses = sorted(k for k in fixed if hosted[k] and not fixed[k])
    attempts = [r for r in records(folder/"hosted-initial.jsonl")[1:] if r["attempt"]==1]
    traces = [s["trace"] for r in attempts for s in r["steps"]]
    inputs = sum(t.get("input_tokens") or 0 for t in traces)
    outputs = sum(t.get("output_tokens") or 0 for t in traces)
    if scores["fixed"]["variant"] != "fixed" or scores["hosted"]["variant"] != "openai":
        raise ValueError("Compared variants must be fixed and hosted respectively")
    return dict(variants=scores, wins=wins, losses=losses, ties=len(fixed)-len(wins)-len(losses),
                net_wins=len(wins)-len(losses), first_attempt_usage=dict(
                    input_tokens=inputs, output_tokens=outputs,
                    missing_calls=sum(t.get("input_tokens") is None for t in traces),
                    uncached_standard_usd=(.75*inputs+4.50*outputs)/1_000_000))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--metrics",type=Path,help="Write per-event measurements to a new CSV")
    args = parser.parse_args()
    result = export_metrics(args.folder, args.metrics) if args.metrics else compare(args.folder)
    print(json.dumps(result, indent=2))
