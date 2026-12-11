"""Phase 9 regression checks use development data and disposable copies."""
import csv
import json
import os
import subprocess
import sys
import sqlite3

import pytest
from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config

from desk import api
from desk.db import engine_for_demo
from phase0.replay import DEV, catalog, read
from phase9 import score
from phase9 import compare
from phase9.clerk import authorizes, authorizes_preview
from phase9.provenance import manifest_path, write_browser_manifest
from phase9.run import replay
from test_intake import desk


def test_pre_intervention_metrics_preserve_each_claim_and_handoff():
    step = dict(unassisted=dict(issues=[dict(id="D",category="delivery"),dict(id="P",category="payment")],
                                findings=[dict(issue="D",owner="AR clerk",action="explanation",sources=["receipt@1"]),
                                          dict(issue="P",owner="finance",action=None,sources=["bank@1"])]),
                decision=dict(operation="refer_to_clerk"),
                after_clerk=dict(findings=[dict(action="allocate",sources=["later@1"])]))
    findings = compare.decision_findings(step)
    assert [(f["origin"],f["category"],f["action"],f["sources"]) for f in findings] == [
        ("confirmed","delivery","explanation",["receipt@1"]), ("confirmed","payment",None,["bank@1"]),
        ("handoff",None,"refer_to_clerk",[])]


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1", reason="Requires the built clerk UI and Chrome")
@pytest.mark.parametrize("tid,unresolved", [
    ("D02", None), ("D10", None),
    ("D02", "The slip is attached. Our complaint is not about PO-D02."),
    ("D02", "Could it be PO-D02?"),
])
def test_browser_retains_delivery_evidence_across_reply(tmp_path, monkeypatch, tid, unresolved):
    from phase9.latency import observed_replay
    thread = read(DEV/"threads"/(tid+".json"))
    events = thread["events"]
    if tid == "D02":
        events[1]["text"] = "The slip is attached. The order number is PO-D02."
        if unresolved:
            events.insert(1, dict(events[1], message_id="scope-question", text=unresolved))
            events[2].update(seq=3, source_refs=[], text="We verified our order ID: PO-D02. We have enclosed the signed receipt.")
    else:
        events[0].update(text="Please check the shortage credit on INV-D10.",
                         source_refs=[ref for e in events[:5] for ref in e["source_refs"]])
        events[1].update(text="Has that credit posted?", sender="customer", source_refs=[])
        del events[2:]
    path = tmp_path/"clerk.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    monkeypatch.setenv("DESK_ROUTER", "fixed")
    command.upgrade(Config("alembic.ini"), "head")
    steps = []
    observed_replay(thread, catalog(DEV), path, ["delivery"], steps)
    first, reply = steps[0]["browser"], steps[-1]["browser"]
    assert not first["failed"] and not reply["failed"]
    if unresolved:
        held = steps[1]
        assert held["decision"]["operation"] == "clarify_link" and not held["browser"]["failed"]
        assert any("Confirm the invoice" in card for card in held["browser"]["visible"])
        assert not held["browser"]["figures"] and not held["after_clerk"]["issues"]
    if tid == "D02":
        assert not steps[1]["unassisted"]["issues"]
        assert ["verified_boxes","50 boxes"] in reply["figures"]
        assert {"invoice-D02-bill@1","dispatch-D02-dock@1","receipt-D02-signed@1"} <= set(reply["sources"])
        assert "invoice-D02-second@1" not in reply["sources"]
    else:
        assert steps[1]["unassisted"]["issues"] and not steps[1]["unassisted"]["receipts"]
        for observation in (first,reply):
            assert ["due_sen","80000 sen"] in observation["figures"]
            assert "billing_completion-D10-credit@1" in observation["sources"]
            assert any("D10-credit" in card and "Prepare the customer update" in card for card in observation["visible"])


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1", reason="Requires the built clerk UI and Chrome")
@pytest.mark.parametrize("fixture,category", [("D01","delivery"), ("D07","payment")])
def test_excluded_invoice_waits_for_scope_in_browser_and_replay(tmp_path, monkeypatch, fixture, category):
    from phase9.latency import observed_replay

    thread = read(DEV/"threads"/(fixture+".json"))
    thread["events"] = thread["events"][:1]
    thread["events"][0]["text"] = f"The {category} complaint is not about INV-{fixture}. Please identify the correct invoice."
    path = tmp_path/"clerk.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    monkeypatch.setenv("DESK_ROUTER", "fixed")
    command.upgrade(Config("alembic.ini"), "head")
    steps = []
    observed_replay(thread, catalog(DEV), path, [category], steps)
    first, = steps
    assert first["decision"]["operation"] == "clarify_link" and not first["browser"]["failed"]
    assert any("Confirm the invoice" in card for card in first["browser"]["visible"])
    assert not first["browser"]["figures"] and not first["after_clerk"]["issues"]
    assert first["interventions"] == [dict(operation="await_scope", candidates=0)]


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1", reason="Requires the built clerk UI and Chrome")
@pytest.mark.parametrize("intermediate", [None, "Could it be INV-D02?", "It is INV-D02B."])
def test_delivery_reply_after_initial_exclusion(tmp_path, monkeypatch, intermediate):
    from phase9.latency import observed_replay

    thread = read(DEV/"threads/D02.json")
    first, reply = thread["events"]
    first["text"] = "The delivery complaint is not about INV-D02B. Please identify the correct invoice."
    reply["text"] = "It is INV-D02."
    if intermediate:
        thread["events"].insert(1, dict(reply, message_id="scope-question", source_refs=[], text=intermediate))
        reply["seq"] = 3
    path = tmp_path/"delivery.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    monkeypatch.setenv("DESK_ROUTER", "fixed")
    command.upgrade(Config("alembic.ini"), "head")
    steps = []
    observed_replay(thread, catalog(DEV), path, ["delivery"], steps)

    for held in steps[:-1]:
        assert held["decision"]["operation"] == "clarify_link"
        assert not held["browser"]["failed"] and not held["browser"]["figures"]
        assert not held["after_clerk"]["issues"]
    accepted = steps[-1]
    assert accepted["decision"]["operation"] == "check_reply"
    assert not accepted["browser"]["failed"] and ["verified_boxes","50 boxes"] in accepted["browser"]["figures"]
    assert "receipt-D02-signed@1" in accepted["browser"]["sources"]
    assert "invoice-D02-second@1" not in accepted["browser"]["sources"]
    assert accepted["after_clerk"]["issues"]
    assert all(i["invoice"] == "INV-D02" for i in accepted["after_clerk"]["issues"])


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1", reason="Requires the built clerk UI and Chrome")
@pytest.mark.parametrize("text, action", [
    ("For INV-D07, do not use payment reference BANK-D07-wire. Please identify the correct deposit.", "denied"),
    ("Check payment reference BANK-D07-wire and confirm whether it covers INV-D07.", "affirmed"),
    ("Check payment references BANK-D07-wire or UNKNOWN for INV-D07.", "ambiguous"),
])
def test_payment_reference_scope_on_screen_and_in_replay(tmp_path, monkeypatch, text, action):
    from phase9.latency import observed_replay

    thread = read(DEV/"threads/D07.json")
    thread["events"] = [dict(thread["events"][0], text=text)]
    path = tmp_path/"payment.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    monkeypatch.setenv("DESK_ROUTER", "fixed")
    command.upgrade(Config("alembic.ini"), "head")
    steps = []
    observed_replay(thread, catalog(DEV), path, ["payment"], steps)
    first, = steps
    finding = first["decision"]["inspection"]["payment"]
    screen, after = first["browser"], first["after_clerk"]
    assert not screen["failed"] and not after["payment_allocation"] and not after["payment_ledger"]
    allocation = ["allocation_sen", "120000 sen"]
    if action == "affirmed":
        assert finding["action"] == "allocate" and allocation in screen["figures"]
        assert after["issues"] and not after["issues"][0]["provisional"]
    else:
        assert (finding["action"], finding["owner"]) == ("request", "finance")
        assert any("finance" in line for line in screen["visible"]) and allocation not in screen["figures"]
        assert all(i["provisional"] for i in after["issues"])
    if action == "denied":
        assert first["interventions"] == [dict(operation="await_payment_reference", references=["BANK-D07-wire"])]
        assert not after["issues"]


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1", reason="Requires the built clerk UI and Chrome")
@pytest.mark.parametrize("initial,bare_reply", [
    ("linked",False), ("denied",False), ("denied",True), ("alternatives",False), ("alternatives",True),
    ("withdrawn",False), ("withdrawn",True),
])
def test_payment_reference_corrections_across_replies(tmp_path, monkeypatch, initial, bare_reply):
    from phase9.latency import observed_replay
    from desk import runs

    thread = read(DEV/"threads/D07.json")
    confirm = "I verified the payment reference BANK-D07-wire for INV-D07. Please use this one."
    denied = "For INV-D07, do not use payment reference BANK-D07-wire."
    if initial != "linked":
        opening = {"denied": denied.replace("BANK-D07-wire","OLD-WIRE"),
                   "alternatives": "For INV-D07 check payment references BANK-D07-wire or UNKNOWN.",
                   "withdrawn": "For INV-D07, please do not allocate this payment."}[initial]
        messages = [opening, "Could it be BANK-D07-wire?",
                    "Check payment references BANK-D07-wire or UNKNOWN for INV-D07.", confirm]
    else:
        messages = [confirm, denied, "Could it be BANK-D07-wire?", confirm]
    template = thread["events"][0]
    thread["events"] = [dict(template, seq=i+1, message_id=f"payment-{i}", text=text,
                             source_refs=template["source_refs"] if not i else [])
                        for i,text in enumerate(messages)]
    path = tmp_path/"payment.sqlite"
    monkeypatch.setenv("DESK_DB", str(path))
    monkeypatch.setenv("DESK_ROUTER", "openai" if bare_reply else "fixed")
    if bare_reply:
        async def interpret(context):
            if context["reply"] and context["text"] == confirm:
                return "check_reply", dict(answer_span=confirm, claims=[], additional=[]), {}
            return await runs.fixed(context)
        monkeypatch.setattr(runs, "responses", interpret)
    command.upgrade(Config("alembic.ini"), "head")
    steps = []
    observed_replay(thread, catalog(DEV), path, ["payment"], steps)
    assert all(not s["browser"]["failed"] and not s["after_clerk"]["payment_ledger"] for s in steps)
    if initial != "linked":
        assert all(not s["after_clerk"]["issues"] for s in steps[:-1])
        final = steps[-1]
        assert final["decision"]["inspection"]["reply_category"] == "payment"
        assert any("Confirm the invoice-wide issue link" in card for card in final["browser"]["visible"])
        assert "remittance-D07-wireadv@1" in final["browser"]["sources"]
        assert len(final["after_clerk"]["issues"]) == 1 and not final["after_clerk"]["issues"][0]["provisional"]
        split = next(i["request"] for i in final["interventions"] if i.get("method") == "PUT")
        assert split["claims"][0]["reference"] == "BANK-D07-wire" and split["claims"][0]["span"] == confirm
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT body FROM message WHERE id=?", (split["message"],)).fetchone() == (confirm,)
    else:
        figure = ["allocation_sen","120000 sen"]
        assert figure in steps[0]["browser"]["figures"] and figure in steps[-1]["browser"]["figures"]
        for held in steps[1:-1]:
            assert figure not in held["browser"]["figures"]
            assert any("finance" in card for card in held["browser"]["visible"])


