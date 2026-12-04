"""Field contracts for the registered, fictional source producers."""
import csv
import io
import json
import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Export(Payload):
    adapter: str
    filename: str = Field(min_length=1, max_length=255)
    content: str = Field(max_length=2_000_000)


COMMON = "source_id version workspace account"
AGREEMENT = "agreement_id order line sku unit currency min_boxes max_boxes effective_from effective_to acceptance unit_sen terms supersedes_id"
POSTING = "invoice transfer_id applied_sen entry_type origin_action posted_utc reversal_ref"
COMPONENTS = "invoice remedy external_id status components total_sen"
PAYMENT_HISTORY = frozenset({"allocation_preview", "allocation_receipt", "finance_search"})
REGISTRY = {
    "invoice": ("billing", "invoice order line sku order_date currency unit billed_boxes unit_sen terms"),
    "dispatch": ("warehouse", "order line sku shipment unit ship_date dispatched_boxes final"),
    "receipt": ("receiving", "shipment line receipt_id receiving_event coverage unit signed accepted_boxes"),
    "fulfillment": ("warehouse", "shipment line coverage unit final unshipped_boxes disposition"),
    "replacement_authorization": ("warehouse", "order coverage quantity_boxes unit approved"),
    "agreement": ("sales", AGREEMENT),
    "amendment": ("sales", AGREEMENT),
    "remittance": ("finance", "reference invoice currency amount_sen remittance"),
    "transfer": ("finance", "transfer_id reference invoice currency received_sen state remittance"),
    "allocation": ("finance", POSTING),
    "ledger_entry": ("finance", POSTING),
    "allocation_preview": ("finance", "invoice transfer_id amount_sen status created_utc"),
    "allocation_receipt": ("finance", "invoice transfer_id amount_sen request_key payload status receipt_id"),
    "finance_search": ("finance", "invoice currency candidate_count scope_account result"),
    "approval": ("operator", COMPONENTS),
    "billing_completion": ("billing", COMPONENTS),
    "replacement_completion": ("receiving", "invoice remedy status shipment line receipt_id receiving_event unit signed accepted_boxes"),
}


class InvalidExport(ValueError):
    pass


def validate(kind, fields, scope):
    if (fields["workspace"], fields["account"]) != scope:
        raise ValueError("row is outside the session account")
    optional = {"supersedes_id", "reversal_ref", "acceptance"}
    if kind in {"agreement", "amendment"}:
        if not fields["line"] and not fields["sku"]:
            raise ValueError("agreement needs a line or SKU")
        optional.update({"line", "sku"})
    if kind == "amendment":
        optional.remove("supersedes_id")
    if kind in {"transfer", "remittance"}:
        optional.update({"invoice", "remittance", "reference"})
    if kind == "dispatch":
        optional.add("final")
    for name, value in fields.items():
        if not value.strip() and name not in optional:
            raise ValueError(f"missing {name}")
        if name.endswith(("_boxes", "_sen")) or name in {"version", "candidate_count"}:
            if not re.fullmatch(r"0|[1-9][0-9]{0,17}", value):
                raise ValueError(f"{name} requires a non-negative decimal integer")
        if name in {"order_date", "ship_date", "effective_from", "effective_to"}:
            date.fromisoformat(value)
        if name in {"posted_utc", "created_utc"}:
            stamp = datetime.fromisoformat(value)
            if stamp.utcoffset() is None or stamp.utcoffset().total_seconds() != 0:
                raise ValueError("source timestamp must be UTC")
    if fields["version"] == "0" or not re.fullmatch(r"[\w.-]+", fields["source_id"]):
        raise ValueError("invalid source ID or version")
    if fields.get("unit", "box") != "box" or fields.get("currency", "MYR") != "MYR":
        raise ValueError("expected whole boxes and MYR")
    for flag in ("signed", "approved", "final"):
        if flag in fields and fields[flag] not in {"yes", "no", "unknown", ""}:
            raise ValueError(f"invalid {flag} flag")
    if "min_boxes" in fields and (int(fields["min_boxes"]) > int(fields["max_boxes"])
                                  or fields["effective_from"] > fields["effective_to"]):
        raise ValueError("invalid quantity band or effective dates")
    if kind == "finance_search" and fields["scope_account"] != scope[1]:
        raise ValueError("search is outside the session account")
    if kind in {"allocation_preview", "allocation_receipt"}:
        expected_status = "unapproved" if kind == "allocation_preview" else "committed"
        if fields["status"] != expected_status or int(fields["amount_sen"]) <= 0:
            raise ValueError(f"expected a positive {expected_status} allocation amount")
    if "components" in fields:
        items = json.loads(fields["components"])
        if not isinstance(items, list) or not items:
            raise ValueError("expected itemized components")
        for item in items:
            if (not isinstance(item, dict)
                or not all(isinstance(item.get(k), str) and item[k].strip()
                           for k in ("component_id", "reason", "line", "coverage"))
                or not all(type(item.get(k)) is int and item[k] >= 0
                           for k in ("quantity_boxes", "amount_sen"))):
                raise ValueError("invalid remedy component")
        if sum(i["amount_sen"] for i in items) != int(fields["total_sen"]):
            raise ValueError("components disagree with total_sen")


def parse(export, scope, sender=None):
    entry = REGISTRY.get(export.adapter)
    if not entry or (sender is not None and sender != entry[0]):
        raise InvalidExport("Unregistered adapter or sender for this export.")
    stream = io.StringIO(export.content, newline="")
    reader = csv.reader(stream, strict=True)
    rows = []
    try:
        header = next(reader, [])
        expected = set((COMMON + " " + entry[1]).split())
        if export.adapter == "dispatch" and "final" not in header:
            expected.remove("final")
        if len(header) != len(expected) or set(header) != expected:
            raise ValueError("header does not match the adapter contract")
        # Use the CSV reader's physical positions, including embedded newlines.
        start = stream.tell()
        raw_header = export.content[:start]
        line = reader.line_num + 1
        for cells in reader:
            fields = dict(zip(header, cells, strict=True))
            validate(export.adapter, fields, scope)
            end = stream.tell()
            rows.append((fields, line, raw_header, export.content[start:end]))
            start, line = end, reader.line_num + 1
    except (ValueError, csv.Error) as exc:
        raise InvalidExport(f"CSV row {locals().get('line', 1)}: {exc}") from exc
    if not rows:
        raise InvalidExport("The export has no data rows.")
    return rows
