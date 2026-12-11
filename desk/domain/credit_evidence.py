"""Verify the current billing evidence for an immutable credit posting."""
import json
from operator import itemgetter


def credit_matches(effect, fields):
    approved = effect.get("components") or [effect["component"]]
    by_id = itemgetter("component_id")
    return (fields["status"] == "posted" and int(fields["total_sen"]) == effect["amount_sen"]
            and sorted(json.loads(fields["components"]), key=by_id) == sorted(approved, key=by_id))


def current_receipts(inventory, invoice, remedy, effect, original, external, conflicts):
    # A rejected partial receipt with a different identity never posted. Only
    # another exact completion could compete with the receipt we actually used.
    related = {ref: s["fields"] for ref, s in inventory.sources.items()
               if s["current"] and s["kind"] == "billing_completion"
               and (s["id"] == original or s["fields"]["external_id"] == external
                    or (s["fields"]["remedy"] == remedy and s["fields"]["invoice"] == invoice
                        and credit_matches(effect, s["fields"])))}
    verified = (any(f["source_id"] == original for f in related.values()) and not conflicts.intersection(related)
                and all(f["remedy"] == remedy and f["invoice"] == invoice and f["external_id"] == external
                        and credit_matches(effect, f) for f in related.values()))
    return verified, related