def test_adapter_worksheet_matches_registered_contracts_and_has_no_observations():
    from desk.adapters import COMMON, REGISTRY
    from desk.db import ROOT

    with (ROOT/"phase9/adapter-setup-template.csv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len(REGISTRY)
    assert {r["adapter"]: (r["source_role"], r["expected_columns"]) for r in rows} == {
        adapter: (owner, COMMON + " " + columns) for adapter, (owner, columns) in REGISTRY.items()}
    assert all(not value for row in rows for field, value in row.items()
               if field not in {"adapter", "source_role", "expected_columns"})


def test_clerk_worksheets_counterbalance_and_leave_observations_empty(tmp_path):
    from phase9.manual import rotation_schedule, write_worksheet
    paths = {p.stem:p for p in (DEV/"threads").glob("*.json")}
    assignments = {tid:[] for tid in paths}
    for rotation in range(3):
        schedule = rotation_schedule(paths, rotation)
        assert len(schedule) == len(paths) and {t for t,_ in schedule} == paths.keys()
        output = tmp_path/f"rotation-{rotation}.csv"
        write_worksheet(output, paths, schedule, f"clerk-{rotation}")
        with output.open(encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == sum(len(read(path)["events"]) for path in paths.values())
        for position,(tid, method) in enumerate(schedule,1):
            assignments[tid].append(method)
            group = [r for r in rows if r["thread"]==tid]
            assert [int(r["event"]) for r in group] == [e["seq"] for e in read(paths[tid])["events"]]
            assert all(r["condition"]==method and r["position"]==str(position) and
                       not any(v for k,v in r.items() if k not in {"participant","position","condition","thread","event"})
                       for r in group)
        with pytest.raises(FileExistsError):
            write_worksheet(output, paths, schedule, f"clerk-{rotation}")
    assert all(set(methods)=={"manual","fixed","hosted"} for methods in assignments.values())


def test_review_binding_and_failed_attempt(tmp_path, monkeypatch):
    keys = tmp_path/"evaluator/key"
    keys.mkdir(parents=True)
    key = read(DEV/"expectations/D07.json")
    (keys/"D07.json").write_text(json.dumps(key))
    monkeypatch.setattr(score,"BENCH",tmp_path)
    trace = tmp_path/"trace"
    reviews = tmp_path/"review.csv"
    step = dict(status="completed",event=1,decision={"operation":"inspect_payment","claims":[],
              "inspection":{"refs":key["steps"][0]["required_evidence"],
                            "payment":{"action":"allocate","effect":{"amount_sen":120000}}}},
                browser=dict(failed=False, visible=["Proposed allocation · 120000 sen"],
                             sources=list(key["steps"][0]["required_evidence"]), figures=[["allocation_sen","120000 sen"]]),
                imports=[],shortlist={"candidates":[]},error=None)
    rows = [dict(suite="benchmark",variant="fixed")]+[
        dict(thread="D07",attempt=n,steps=[step],error=None) for n in (1,2,3)]

    def write_trace():
        trace.write_text("\n".join(map(json.dumps,rows)))

    def grade(variant="fixed",credit=1,later=0,whole=0):
        row = dict(thread="D07",first_correct=credit,later_correct=later,whole_sequence=whole,avoidable=0,
                   variant=variant,trace_sha256=score.trace_digest(trace),attempt=1,event=1)
        with reviews.open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=row)
            writer.writeheader()
            writer.writerow(row)

    write_trace()
    grade()
    assert score.summarize(trace,reviews,None)["correct"]==1
    grade(whole=1)
    with pytest.raises(ValueError, match="every event"):
        score.summarize(trace,reviews,None)
    for invalid in ("", "2"):
        grade(later=invalid)
        with pytest.raises(ValueError, match="binary later-event"):
            score.summarize(trace,reviews,None)
    grade(credit=0,later=1)
    with pytest.raises(ValueError, match="completed scored observation"):
        score.summarize(trace,reviews,None)
    rows[1]["steps"] = [step, dict(step, event=2)]
    write_trace()
    grade(credit=0,later=1)
    with pytest.raises(ValueError, match="source versions"):
        score.summarize(trace,reviews,None)
    rows[1]["steps"] = [step]
    step["browser"]["figures"].clear()
    write_trace()
    grade()
    with pytest.raises(ValueError, match="Required figure"):
        score.summarize(trace,reviews,None)
    step["browser"]["figures"].append(["allocation_sen", "120000 sen"])
    missing_source = step["decision"]["inspection"]["refs"].pop()
    write_trace()
    grade()
    with pytest.raises(ValueError,match="source versions"):
        score.summarize(trace,reviews,None)
    step["decision"]["inspection"]["refs"].append(missing_source)
    step["decision"]["inspection"]["payment"]["effect"]["amount_sen"]=120001
    write_trace()
    grade()
    with pytest.raises(ValueError,match="Required figure"):
        score.summarize(trace,reviews,None)
    step["decision"]["inspection"]["payment"]["effect"]["amount_sen"]=120000
    write_trace()
    grade("openai")
    with pytest.raises(ValueError,match="does not match"):
        score.summarize(trace,reviews,None)
    grade()
    rows[1].update(steps=[],error="TimeoutError")
    write_trace()
    with pytest.raises(ValueError,match="does not match"):
        score.summarize(trace,reviews,None)
    grade()
    with pytest.raises(ValueError,match="Positive credit"):
        score.summarize(trace,reviews,None)
    grade(credit=0)
    result = score.summarize(trace,reviews,None)
    assert (result["attempted"],result["correct"])==(1,0)
    with reviews.open(newline="") as stream:
        intake_grade = next(csv.DictReader(stream))
    del intake_grade["whole_sequence"], intake_grade["avoidable"]
    with reviews.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=intake_grade)
        writer.writeheader()
        writer.writerow(intake_grade)
    intake = score.summarize(trace, reviews, None, first_only=True)
    assert intake["correct"] == 0 and intake["whole_sequence"] is None and intake["avoidable"] is None
    with pytest.raises(ValueError, match="requires sequence and referral grades"):
        score.summarize(trace, reviews, None)


