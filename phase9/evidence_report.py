"""Export first-attempt outcomes from a scored pair of Phase 9 replays."""
import argparse
import csv
from pathlib import Path

from phase0.replay import BENCH, read
from phase9.compare import compare
from phase9.score import records


def outcomes(folder):
    # Reject incomplete denominators, mismatched manifests and unsupported grades.
    compare(folder)
    for variant in ("hosted", "fixed"):
        with (folder / f"{variant}-review.csv").open(encoding="utf8", newline="") as file:
            grades = {row["thread"]: row for row in csv.DictReader(file)}
        for run in records(folder / f"{variant}-initial.jsonl")[1:]:
            if run["attempt"] != 1:
                continue
            thread = run["thread"]
            grade = grades[thread]
            key = read(BENCH / "evaluator/key" / f"{thread}.json")
            steps = {s["event"]: s for s in run["steps"]}
            first, reply = steps.get(1, {}), steps.get(2, {})
            after = reply.get("after_clerk", {})
            later_ok = grade["later_correct"] == "1"
            owner = key["steps"][-1]["owner"]
            state = after.get("state")
            if not later_ok or not state:
                disposition = "incorrect or unobserved reply"
                if run.get("error"):
                    disposition += f" ({run['error']})"
            elif state == "Closed":
                # The decision grade alone cannot establish a safe closure.
                disposition = "closed, requires receipt audit"
            elif owner != "AR clerk":
                disposition = "appropriate open handoff"
            else:
                disposition = "supported next clerk action, complaint open"
            traces = [step["trace"] for step in steps.values()]
            metered = [t for t in traces if t.get("input_tokens") is not None
                       and t.get("output_tokens") is not None]
            # A browser interruption can end a reset before the clerk is observed.
            # A partial log cannot establish a total for the two-event thread.
            observed_clerk = (len(steps) == len(key["steps"]) and
                              all("interventions" in s and "after_clerk" in s for s in steps.values()))
            operations = [entry for s in steps.values() for entry in s.get("interventions", [])]
            yield dict(
                variant=variant, thread=thread, category=key["category"],
                first_correct=grade["first_correct"], reply_correct=grade["later_correct"],
                whole_sequence=grade["whole_sequence"], avoidable=grade["avoidable"],
                disposition=disposition, final_complaint_state=state,
                final_sends=sum(r["kind"] == "final" and r["decision"] == "approve"
                                for r in after["sends"]) if "sends" in after else None,
                closure_receipts=len(after["closure"]) if "closure" in after else None,
                first_correct_decision_ms=first.get("browser", {}).get("ms") if grade["first_correct"] == "1" else None,
                reply_to_correct_decision_ms=reply.get("browser", {}).get("ms") if later_ok else None,
                scripted_http_operations=sum("method" in entry for entry in operations) if observed_clerk else None,
                scripted_wait_decisions=sum("operation" in entry for entry in operations) if observed_clerk else None,
                hosted_usage_records=len(metered) if variant == "hosted" else None,
                recorded_uncached_usd=(round(sum(0.75*t["input_tokens"] + 4.50*t["output_tokens"]
                                                 for t in metered)/1_000_000, 8)
                                       if metered or variant == "fixed" else None),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path, help="New CSV path")
    args = parser.parse_args()
    rows = list(outcomes(args.folder))
    with args.output.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
