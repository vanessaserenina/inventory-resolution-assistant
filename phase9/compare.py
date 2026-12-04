"""Compare reviewed first attempts and estimate token charges from logged usage."""
import argparse
import csv
import json
from pathlib import Path

from phase9.score import records, summarize


def flags(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {r["thread"]: int(r["avoidable"]) for r in csv.DictReader(stream)}


def export_metrics(folder, output):
    columns = ["variant","thread","attempt","event","category","case_type","primary_in_shortlist",
               "operation","claim_scopes","owner","action","decisive_sources","api_ms","run_status",
               "input_tokens","output_tokens","standard_uncached_usd","rejected_sources","complaint_state",
               "recorded_decisions","first_attempt_browser_ms","first_attempt_browser_technical_failure",
               "reply_to_visible_outcome_ms","reply_technical_failure","clerk_operations","post_clerk_state",
               "post_clerk_receipts","post_clerk_findings","closure_receipts"]
    from phase0.replay import BENCH, read
    with output.open("x", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream,fieldnames=columns)
        writer.writeheader()
        for variant in ("fixed","hosted"):
            latency = {r["thread"]:r for r in records(folder/(variant+"-browser.jsonl"))}
            for run in records(folder/(variant+"-initial.jsonl"))[1:]:
                tid = run["thread"]
                key = read(BENCH/"evaluator/key"/(tid+".json"))
                by_event = {step["event"]:step for step in run["steps"]}
                for expected in key["steps"]:
                    event = expected["after_event"]
                    if event not in by_event:
                        writer.writerow(dict(variant=variant,thread=tid,attempt=run["attempt"],event=event,
                            category=key["category"],case_type=key["case_type"],run_status="missing observation",
                            operation=run.get("error") or "Unknown failure"))
                        continue
                    step = by_event[event]
                    decision = step["decision"] or {}
                    inspection = decision.get("inspection",{})
                    finding = next((inspection[c] for c in ("price","delivery","payment") if c in inspection), {})
                    trace = step["trace"]
                    i, o = trace.get("input_tokens"), trace.get("output_tokens")
                    browser = latency[tid] if run["attempt"]==1 and step["event"]==1 else {}
                    later = next((e for e in latency[tid].get("events",[]) if run["attempt"]==1
                                  and step["event"]>1 and e["event"]==step["event"]),{})
                    after = step.get("after_clerk",{})
                    writer.writerow(dict(variant=variant,thread=tid,attempt=run["attempt"],event=step["event"],
                        category=key["category"],case_type=key["case_type"],
                        primary_in_shortlist=any(c["handle"]=="INV-"+tid for c in step["shortlist"]["candidates"]),
                        operation=decision.get("operation"),claim_scopes=json.dumps(decision.get("claims",[])),
                        owner=inspection.get("decision_owner",finding.get("owner")),action=finding.get("action"),
                        decisive_sources=json.dumps(finding.get("sources",[])),api_ms=step["api_ms"],
                        run_status=step["status"],input_tokens=i,output_tokens=o,
                        standard_uncached_usd=None if i is None or o is None else (.75*i+4.50*o)/1e6,
                        rejected_sources=" ".join(r["ref"] for r in step["imports"] if r["status"]!=200),
                        complaint_state=step["state"],recorded_decisions=step["receipts"],
                        first_attempt_browser_ms=browser.get("ms"),
                        first_attempt_browser_technical_failure=(bool(browser.get("failed") or browser.get("error")
                            or browser.get("rejected")) if browser else None),
                        reply_to_visible_outcome_ms=later.get("ms"),
                        reply_technical_failure=bool(later.get("failed") or later.get("rejected")) if later else None,
                        clerk_operations=json.dumps(step.get("interventions")) if after else None,
                        post_clerk_state=after.get("state"), post_clerk_receipts=json.dumps(after.get("receipts")),
                        post_clerk_findings=json.dumps(after.get("findings")),closure_receipts=json.dumps(after.get("closure"))))


def compare(folder):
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
    if args.metrics:
        export_metrics(args.folder,args.metrics)
    print(json.dumps(compare(args.folder),indent=2))