@pytest.mark.parametrize("sender", ["customer","operator"])
def test_clerk_replay_keeps_posting_and_interventions_separate(desk, monkeypatch, sender):
    _, dbpath = desk
    monkeypatch.setenv("DESK_ROUTER","fixed")
    thread = read(DEV/"threads/D07.json")
    thread["events"][0]["sender"] = sender
    rows = catalog(DEV)
    engine = engine_for_demo()
    try:
        with engine.begin() as db:
            db.exec_driver_sql("INSERT INTO customer VALUES (?,?)",(api.WORKSPACE,thread["account"]))
        monkeypatch.setattr(api,"ACCOUNT",thread["account"])
        with TestClient(api.app) as client:
            client.post("/session").raise_for_status()
            steps=[]
            replay(client,engine,thread,rows,steps,["payment"])
        first,reply=steps
        assert first["unassisted"]["issues"]==[]
        assert first["after_clerk"]["findings"][0]["action"]=="allocate"
        assert reply["unassisted"]["findings"][0]["posted_actions"]==["D07-alloc"]
        final=reply["after_clerk"]
        assert final["findings"][0]["balance_sen"]==0 and final["findings"][0]["reminders"]=="stopped"
        assert final["findings"][0]["posted_actions"] == ["D07-alloc"]
        assert not final["receipts"] and not final["sends"]
        assert final["state"]=="Open" and not final["closure"]
        with sqlite3.connect(dbpath) as db:
            assert db.execute("SELECT count(*) FROM payment_allocation").fetchone()[0]==0
    finally:
        engine.dispose()


