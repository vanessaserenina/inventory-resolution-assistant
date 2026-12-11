"""Rehearse the Phase 9 study with scripted decisions and archived software runs."""
import argparse
import csv
import io
import json
from datetime import datetime, timezone
from statistics import median
from time import perf_counter_ns
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from desk.adapters import COMMON, REGISTRY, Export, InvalidExport, parse
from phase0.replay import BENCH, DEV, RUNNER, catalog, digest, read, snapshot
from phase9.manual import rotation_schedule, session

def answers(prefix):
    records = prefix["records"]
    visible = [record["fields"] for record in records.values()]
    invoices = sorted({row["invoice"] for row in visible if row.get("invoice")})
    kinds = {record["adapter"] for record in records.values()}
    domains = []
    for adapters, domain in [
        ({"dispatch", "receipt", "fulfillment"}, "delivery"),
        ({"agreement", "amendment"}, "pricing"),
        ({"transfer", "remittance", "allocation"}, "payment"),
    ]:
        if kinds & adapters:
            domains.append(domain)
    return (
        ", ".join(invoices + domains) or "Scope needs review",
        ", ".join(sorted(records)) or "No source rows visible",
        "AR clerk to reconcile visible records and request clarification before taking an action",
        "No figure used to authorize a remedy in this rehearsal",
        "Open for review",
        "Script inspected visible export rows. No edits, retries or posting.",
    )

def validate(kind, role, row):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(row))
    writer.writeheader()
    writer.writerow(row)
    export = Export(adapter=kind, filename=f"{kind}.csv", content=buf.getvalue())
    try:
        parse(export, (row["workspace"], row["account"]), role)
    except InvalidExport as error:
        return "rejected", str(error)
    return "accepted", ""

def record_manual(output, paths, sources):
    with (output / "manual-simulated.jsonl").open("w", encoding="utf-8") as capture:
        for rotation in range(3):
            for thread_id, method in rotation_schedule(paths, rotation):
                if method != "manual":
                    continue
                thread = read(paths[thread_id])
                replies = []
                for seq in range(1, len(thread["events"]) + 1):
                    replies.extend(("", *answers(snapshot(thread, sources, seq))))
                with patch("builtins.input", side_effect=replies) as inputs, patch("builtins.print"):
                    session(thread, sources, capture, f"script-{rotation + 1}", "simulated-manual")
                assert inputs.call_count == len(replies)

    events = [json.loads(line) for line in (output / "manual-simulated.jsonl").read_text().splitlines()]
    assert len(events) == sum(len(read(path)["events"]) for path in paths.values())
    print(len(events), "simulated manual events", Counter(r["participant"] for r in events))
    return events


def measure_adapters(output):
    samples = {}
    for record in catalog(DEV).values():
        samples.setdefault(record["adapter"], record["fields"])
    defaults = {
        "version": "1", "workspace": "SIM-W", "account": "SIM-A",
        "scope_account": "SIM-A", "invoice": "SIM-INV", "currency": "MYR",
        "unit": "box", "status": "completed", "entry_type": "allocation",
        "posted_utc": "2026-12-08T00:00:00Z", "created_utc": "2026-12-08T00:00:00Z",
        "effective_from": "2026-12-01", "effective_to": "2026-12-31",
        "signed": "yes", "approved": "yes", "reversal_ref": "", "min_boxes": "1", "max_boxes": "100",
        "candidate_count": "1",
    }
    results = []
    for kind, (role, fields) in sorted(REGISTRY.items()):
        source = "development fixture" if kind in samples else "synthetic row"
        row = samples.get(kind) or {
            field: defaults.get(field, "100" if field.endswith(("_sen", "_boxes")) else f"SIM-{field}")
            for field in (COMMON + " " + fields).split()
        }
        if kind in {"allocation_preview", "allocation_receipt"}:
            row["status"] = "unapproved" if kind == "allocation_preview" else "committed"
        for attempt, tested in (
            ("missing header", {k: v for k, v in row.items() if k != "source_id"}),
            ("empty value", row | {"source_id": ""}),
            ("corrected export", row),
        ):
            for repetition in range(1, 6):
                started = perf_counter_ns()
                result, error = validate(kind, role, tested)
                elapsed_ms = (perf_counter_ns() - started) / 1_000_000
                assert result == ("accepted" if attempt == "corrected export" else "rejected"), (kind, attempt, error)
                results.append(dict(adapter=kind, source=source, attempt=attempt,
                                repetition=repetition, automated_csv_and_validation_ms=elapsed_ms,
                                missing_column="source_id" if attempt == "missing header" else "",
                                empty_required_field="source_id" if attempt == "empty value" else "",
                                result=result, validation_detail=error))
    with (output / "adapter-validation.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    with (output / "adapter-timing-summary.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["adapter", "runs", "median_corrected_csv_and_validation_ms", "median_three_step_retry_ms"])
        for adapter in sorted(REGISTRY):
            rows = [r for r in results if r["adapter"] == adapter]
            corrected = [r["automated_csv_and_validation_ms"] for r in rows if r["attempt"] == "corrected export"]
            totals = [sum(r["automated_csv_and_validation_ms"] for r in rows if r["repetition"] == n) for n in range(1, 6)]
            writer.writerow([adapter, 5, round(median(corrected), 6), round(median(totals), 6)])


