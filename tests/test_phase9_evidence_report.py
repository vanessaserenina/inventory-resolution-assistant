import csv

from phase9 import evidence_report as report


def test_outcome_export_separates_timing_handoffs_and_closure(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "compare", lambda folder: None)
    key = {"category": "payment", "steps": [{"owner":"finance"}, {"owner": "finance"}]}
    monkeypatch.setattr(report, "read", lambda path: key)
    first = dict(event=1, trace={}, interventions=[{"operation": "await_scope"}], after_clerk={"state": "Open"}, browser={"ms": 11})
    reply = dict(event=2, trace={}, interventions=[{"method": "PUT"}], browser={"ms": 15},
                 after_clerk={"state": "Open", "sends": [], "closure": []})
    runs = [dict(thread="T1", attempt=1, steps=[first, reply]),
            dict(thread="T2", attempt=1, steps=[first]), dict(thread="T1", attempt=2, steps=[])]
    monkeypatch.setattr(report, "records", lambda path: [{}, *runs])
    for variant in ("hosted", "fixed"):
        with (tmp_path / f"{variant}-review.csv").open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerows([["thread", "first_correct", "later_correct", "whole_sequence", "avoidable"],
                              ["T1", 0, 1, 0, 0], ["T2", 1, 0, 0, 0]])
    observed, missing, *other = report.outcomes(tmp_path)
    assert len(other) == 2
    assert observed["disposition"] == "appropriate open handoff"
    assert observed["first_correct_decision_ms"] is None and observed["reply_to_correct_decision_ms"] == 15
    assert observed["scripted_http_operations"] == observed["scripted_wait_decisions"] == 1
    assert observed["closure_receipts"] == observed["hosted_usage_records"] == 0
    assert observed["final_sends"] == 0 and missing["final_sends"] is None
    assert observed["recorded_uncached_usd"] is None and other[0]["recorded_uncached_usd"] == 0
    assert missing["closure_receipts"] is None and missing["reply_to_correct_decision_ms"] is None
    assert missing["disposition"] == "incorrect or unobserved reply"
    sends = reply["after_clerk"]["sends"]
    sends.append({"kind": "interim", "decision": "approve"})
    assert next(report.outcomes(tmp_path))["final_sends"] == 0
    sends.extend([{"kind": "final", "decision": "approve"}, {"kind": "final", "decision": "reject"}])
    assert next(report.outcomes(tmp_path))["final_sends"] == 1
    reply["after_clerk"]["state"] = "Closed"
    assert next(report.outcomes(tmp_path))["disposition"] == "closed, requires receipt audit"