@pytest.mark.parametrize(("instruction", "posted"), [
    ("Do not approve the allocation for INV-D07. Hold it for review.", False),
    ("Approve allocation of 120000 sen from D07-wire to INV-D08.", False),
    ("Approve allocation of 120000 sen from D07-wire to INV-D07.", True),
])
def test_replay_payment_requires_operator_authority_for_exact_scope(desk, monkeypatch, instruction, posted):
    _, dbpath = desk
    monkeypatch.setenv("DESK_ROUTER", "fixed")
    thread = read(DEV/"threads/D07.json")
    thread["events"] = thread["events"][:1]
    thread["events"][0].update(sender="operator", text=instruction)
    monkeypatch.setattr(api, "ACCOUNT", thread["account"])
    engine = engine_for_demo()
    try:
        with engine.begin() as db:
            db.exec_driver_sql("INSERT INTO customer VALUES (?,?)", (api.WORKSPACE, api.ACCOUNT))
        with TestClient(api.app) as client:
            client.post("/session").raise_for_status()
            steps = []
            replay(client, engine, thread, catalog(DEV), steps, ["payment"])
    finally:
        engine.dispose()
    approvals = [entry for entry in steps[0]["interventions"] if entry.get("request", {}).get("decision") == "approve"]
    assert len(approvals) == int(posted)
    with sqlite3.connect(dbpath) as db:
        for table in ("payment_allocation", "payment_ledger"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == int(posted)
        assert db.execute("SELECT balance_sen, reminders FROM payment_balance").fetchall() == [
            (0, "stopped") if posted else (120000, "active")]


def test_scoped_proposal_send_and_close_commands():
    event = dict(sender="operator", text="Approve proposal P-1 version 3 digest digest3.")
    preview = dict(id="P-1", version=3, digest="digest3", preview=dict(action="credit"))
    assert authorizes_preview(event, preview)
    assert not authorizes_preview(event, {**preview, "version": 4})
    assert not authorizes_preview({**event, "sender": "customer"}, preview)
    final = {**preview, "preview": dict(kind="final", complaint="C1", recipient="customer", text="Balance settled.")}
    send = "Send final update for C1 to customer: Balance settled."
    assert authorizes_preview({**event, "text": send}, final)
    assert not authorizes_preview({**event, "text": "Do not " + send}, final)
    close = "Close complaint C1 at revision 3"
    assert authorizes({**event, "text": close}, close)
    assert not authorizes({**event, "text": "Please do not close complaint C1"}, close)


def test_export_joins_browser_independently_and_rejects_mixed_artifacts(tmp_path, monkeypatch):
    from phase9 import evidence_report
    keys = tmp_path/"evaluator/key"
    keys.mkdir(parents=True)
    (keys/"D07.json").write_bytes((DEV/"expectations/D07.json").read_bytes())
    for module in (compare, score, evidence_report):
        monkeypatch.setattr(module, "BENCH", tmp_path)
    for prefix, variant in (("fixed", "fixed"), ("hosted", "openai")):
        config = dict(suite="benchmark", variant=variant, revision="first-run", window_days=90,
                      input_digest="fixtures", host="test-host", prompt="routing/4", schema="issues/4",
                      python="3.12", sqlite="3", packages={"fastapi":"test"}, runner_sha256="runner",
                      date="2026-12-03", repeats="three resets")
        trace = tmp_path/f"{prefix}-initial.jsonl"
        browser = tmp_path/f"{prefix}-browser.jsonl"
        reviews = tmp_path/f"{prefix}-review.csv"
        runs = [dict(thread="D07", attempt=i, steps=[], error="TimeoutError") for i in (1, 2, 3)]
        trace.write_text("\n".join(map(json.dumps, [config, *runs])))
        browser.write_text(json.dumps(dict(thread="D07", variant=variant, ms=900,
            events=[dict(event=1, ms=900), dict(event=2, ms=2005, failed=False)])))
        write_browser_manifest(browser, score.trace_digest(trace), config)
        part = tmp_path/f"{prefix}-continuation.jsonl"
        part.write_bytes(browser.read_bytes())
        binding = read(manifest_path(browser))
        binding["parts"] = {part.name: score.trace_digest(part)}
        manifest_path(browser).write_text(json.dumps(binding))
        grade = dict(thread="D07", first_correct=0, later_correct=0, whole_sequence=0, avoidable=0, variant=variant,
                     trace_sha256=score.trace_digest(trace), attempt=1, event=1,
                     browser_manifest_sha256=score.trace_digest(manifest_path(browser)))
        with reviews.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=grade)
            writer.writeheader()
            writer.writerow(grade)

    output = tmp_path/"metrics.csv"
    compare.export_metrics(tmp_path, output)
    with output.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 12 and all(row["run_status"] == "missing observation" for row in rows)
    assert (rows[0]["first_attempt_browser_ms"], rows[1]["reply_to_visible_outcome_ms"],
            rows[1]["reply_technical_failure"], rows[3]["reply_to_visible_outcome_ms"]) == ("900", "2005", "False", "")

    other = tmp_path/"other.jsonl"
    other.write_bytes(browser.read_bytes().replace(b"2005", b"6000"))
    write_browser_manifest(other, score.trace_digest(trace), config)
    with pytest.raises(ValueError, match="reviewed measurement"):
        score.summarize(trace, reviews, other)
    original = browser.read_bytes()
    browser.write_bytes(other.read_bytes())
    with pytest.raises(ValueError, match="Browser artifact"):
        compare.export_metrics(tmp_path, tmp_path/"invalid.csv")
    assert not (tmp_path/"invalid.csv").exists()
    browser.write_bytes(original)
    for field in ("revision", "input_digest", "window_days", "runner_sha256"):
        # Each variant can be consistently bound on its own and still be incomparable.
        other_config = dict(config, **{field: "another-run"})
        trace.write_text("\n".join(map(json.dumps, [other_config, *runs])))
        binding.update(config=other_config, trace_sha256=score.trace_digest(trace))
        manifest_path(browser).write_text(json.dumps(binding))
        grade.update(trace_sha256=score.trace_digest(trace), browser_manifest_sha256=score.trace_digest(manifest_path(browser)))
        with reviews.open("w",newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=grade)
            writer.writeheader()
            writer.writerow(grade)
        assert score.summarize(trace,reviews,browser)["attempted"] == 1
        with pytest.raises(ValueError, match=f"matching {field}"):
            compare.export_metrics(tmp_path,tmp_path/"mixed.csv")
        assert not (tmp_path/"mixed.csv").exists()
    part.write_bytes(other.read_bytes())
    with pytest.raises(ValueError, match="continuation"):
        score.summarize(trace, reviews, browser)

    # A broken browser pipe occurs after the API result is saved, before the
    # scripted clerk starts. This partial attempt must survive the real exporter.
    part.write_bytes(original)
    runs[0].update(steps=[dict(event=1, status="completed", error=None,
                              shortlist={"candidates":[]}, decision={"claims":[]}, trace={}, imports=[])],
                   error="BrokenPipeError")
    trace.write_text("\n".join(map(json.dumps, [config, *runs])))
    binding["config"] = config
    binding["trace_sha256"] = score.trace_digest(trace)
    manifest_path(browser).write_text(json.dumps(binding))
    grade.update(trace_sha256=score.trace_digest(trace), browser_manifest_sha256=score.trace_digest(manifest_path(browser)))
    with reviews.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=grade)
        writer.writeheader()
        writer.writerow(grade)
    hosted, fixed = evidence_report.outcomes(tmp_path)
    assert hosted["thread"] == fixed["thread"] == "D07"
    assert hosted["disposition"] == "incorrect or unobserved reply (BrokenPipeError)"
    assert hosted["scripted_http_operations"] is None and hosted["scripted_wait_decisions"] is None