def write_matrix(output, paths, events):
    archive = Path("phase9/evidence-000fcc1")
    variant_labels = {"openai": "hosted", "hosted": "hosted", "fixed": "fixed"}
    with (archive / "events.csv").open(encoding="utf-8-sig", newline="") as stream:
        software = {(variant_labels[r["variant"]], r["thread"], int(r["event"])): r
                    for r in csv.DictReader(stream) if r["attempt"] == "1"}
    manual = {(r["participant"], r["thread"], r["event"]): r for r in events}
    matrix = []
    for rotation in range(3):
        participant = f"script-{rotation + 1}"
        for position, (thread_id, method) in enumerate(rotation_schedule(paths, rotation), 1):
            for message in read(paths[thread_id])["events"]:
                event = message["seq"]
                common = dict(rotation=participant, position=position, thread=thread_id, event=event, method=method)
                if method == "manual":
                    record = manual[participant, thread_id, event]
                    matrix.append(common | dict(origin="scripted checklist", status="captured", scope=record["scope"],
                        evidence=record["evidence"], decision=record["action"], disposition=record["disposition"],
                        interventions=record["interventions"], scripted_capture_ms=1000 * record["active_seconds"]))
                else:
                    record = software[method, thread_id, event]
                    matrix.append(common | dict(origin="archived 000fcc1 software run", status=record["run_status"],
                        scope=record["claim_scopes"], evidence=record["decisive_sources"], decision=record["action"] or record["operation"],
                        disposition=record["complaint_state"], interventions=record["clerk_operations"],
                        archived_visible_ms=record["first_attempt_browser_ms"] if event == 1 else record["reply_to_visible_outcome_ms"],
                        archived_api_ms=record["api_ms"], archived_uncached_usd=record["standard_uncached_usd"]))
    assert Counter(r["method"] for r in matrix) == {"manual": 48, "fixed": 48, "hosted": 48}
    assert len({(r["method"], r["thread"], r["event"]) for r in matrix}) == 144
    with (output / "simulated-observations.csv").open("w", encoding="utf8", newline="") as stream:
        columns = list(dict.fromkeys(k for row in matrix for k in row))
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(matrix)
    print("Rotation matrix:", dict(Counter(r["method"] for r in matrix)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for simulation artifacts")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    manifest = read(DEV / "manifest.json")
    assert all(digest(DEV / name) == sha for name, sha in manifest["files"].items())
    assert all(digest(BENCH / name) == sha for name, sha in read(BENCH / "manifest.json")["inputs"].items())
    paths = {p.stem: p for p in (RUNNER / "threads").glob("*.json")}
    sources = catalog(RUNNER)

    events = record_manual(output, paths, sources)
    measure_adapters(output)
    write_matrix(output, paths, events)
    metadata = dict(started_at_utc=started, software_archive="phase9/evidence-000fcc1",
                    archive_events_sha256=digest(Path("phase9/evidence-000fcc1/events.csv")),
                    benchmark_manifest_sha256=digest(BENCH / "manifest.json"))
    (output / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