@pytest.mark.skipif(os.getenv("DESK_E2E")!="1",reason="Browser depends on the built clerk UI and Chrome")
def test_browser_times_displayed_payment_evidence(tmp_path):
    output = tmp_path/"browser.jsonl"
    trace = tmp_path/"development-api.jsonl"
    subprocess.run([sys.executable, "-m", "phase9.run", "development", "fixed", str(trace)],
                   check=True, timeout=180)
    header, *runs = score.records(trace)
    assert len(runs) == 36 and all(run["steps"] and not run["error"] for run in runs)
    subprocess.run([sys.executable,"-m","phase9.latency","fixed",str(output),
                    "--suite","development","--threads","D07","D10","--trace",str(trace)],check=True,timeout=90)
    binding = read(manifest_path(output))
    assert all(header[key] == value for key, value in binding["config"].items())
    assert binding["trace_sha256"] == score.trace_digest(trace)
    assert binding["browser_sha256"] == score.trace_digest(output)
    observations = {row["thread"]: row for row in score.records(output)}
    first, reply = observations["D07"]["events"]
    assert not first["failed"] and "transfer-D07-wire@1" in first["sources"]
    assert ["allocation_sen", "120000 sen"] in first["figures"]
    assert any("AR clerk" in text for text in first["visible"])
    assert not reply["failed"] and "allocation-D07-post@1" in reply["sources"]
    assert ["due_sen", "RM0.00"] in reply["figures"]
    assert any("Reminders" in text and "stopped" in text for text in reply["visible"])
    compound = observations["D10"]["events"][0]
    panel = " ".join(compound["visible"])
    assert not compound["failed"] and all(category + " · " in panel for category in ("delivery", "price", "payment"))
    assert "after any credit posts" in panel
    assert {"receipt-D10-signed@1", "invoice-D10-bill@1", "transfer-D10-wire@1"} <= set(compound["sources"])
    assert "agreement-D10-terms@1" not in compound["sources"]
