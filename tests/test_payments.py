"""Phase 6 development fixtures through the ordinary clerk and finance routes."""
import json
import re
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import permutations

import pytest
from sqlalchemy.exc import IntegrityError

from desk.adapters import Export, InvalidExport, parse
from desk.db import engine_for_demo
from desk.intake import save_export
from desk.proposals import Decision, decide
from desk.seed import ACCOUNT, OPERATOR, WORKSPACE
from test_delivery import Branch, record, token
from test_intake import desk, export
from test_routing import drain


class Payment(Branch):
    def __init__(self, call, fixture="D07", second=False):
        self.call = call
        self.case_id = self.open(fixture) if not second else call("/inbox/events", dict(
            message_id="repeat-wire", sender="customer", text="Please check that wire again."))["case_id"]
        self.path = "/cases/" + self.case_id
        if not second:
            self.import_row(export("invoice", fixture))
            self.import_row(export("transfer", fixture))
            if fixture != "D09":
                self.import_row(export("remittance", fixture))
        case = self.case()
        msg = case["messages"][0]
        response = call(self.path+"/issues", dict(expected_revision=case["facts_revision"],
            request_key=self.case_id, message=msg["id"], claims=[dict(category="payment", invoice="INV-"+fixture,
            span=msg["body"], reference="BANK-"+fixture+"-wire")]), method="PUT")
        self.issue = response["issues"][0]["id"]

    def finding(self):
        return self.case()["payment_findings"][-1]


def financial_state(path):
    with sqlite3.connect(path) as db:
        return tuple(db.execute("SELECT * FROM " + table + " ORDER BY 1,2,3").fetchall()
                     for table in ("payment_allocation", "payment_ledger", "payment_balance", "action_receipt"))


def decision_after_restart(preview, key="decision"):
    # Each boot runs the ordinary HTTP endpoints against the same durable database.
    # The first approving process has exited before the replaying process starts.
    script = """import asyncio, json, sys
from httpx import ASGITransport, AsyncClient
from desk.api import app
p, payload = json.loads(sys.stdin.read())
async def approve():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://desk.test") as client:
        (await client.post("/session")).raise_for_status()
        result = await client.post("/proposals/"+p+"/decisions", json=payload)
        result.raise_for_status()
        print(json.dumps(result.json()))
asyncio.run(approve())
"""
    payload = dict(**token(preview), request_key=key, decision="approve")
    result = subprocess.run([sys.executable, "-c", script], text=True, capture_output=True, check=True,
                            input=json.dumps([preview["id"], payload]))
    return json.loads(result.stdout)


def customer_note(call, text, *, thread=None):
    return call("/inbox/events", dict(thread_ref=thread, message_id=text, sender="customer", text=text))["case_id"]


def correct_bank_reference(p):
    for kind in ("transfer", "remittance"):
        assert p.import_row(export(kind, "D07", version=2, reference="BANK-corrected"))["status"] == "accepted"


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("reply", [
    "My approval for BANK-D07-wire is no longer valid.",
    "My approval is no longer valid for BANK-D07-wire.",
    "My approval for BANK-D07-wire is no longer effective.",
    "My approval is no longer effective for BANK-D07-wire.",
    "My approval is void for BANK-D07-wire.",
    "My approval no longer applies to BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but is void for BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not valid for BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not the transfer BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not transfer reference BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not for the bank transfer BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not for transfer ID BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not for the payment with reference BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but not for payment ref. BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire but no longer valid for BANK-D07-wire.",
    "My approval is null and void for BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire. It is withdrawn for BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire, as confirmed. It is withdrawn for BANK-D07-wire.",
    "My approval is valid for BANK-D08-wire (as confirmed). It is withdrawn for BANK-D07-wire.",
    "My approval covers BANK-D08-wire but does not cover BANK-D07-wire.",
    "My approval covers all transfers except BANK-D07-wire.",
    "My approval covers BANK-D08-wire but excludes BANK-D07-wire.",
    "My approval covers BANK-D08-wire. However, it does not cover BANK-D07-wire.",
    "My approval covers only BANK-D08-wire.",
    "Of BANK-D07-wire and BANK-D08-wire, my approval covers only BANK-D08-wire.",
    "My approval does not cover any transfer other than BANK-D08-wire.",
    "My approval excludes both BANK-D07-wire and BANK-D08-wire except BANK-D08-wire.",
])
def test_named_approval_change_survives_restart_and_replay(desk, reverse, reply):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    first, second = ("D08", "D07") if reverse else ("D07", "D08")
    thread = customer_note(call, f"I approve the allocation of BANK-{first}-wire.")
    customer_note(call, f"I approve the allocation of BANK-{second}-wire.", thread=thread)
    saved = a.preview()
    assert saved["preview"]["action"] == b.preview()["preview"]["action"] == "allocate"
    customer_note(call, reply, thread=thread)
    initial = financial_state(path)
    a.decision(saved, status=409)
    for payment, action in [(a, "request"), (b, "allocate")]:
        preview = payment.preview()
        assert preview["preview"]["action"] == action
        receipt = decision_after_restart(preview, key=action)
        assert receipt["effect"]["action"] == action
        after = financial_state(path)
        assert decision_after_restart(preview, key=action) == receipt
        assert financial_state(path) == after
        assert (a.finding()["balance_sen"], a.finding()["reminders"]) == (120000, "active")
        if action == "request":
            assert after[:3] == initial[:3] and len(after[3]) == len(initial[3]) + 1
        else:
            assert (b.finding()["balance_sen"], b.finding()["reminders"]) == (0, "stopped")
            assert [len(rows) - len(old) for rows, old in zip(after, initial)] == [1, 1, 0, 2]


@pytest.mark.parametrize("revision,reply,old_reading", [
    ("046_approval_status", "My approval is no longer valid for BANK-D07-wire.", None),
    ("047_approval_target", "My approval is no longer effective for BANK-D07-wire.", None),
    ("048_approval_scope", "My approval is valid for BANK-D08-wire but is void for BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid but is void for BANK-D07-wire."),
    ("049_shared_approval", "My approval is valid for BANK-D08-wire but not valid for BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid but not valid for BANK-D07-wire."),
    ("050_coordinated_status", "My approval is valid for BANK-D08-wire but not the transfer BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid but not the transfer BANK-D07-wire."),
    ("051_labeled_status", "My approval is valid for BANK-D08-wire but not for the bank transfer BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid but not for the bank transfer BANK-D07-wire."),
    ("053_approval_exclusions", "My approval is valid for BANK-D08-wire (as confirmed). It is withdrawn for BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid (as confirmed). It is withdrawn for BANK-D07-wire."),
    ("054_approval_coverage", "My approval covers BANK-D08-wire but excludes BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid but excludes BANK-D07-wire."),
])
def test_upgrade_explicit_approval_target_corrects_both_saved_previews(desk, monkeypatch, revision, reply, old_reading):
    from alembic import command
    from alembic.config import Config
    from desk import payment_scope

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    a, b = Payment(call), Payment(call, "D08")
    thread = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    customer_note(call, "I approve the allocation of BANK-D08-wire.", thread=thread)
    with monkeypatch.context() as legacy:
        legacy.setattr(payment_scope, "approval_scope",
                       lambda text, aliases, candidate=None: (old_reading if old_reading and text == reply else text, False))
        customer_note(call, reply, thread=thread)
        previews = [a.preview(), b.preview()]
        assert [p["preview"]["action"] for p in previews] == ["allocate", "request"]
    before = financial_state(path)
    command.upgrade(config, "head")
    for payment, preview, action in zip((a, b), previews, ("request", "allocate")):
        payment.decision(preview, status=409)
        assert payment.preview()["preview"]["action"] == action
    assert financial_state(path) == before


@pytest.mark.parametrize("revision,reply,old_reading,other_action", [
    ("052_withdrawal_scope", "My approval is valid for BANK-D08-wire. It is withdrawn for BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid. It is withdrawn for BANK-D07-wire.", "allocate"),
    ("052_withdrawal_scope", "My approval is valid for BANK-D08-wire but not for BANK-OTHER-wire or the other transfer we discussed.",
     "My approval for BANK-D08-wire is valid. Approval for BANK-OTHER-wire or the other is not transfer we discussed.",
     "request"),
    ("053_approval_exclusions", "My approval covers BANK-D08-wire but does not cover BANK-D07-wire.",
     "My approval covers BANK-D08-wire but does not cover BANK-D07-wire.", "allocate"),
    ("054_approval_coverage", "My approval covers all transfers except BANK-D07-wire.",
     "My approval for all transfers except BANK-D07-wire is valid.", "allocate"),
    ("054_approval_coverage", "My approval covers BANK-D08-wire. However, it does not cover BANK-D07-wire.",
     "My approval for BANK-D08-wire is valid. However, it does not cover BANK-D07-wire.", "allocate"),
    ("055_transfer_exceptions", "My approval covers only BANK-D08-wire.",
     "My approval for only BANK-D08-wire is valid.", "allocate"),
    ("056_exclusive_coverage", "My approval covers neither BANK-D07-wire nor BANK-D08-wire.",
     "My approval for neither BANK-D07-wire nor BANK-D08-wire is valid.", "request"),
    ("057_conditional_coverage", "My approval neither covers BANK-D07-wire nor covers BANK-D08-wire.",
     "My approval neither covers BANK-D07-wire nor covers BANK-D08-wire.", "request"),
])
def test_upgrade_rechecks_previously_eligible_exclusions(desk, monkeypatch, revision, reply, old_reading, other_action):
    from alembic import command
    from alembic.config import Config
    from desk import payment_scope

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    a, b = Payment(call), Payment(call, "D08")
    thread = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    customer_note(call, "I approve the allocation of BANK-D08-wire.", thread=thread)
    with monkeypatch.context() as legacy:
        legacy.setattr(payment_scope, "approval_scope",
                       lambda text, aliases, candidate=None: (old_reading if text == reply else text, False))
        customer_note(call, reply, thread=thread)
        saved = [a.preview(), b.preview()]
        assert [p["preview"]["action"] for p in saved] == ["allocate", "allocate"]
    before = financial_state(path)
    command.upgrade(config, "head")
    for payment, preview, action in zip((a, b), saved, ("request", other_action)):
        if action == "request":
            payment.decision(preview, status=409)
        assert payment.preview()["preview"]["action"] == action
    assert financial_state(path) == before


@pytest.mark.parametrize("reply,expected", [
    ('Our authorization was withdrawn for "Batch.Only If" and wire-B.', {"Batch.Only If", "wire-B"}),
    ("Consent is no longer valid for WIRE-b.", {"wire-B"}),
    ("My approval is no longer valid for the allocation of transfer reference wire-B.", {"wire-B"}),
    ('My approval has been withdrawn for the transfer identified by "Batch.Only If".', {"Batch.Only If"}),
    ("Our approval is still valid for wire-B.", set()),
    ("My approval has an unresolved status for wire-B.", {"wire-B"}),
    ("My approval is on hold for wire-B.", {"wire-B"}),
    ("Our approval lapses for wire-B.", {"wire-B"}),
    ('My approval is valid for "Batch.Only If" and void for wire-B.', {"wire-B"}),
    ('My approval is void for wire-B but valid for "Batch.Only If".', {"wire-B"}),
    ('My approval for wire-B is void but remains valid for "Batch.Only If".', {"wire-B"}),
    ('My approval is valid for "Batch.Only If" and not yet cleared for wire-B.', {"wire-B"}),
    ('My approval is valid for "Batch.Only If" but under finance review for wire-B.', {"wire-B"}),
    ('My approval is void for wire-B, but still in effect for "Batch.Only If".', {"wire-B"}),
    ('My approval is valid for "Batch.Only If", but please check the receipt for wire-B.', set()),
    ('My approval is valid for "Batch.Only If", not valid for wire-B.', {"wire-B"}),
    ('My approval is valid for "Batch.Only If" but not wire-B.', {"wire-B"}),
    ('My approval is valid for wire-A and not the allocation of transfer reference "Batch.Only If".',
     {"Batch.Only If"}),
    ('My approval is valid for wire-A but not the transfers wire-B and wire-C.', {"wire-B", "wire-C"}),
    ('My approval is valid for wire-A but not either wire-B or wire-C.', {"wire-B", "wire-C"}),
    ('My approval is valid for wire-A but not these transfers: wire-B and wire-C.', {"wire-B", "wire-C"}),
    ('My approval is valid for wire-A but not the bank ref: wire-B.', {"wire-B"}),
    ('My approval is valid for wire-A but not transfer reference number wire-B.', {"wire-B"}),
    ('My approval is valid for wire-A but not transfer reference Number One.', {"Number One"}),
    ('My approval is valid for wire-A but not the transfer wire-unknown.', set()),
    ('My approval is valid for wire-A but not for the bank transfer wire-B and the payment with ID wire-C.',
     {"wire-B", "wire-C"}),
    ('My approval is valid for wire-A but not for the incoming deposit labeled "Batch.Only If" until wire-C clears.',
     {"Batch.Only If"}),
    ('My approval is valid for wire-A but not for wire-B and the deposit labeled "Batch.Only If".',
     {"wire-B", "Batch.Only If"}),
    ('My approval is valid for wire-A. It has been revoked for "Batch.Only If".', {"Batch.Only If"}),
    ('My approval is valid for payment ref. wire-A, wire-C. It is withdrawn for wire-B.', {"wire-B"}),
    ('My approval is valid for wire-A. The shipment is late. It is withdrawn for wire-B.', set()),
    ('My approval covers wire-A. The warranty does not cover wire-B.', set()),
    ('My approval covers wire-A. The warranty expired. However, it excludes wire-B.', set()),
    ('My approval covers wire-A; however, it excludes wire-B and wire-C.', {"wire-B", "wire-C"}),
    ('My approval covers all transfers, with the exception of wire-B and "Batch.Only If".', {"wire-B", "Batch.Only If"}),
    ('My approval is valid for all transfers. Except for wire-B.', {"wire-B"}),
    ('My approval still stands, except wire-B.', {"wire-B"}),
    ('My approval covers wire-A and wire-B, except: wire-B.', {"wire-B"}),
    ('My approval includes wire-A but excludes wire-B.', {"wire-B"}),
    ('My approval covers wire-A and it explicitly excludes wire-B.', {"wire-B"}),
    ('My approval covers wire-A but does expressly exclude wire-B.', {"wire-B"}),
    ('My approval covers all transfers but with the exception of wire-B.', {"wire-B"}),
    ('My approval covers wire-A except when finance verifies wire-B.', {"wire-A"}),
    ('My approval does not cover wire-B but covers "Batch.Only If".', {"wire-B"}),
    ("My approval covers wire-A and doesn't cover wire-B or wire-C.", {"wire-B", "wire-C"}),
    ('My approval covers wire-A, as previously agreed. It no longer covers wire-B.', {"wire-B"}),
    ('My approval covers wire-A (as confirmed). My approval does not cover wire-B.', {"wire-B"}),
    ('My approval still covers wire-A, as confirmed.', set()),
    ('My approval is valid for wire-A (if finance agrees). It is withdrawn for wire-B.', {"wire-A", "wire-B"}),
    ('My approval is valid for wire-A but not until finance checks the transfer wire-B.', {"wire-A"}),
    ('My approval is valid for wire-A but not wire-B and no longer valid for wire-C.', {"wire-B", "wire-C"}),
    ('My approval is valid for wire-A and wire-B but no longer valid for wire-C.', {"wire-C"}),
    ("My approval is no longer effective for wire-B.", {"wire-B"}),
    ("My approval is still effective for wire-B.", set()),
    ("My approval still applies to wire-B.", set()),
    ("My approval is subject to checking for wire-B.", set()),
    ("My approval is on hold until finance checks for wire-B.", set()),
    ("Please send confirmation of the receipt for wire-B.", set()),
    ("My approval is conditional on wire-B.", set()),
    ("My approval is not valid for now. Please verify wire-B.", set()),
    ("This approval is conditional on finance checking for wire-B.", set()),
])
def test_postposed_transfer_scope(reply, expected):
    from desk.payment_scope import withdrawal_targets

    assert withdrawal_targets(reply, {"Batch.Only If", "Number One", "wire-A", "wire-B", "wire-C"}) == expected


@pytest.mark.parametrize("reply,expected", [
    ("My approval is conditional on finance checking for BANK-D07-wire.", ("allocate", "request")),
    ("My approval is no longer effective.", ("allocate", "request")),
    ("My approval remains effective for BANK-D07-wire.", ("allocate", "allocate")),
    ("My approval is void for bank reference OTHER-WIRE.", ("allocate", "allocate")),
    ("My approval is void for BANK-OTHER-wire.", ("allocate", "allocate")),
])
def test_approval_status_uses_only_its_direct_transfer(desk, reply, expected):
    call, _ = desk
    a, b = Payment(call), Payment(call, "D08")
    thread = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    customer_note(call, "I approve the allocation of BANK-D08-wire.", thread=thread)
    customer_note(call, reply, thread=thread)
    assert (a.preview()["preview"]["action"], b.preview()["preview"]["action"]) == expected


@pytest.mark.parametrize("shared,reverse", [(False, False), (True, False), (True, True)])
@pytest.mark.parametrize("exclusion", [
    "is valid for BANK-D08-wire but not for the one we discussed",
    "is valid for BANK-D08-wire but not for BANK-OTHER-wire or the other transfer we discussed",
    "is valid for BANK-D08-wire but not for the other transfer we discussed or BANK-OTHER-wire",
    "covers all transfers except the one we discussed",
    "covers BANK-D08-wire but excludes BANK-OTHER-wire or the other transfer we discussed",
])
def test_unidentified_exclusion_rechecks_only_the_complaints_approved_transfers(desk, shared, reverse, exclusion):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    first_ref, second_ref = ("D08", "D07") if reverse else ("D07", "D08")
    first = customer_note(call, f"I approve the allocation of BANK-{first_ref}-wire.")
    thread = customer_note(call, f"I approve the allocation of BANK-{second_ref}-wire.", thread=first if shared else None)
    saved = a.preview()
    assert saved["preview"]["action"] == b.preview()["preview"]["action"] == "allocate"
    before = financial_state(path)
    customer_note(call, f"My approval {exclusion}.", thread=thread)
    assert b.preview()["preview"]["action"] == "request"
    assert a.preview()["preview"]["action"] == ("request" if shared else "allocate")
    if shared:
        a.decision(saved, status=409)
        assert (a.finding()["balance_sen"], a.finding()["reminders"]) == (120000, "active")
    assert financial_state(path) == before
    if shared:
        preview = a.preview()
        receipt = decision_after_restart(preview, key="held")
        assert receipt["effect"]["action"] == "request"
        after = financial_state(path)
        assert after[:3] == before[:3] and len(after[3]) == len(before[3]) + 1
        assert decision_after_restart(preview, key="held") == receipt
        assert financial_state(path) == after


@pytest.mark.parametrize("same_thread,independent_hold,reply,expected", [
    (False, False, "My approval covers only BANK-D08-wire.", ("allocate", "allocate")),
    (True, False, "Of BANK-D08-wire and BANK-OTHER-wire, my approval covers only BANK-D08-wire.", ("allocate", "allocate")),
    (True, True, "My approval does not cover any transfer other than BANK-D08-wire.", ("request", "request")),
    (True, False, "My approval covers BANK-D08-wire only.", ("request", "allocate")),
    (True, False, "My approval now covers only BANK-D08-wire.", ("request", "allocate")),
    (True, False, "My approval is now limited to BANK-D08-wire.", ("request", "allocate")),
    (True, False, "My approval is valid for only BANK-D08-wire.", ("request", "allocate")),
    (True, False, "For INV-D08, my approval covers only BANK-D08-wire.", ("allocate", "allocate")),
    (True, False, "My approval covers BANK-D08-wire only if finance agrees.", ("allocate", "request")),
    (True, False, "My approval is limited to the transfer we discussed.", ("request", "request")),
    (True, False, "My approval only covers BANK-D07-wire or BANK-D08-wire.", ("request", "request")),
    (True, False, "My approval only covers BANK-D08-wire or bank ref. WEST.", ("request", "request")),
    (False, False, "My approval only covers BANK-D07-wire or the transfer we discussed.", ("request", "request")),
    (True, False, "My approval only covers BANK-D08-wire or ADV-D08-wire.", ("request", "allocate")),
    (True, False, "My approval covers only BANK-D08-wire if finance agrees.", ("request", "request")),
    (True, False, "My approval excludes BANK-D07-wire and D08-wire except ADV-D08-wire.", ("request", "allocate")),
])
def test_exclusive_coverage_preserves_scope_and_prior_holds(desk, same_thread, independent_hold, reply, expected):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    first = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    thread = customer_note(call, "I approve the allocation of BANK-D08-wire.", thread=first if same_thread else None)
    if independent_hold:
        customer_note(call, "Do not apply BANK-D08-wire until finance verifies the transfer.", thread=b.case_id)
        assert b.preview()["preview"]["action"] == "request"
    before = financial_state(path)
    customer_note(call, reply, thread=thread)
    assert (a.preview()["preview"]["action"], b.preview()["preview"]["action"]) == expected
    assert financial_state(path) == before


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("reply,held", [
    ("If finance confirms the remittance, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies the RM1200.00 amount, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies the RM1,200.00 remittance, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies RM1,200.00, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance confirms the .50 fee, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies the note from ar@example.com, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies the amount (e.g. against the bank statement), my approval covers only BANK-D08-wire.",
     {"D07", "D08"}),
    ("If finance verifies RM1,200.00 (invoice no. 42), my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies invoice no. 42 for RM1,200.00, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies RM1,200.00 against invoice no. 42, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies Inv. No. AR.42.B, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance verifies invoice ref. ALPHA.BETA, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance verifies invoice number AR.FINAL, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ('If finance verifies invoice no. "May batch. revised", my approval covers only BANK-D08-wire.', {"D07", "D08"}),
    ("If finance verifies invoice no. [scan unclear?], my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance verifies invoice no. pending confirmation, my approval covers the other transfer we discussed.",
     {"D07", "D08"}),
    ("Send the receipt when finance verifies invoice no. 42. My approval covers BANK-D08-wire.", set()),
    ("Send the receipt when finance verifies invoice no. 42.My approval covers BANK-D08-wire.", set()),
    ("If finance verifies invoice no. 42 rev. B, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies invoice no. 42 dated Dec. 10, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance verifies invoice no. 42, dated Dec. 10, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies payment amount, date and dept. report, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance checks the dock doc. WM-42, my approval covers the other transfer we discussed.", {"D07", "D08"}),
    ("If finance verifies invoice no. 42, send a receipt. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send me the receipt by email. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, email the receipt to our billing team. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send the receipt to billing@example.org via courier. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send the receipt by post to Jane Smith. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send the receipt by post to Smith, Jane. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send García López, Ana María the receipt by email. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("Send the receipt to Smith, Jane. If finance agrees, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("Send the receipt to Smith, Jane, then hold BANK-D08-wire.", {"D08"}),
    ("If finance agrees, send the receipt by post to jane smith. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send the receipt by post to Anne-Marie Smith. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send maría de O’Neill the receipt by post. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance agrees, send the receipt by email to Jose\u0301 Luis. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("Send the receipt to anne-marie smith. If finance agrees, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance agrees, send Jane Smith the receipt by post. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("Send me the receipt by email. If finance agrees, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("When the truck arrives, the customer signs the delivery. Tomorrow, my approval covers BANK-D08-wire.", set()),
    ("If finance checks the receipt, invoice no. 42 rev. B and the amount, my approval covers only BANK-D08-wire.",
     {"D07", "D08"}),
    ("If finance verifies RM1,200.00 (per the invoice; see the statement), my approval covers only BANK-D08-wire.",
     {"D07", "D08"}),
    ("If finance verifies RM1,200.00 (per the invoice (no. 42); see the statement), "
     "I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance verifies RM1,200.00 (see statement; hold BANK-D07-wire), my approval covers BANK-D08-wire.",
     {"D07", "D08"}),
    ("If finance verifies RM1,200.00 (hold BANK-D07-wire; see statement), I approve the allocation of BANK-D08-wire.",
     {"D07", "D08"}),
    ("If finance verifies RM1,200.00 (prior approval for BANK-D07-wire; see statement), my approval covers BANK-D08-wire.",
     {"D08"}),
    ("(If finance verifies RM1,200.00, my approval covers only BANK-D08-wire.)", {"D07", "D08"}),
    ("Send the receipt when finance verifies RM1,200.00. My approval covers BANK-D08-wire.", set()),
    ("Send the receipt when finance verifies RM1,200.00.My approval covers BANK-D08-wire.", set()),
    ("Please note that if finance confirms the amount and the bank verifies receipt, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("Bear in mind that only after finance checks BANK-D07-wire, my approval covers BANK-D08-wire.", {"D08"}),
    ("For your confirmation please note that if finance agrees, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("For clarity — if finance confirms receipt, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("Regarding the approval only if finance confirms receipt, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("For clarity — if finance confirms, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("Just so you know if finance confirms the amount, my approval covers the other transfer we discussed.", {"D07", "D08"}),
    ("Please note that if finance confirms receipt, hold BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("Please note that if finance confirms, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("Please send a receipt when it is available. My approval covers BANK-D08-wire.", set()),
    ("Tracking updates arrive when the truck leaves. My approval covers BANK-D08-wire.", set()),
    ("My approval covers BANK-D07-wire only if finance agrees, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance confirms the amount, and if the bank verifies receipt, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance confirms the amount, and only if the bank verifies receipt, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance checks BANK-D07-wire and if the bank verifies receipt, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance checks that my approval for BANK-D07-wire is on file, and if the bank verifies receipt, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance agrees, my approval covers BANK-D07-wire, and if the bank verifies receipt, my approval covers BANK-D08-wire.", {"D07", "D08"}),
    ("If finance agrees, and if the bank verifies receipt, hold BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance agrees, and if the bank verifies receipt, I approve the allocation of BANK-D08-wire.", {"D08"}),
    ("If finance agrees, and if the bank verifies receipt, my approval covers the other transfer we discussed.", {"D07", "D08"}),
    ("If finance confirms the amount, date and payee, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance checks the amount, date, and reference BANK-D07-wire, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance checks the approval number, my account and the date, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance verifies that my approval is on file, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If the archive shows my approval is on file, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If you check, my approval covers BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance verifies that my approval is on file then my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies that my approval is on file my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance agrees my approval covers BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance agrees, my approval covers BANK-D07-wire, if finance agrees, my approval covers BANK-D08-wire.", {"D07", "D08"}),
    ("If finance checks that my approval for BANK-D07-wire is on file, my approval covers BANK-D08-wire.", {"D08"}),
    ("If you verify the amount, check the date and confirm the payee, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If you verify BANK-D07-wire, check the date, confirm the payee, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance checks the amount, we verify the payee, my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If you verify the amount, check the date, then hold BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance agrees, hold BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("If finance agrees, and please hold BANK-D07-wire, my approval covers BANK-D08-wire.", {"D07"}),
    ("Only if finance agrees, then my approval covers only BANK-D07-wire and BANK-D08-wire.", {"D07", "D08"}),
    ("Until finance confirms the remittance my approval covers only BANK-D08-wire.", {"D07", "D08"}),
    ("If finance verifies BANK-D07-wire, my approval covers BANK-D08-wire.", {"D08"}),
    ("If finance confirms, my approval covers BANK-D08-wire and is valid for BANK-D07-wire.", {"D07", "D08"}),
    ("If finance confirms, my approval covers all transfers except BANK-D07-wire.", {"D07", "D08"}),
    ("My approval covers neither BANK-D07-wire nor BANK-D08-wire.", {"D07", "D08"}),
    ("My approval neither covers BANK-D07-wire nor covers BANK-D08-wire.", {"D07", "D08"}),
    ("My approval neither covers BANK-D08-wire nor includes ADV-D08-wire.", {"D08"}),
    ("My approval neither authorizes BANK-D07-wire nor permits BANK-D08-wire.", {"D07", "D08"}),
    ("My approval neither expressly covers BANK-D07-wire, nor explicitly includes BANK-D08-wire.", {"D07", "D08"}),
    ("My approval neither covers BANK-D08-wire nor includes the other transfer we discussed.", {"D07", "D08"}),
    ("My approval applies to neither BANK-D08-wire nor ADV-D08-wire.", {"D08"}),
    ("My approval covers neither BANK-D08-wire nor the other transfer we discussed.", {"D07", "D08"}),
])
def test_conditional_and_negative_coverage(desk, reverse, reply, held):
    call, path = desk
    transfers = {code: Payment(call, code) for code in ("D07", "D08")}
    thread = None
    for code in reversed(transfers) if reverse else transfers:
        thread = customer_note(call, f"I approve the allocation of BANK-{code}-wire.", thread=thread)
    saved = {code: payment.preview() for code, payment in transfers.items()}
    assert all(p["preview"]["action"] == "allocate" for p in saved.values())
    before = financial_state(path)
    customer_note(call, reply, thread=thread)
    for code, payment in transfers.items():
        fresh = payment.preview()
        if code not in held:
            assert fresh["preview"]["action"] == "allocate"
            continue
        payment.decision(saved[code], status=409)
        assert fresh["preview"]["action"] == "request"
        receipt = payment.decision(fresh, key=code)
        assert receipt["effect"]["action"] == "request"
        assert payment.decision(fresh, key=code) == receipt
        assert (payment.finding()["balance_sen"], payment.finding()["reminders"]) == (120000, "active")
    after = financial_state(path)
    assert after[:3] == before[:3]
    assert len(after[3]) == len(before[3]) + len(held)


@pytest.mark.parametrize("revision,reply", [
    ("060_conditional_subject", "If finance verifies the amount, and if the bank verifies receipt, "
     "my approval covers only BANK-D08-wire."),
    ("061_joined_payment_conditions", "Please note that if finance confirms the amount and the bank verifies receipt, "
     "my approval covers only BANK-D08-wire."),
    ("062_prefaced_payment_conditions", "For clarity — if finance confirms receipt, my approval covers only BANK-D08-wire."),
    ("063_conditional_clause_scope", "If finance verifies the RM1,200.00 remittance, my approval covers only BANK-D08-wire."),
    ("064_payment_clause_punctuation", "If finance verifies RM1,200.00 (invoice no. 42), my approval covers only BANK-D08-wire."),
    ("065_payment_source_notes", "If finance verifies invoice no. 42 for RM1,200.00, my approval covers only BANK-D08-wire."),
    ("066_payment_document_references", "If finance verifies invoice no. 42 rev. B, my approval covers only BANK-D08-wire."),
    ("067_payment_reference_fragments", "If finance verifies invoice no. 42, dated Dec. 10, my approval covers only BANK-D08-wire."),
])
def test_upgrade_rechecks_saved_conditional_approval(desk, monkeypatch, revision, reply):
    from alembic import command
    from alembic.config import Config
    from desk import payment_scope

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    a, b = Payment(call, "D07"), Payment(call, "D08")
    thread = customer_note(call, "I approve the allocation of BANK-D08-wire.")
    customer_note(call, "I approve the allocation of BANK-D07-wire.", thread=thread)
    with monkeypatch.context() as legacy:
        # Each prior parser missed the condition in its corresponding reply.
        legacy.setattr(payment_scope, "protect_prerequisite_fragments", lambda text: text)
        if revision not in ("066_payment_document_references", "067_payment_reference_fragments"):
            legacy.setattr(payment_scope, "DOCUMENT_REFERENCE", re.compile(r"(?!)"))
        if revision == "063_conditional_clause_scope":
            legacy.setattr(payment_scope, "clause_syntax", lambda text: text)
        elif revision == "064_payment_clause_punctuation":
            legacy.setattr(payment_scope, "parenthetical_notes", lambda text: ())
        elif revision in ("060_conditional_subject", "061_joined_payment_conditions", "062_prefaced_payment_conditions"):
            legacy.setattr(payment_scope, "conditional_subjects", lambda syntax: {})
        customer_note(call, reply, thread=thread)
        assert a.preview()["preview"]["action"] == "request"
        saved = b.preview()
        assert saved["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    b.decision(saved, status=409)
    assert financial_state(path) == before
    fresh = b.preview()
    assert fresh["preview"]["action"] == "request"
    receipt = b.decision(fresh, key="finance")
    assert receipt["effect"]["action"] == "request"
    assert decision_after_restart(fresh, "finance") == receipt
    assert (b.finding()["balance_sen"], b.finding()["reminders"]) == (120000, "active")
    after = financial_state(path)
    assert before[:3] == after[:3] and len(after[3]) == len(before[3]) + 1


@pytest.mark.parametrize("delivery", ["separate", "joined", "reversed"])
@pytest.mark.parametrize("withdraw_transfer", [False, True])
def test_independent_payment_instructions_have_the_same_effect(desk, delivery, withdraw_transfer):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    if withdraw_transfer:
        instructions = ["Hold all payments for INV-D07 until finance clears it",
                        "authorization for BANK-D08-wire is withdrawn"]
    else:
        customer_note(call, "Hold all payments for INV-D07.")
        instructions = ["Release the payment hold on INV-D07", "suspend all payments for INV-D08"]
    old, before = b.preview(), financial_state(path)
    if delivery == "separate":
        for instruction in instructions:
            customer_note(call, instruction + ".")
    else:
        if delivery == "reversed":
            instructions.reverse()
        customer_note(call, ", and ".join(instructions) + ".")
    b.decision(old, status=409)
    assert b.preview()["preview"]["action"] == "request"
    assert (b.finding()["balance_sen"], b.finding()["reminders"]) == (120000, "active")
    assert a.preview()["preview"]["action"] == ("request" if withdraw_transfer else "allocate")
    assert financial_state(path) == before
    if withdraw_transfer:
        customer_note(call, "Release the payment hold on INV-D07.")
        assert a.preview()["preview"]["action"] == "allocate"
        assert b.finding()["outcome"] == "Reference disputed"
        assert financial_state(path) == before


@pytest.mark.parametrize("message", [
    "Hold all payments for INV-D07 until finance clears it (authorization for BANK-D08-wire is withdrawn).",
    "Hold all payments for INV-D07 until finance clears it — authorization for BANK-D08-wire is withdrawn.",
    "Hold all payments for INV-D07 until finance clears it because authorization for BANK-D08-wire is withdrawn.",
    "Hold all payments for INV-D07 until finance clears it. Authorization for BANK-D08-wire is withdrawn.",
])
def test_embedded_withdrawal_blocks_existing_and_new_allocations(desk, message):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    stale, before = b.preview(), financial_state(path)
    origin = customer_note(call, message)
    assert a.preview()["preview"]["action"] == "request"
    b.decision(stale, status=409)
    assert b.preview()["preview"]["action"] == "request"
    assert (b.finding()["balance_sen"], b.finding()["reminders"]) == (120000, "active")
    customer_note(call, "Release the payment hold on INV-D07.")
    assert a.preview()["preview"]["action"] == "allocate"
    assert b.finding()["outcome"] == "Reference disputed"
    customer_note(call, "I confirm BANK-D08-wire for INV-D08.", thread=origin)
    assert b.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


def test_invoice_condition_preserves_supported_transfer_withdrawals():
    from desk.invoice_holds import transfer_correspondence
    from desk.payment_scope import withdrawal_targets

    invoice_hold = "for INV-D07, hold all payments until finance checks BANK-C"
    aliases = {"BANK-C", "BANK-D08-wire"}
    withdrawals = ["do not apply BANK-D08-wire", "never allocate BANK-D08-wire",
                   "cancel BANK-D08-wire", "pause BANK-D08-wire", "hold BANK-D08-wire",
                   "stop BANK-D08-wire", "retract my approval of BANK-D08-wire",
                   "leave that transfer unapplied"]
    withdrawals += [f"{noun} for BANK-D08-wire is {action}"
                    for noun in ("approval", "consent", "authorization")
                    for action in ("revoked", "withdrawn", "retracted")]
    for withdrawal in withdrawals:
        for message in (withdrawal, f"{invoice_hold}, and {withdrawal}",
                        f"{invoice_hold}, and as a separate matter {withdrawal}",
                        f"{withdrawal}; {invoice_hold}"):
            actual = set()
            for remaining, _ in transfer_correspondence(message, {"INV-D07"}):
                actual.update(withdrawal_targets(remaining, aliases, {"BANK-D08-wire"}))
            assert actual == {"BANK-D08-wire"}, message


@pytest.mark.parametrize("embedded", [False, True], ids=["standalone", "invoice-condition"])
@pytest.mark.parametrize("instruction,withdrawn", [
    ("I withdraw my consent for REF-X", True),
    ("My consent for REF-X is withdrawn", True),
    ("I did not withdraw my approval for REF-X", False),
    ("My approval for REF-X is not withdrawn", False),
    ("My approval for REF-X has been withdrawn", True),
    ("My approval for REF-X has now been withdrawn", True),
    ("I do not approve the allocation of REF-X", True),
    ("My approval for REF-X has not been withdrawn", False),
    ("My approval for REF-X awaits countersignature", True),
    ("I might approve the allocation of REF-X", True),
])
def test_consent_at_payment_approval(desk, embedded, instruction, withdrawn):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    for kind in ("transfer", "remittance"):
        b.import_row(export(kind, "D08", version=2, reference="REF-X"))
    stale, before = b.preview(), financial_state(path)
    assert stale["preview"]["action"] == "allocate"
    message = f"Hold all payments for INV-D07 until finance clears it ({instruction})." if embedded else instruction
    origin = customer_note(call, message)
    assert a.preview()["preview"]["action"] == ("request" if embedded else "allocate")
    if withdrawn:
        b.decision(stale, status=409)
        assert b.preview()["preview"]["action"] == "request"
        customer_note(call, "I didn't revoke my consent for REF-X.", thread=origin)
        assert b.finding()["outcome"] == "Reference disputed"
    else:
        assert b.preview()["preview"]["action"] == "allocate"
    assert (b.finding()["balance_sen"], b.finding()["reminders"]) == (120000, "active")
    assert financial_state(path) == before


def test_only_the_named_withdrawal_is_negated():
    from desk.payment_scope import withdrawal_targets

    refs = {"REF-A", "REF-B"}
    for noun in ("consent", "approval", "confirmation", "authorization"):
        denials = [f"I did not withdraw my {noun} for REF-A", f"I haven’t yet revoked {noun} for REF-A",
                   f"My {noun} for REF-A has not been retracted"]
        orders = [f"I withdrew my {noun} for REF-B", f"I have revoked my {noun} for REF-B",
                  f"My {noun} for REF-B is hereby revoked"]
        for denial in denials:
            for order in orders:
                for message in (f"{denial}, but {order}.", f"{order}, but {denial}."):
                    assert withdrawal_targets(message, refs, payment_only=True) == {"REF-B"}, message


def test_named_consent_requires_a_clear_status():
    from desk.payment_scope import withdrawal_targets

    refs = {"REF-A", "REF-B"}
    for status in ("has now been formally withdrawn", "is under review", "has not been granted",
                   "may be withdrawn", "requires a second signature"):
        assert withdrawal_targets(f"My approval for REF-A and REF-B {status}.", refs) == refs
    for instruction in ("I don't authorize the transfer of REF-A", "We withheld consent for REF-A",
                        "I no longer consent to the allocation of REF-A"):
        assert withdrawal_targets(f"{instruction}, but use REF-B.", refs, payment_only=True) == {"REF-A"}
    for status in ("remains valid", "has never been revoked", "hasn't yet been withdrawn"):
        assert not withdrawal_targets(f"My consent for REF-A {status}.", refs)
    assert not withdrawal_targets("I approve the allocation of REF-A.", refs)
    assert not withdrawal_targets("Approve allocation of 120000 sen from REF-A to INV-D07.", refs)
    assert withdrawal_targets("I might approve the allocation of REF-A to INV-D07.", refs) == {"REF-A"}
    assert withdrawal_targets("I approve the allocation of REF-A only if finance agrees.", refs) == {"REF-A"}
    assert withdrawal_targets("My approval for REF-A stands, pending review.", refs) == {"REF-A"}
    assert withdrawal_targets("I have not given my approval for REF-A.", refs) == {"REF-A"}
    for prefix in ("I have given my", "Please look up the"):
        assert not withdrawal_targets(f"{prefix} approval for REF-A.", refs)


@pytest.mark.parametrize("statement,expected", [
    ("My approval for BANK-D08-wire has been withdrawn.", "request"),
    ("My approval for BANK-D08-wire has now been withdrawn.", "request"),
    ("I do not approve the allocation of BANK-D08-wire.", "request"),
    ("My approval for BANK-D08-wire has not been withdrawn.", "allocate"),
    ("I approve the allocation of BANK-D08-wire.", "allocate"),
    ("I approve the allocation of BANK-D08-wire only if finance confirms the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire. Only if finance confirms the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire\nonly if finance confirms the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire. This approval is valid only if finance confirms the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire. This approval is only valid if finance confirms the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire. This approval is conditional on finance confirming the remittance.", "request"),
    ("I approve the allocation of BANK-D08-wire. This approval is unconditional.", "allocate"),
])
def test_approved_action_after_consent_reply(desk, statement, expected):
    call, path = desk
    payment = Payment(call, "D08")
    old, before = payment.preview(), financial_state(path)
    customer_note(call, statement, thread=payment.case_id)
    payment.decision(old, status=409)
    fresh = payment.preview()
    assert fresh["preview"]["action"] == expected
    receipt = payment.decision(fresh, key="after-reply")
    assert receipt["effect"]["action"] == expected
    after = financial_state(path)
    assert payment.decision(fresh, key="after-reply") == receipt
    assert financial_state(path) == after
    assert len(after[3]) == len(before[3]) + 1
    finding = payment.finding()
    if expected == "request":
        assert after[:3] == before[:3]
        assert (finding["balance_sen"], finding["reminders"]) == (120000, "active")
    else:
        assert receipt["effect"]["amount_sen"] == 120000
        assert (finding["balance_sen"], finding["reminders"]) == (0, "stopped")


@pytest.mark.parametrize("receipt_request,condition", [
    (None, "This approval is valid only if finance confirms the remittance."),
    (None, "My approval is conditional on finance confirming the remittance."),
    (None, "My approval is no longer valid."),
    (None, "My approval no longer stands."),
    (None, "My approval is not valid."),
    (None, "My approval\r\nis no longer valid."),
    (None, "Our authorization has expired."),
    (None, "My approval is under review."),
    (None, "Our approval is valid only if finance confirms the remittance."),
    (None, "My approval is not unconditional."),
    (None, "Our approval isn’t valid until finance confirms the remittance."),
    (None, "Our approval is not contingent on receiving a receipt, but is valid only if finance confirms the remittance."),
    (None, "Only if finance confirms the remittance."),
    (None, "Please note that only if finance confirms the remittance."),
    (None, "Thanks. This approval is valid\r\nonly if finance confirms the remittance."),
    ("same message", "This approval is valid only if finance confirms the remittance."),
    ("separate reply", "This approval is valid only if finance confirms the remittance."),
    (None, "Please email a receipt, but this approval is valid only if finance confirms the remittance."),
    (None, "Send a receipt and note that this approval is conditional on finance confirming the remittance."),
    (None, "Let me know when the goods arrive, but this approval requires finance confirmation."),
])
def test_payment_condition_in_customer_reply(desk, receipt_request, condition):
    call, path = desk
    payment = Payment(call, "D08")
    before = financial_state(path)
    approval = "I approve the allocation of BANK-D08-wire."
    copy = "Please email me a copy of the receipt."
    customer_note(call, f"{approval} {copy}" if receipt_request == "same message" else approval, thread=payment.case_id)
    if receipt_request == "separate reply":
        customer_note(call, copy, thread=payment.case_id)
    stale = payment.preview()
    assert stale["preview"]["action"] == "allocate"
    customer_note(call, condition, thread=payment.case_id)
    payment.decision(stale, status=409)
    fresh = payment.preview()
    assert fresh["preview"]["action"] == "request"
    receipt = payment.decision(fresh, key="qualified-reply")
    assert receipt["effect"]["action"] == "request"
    assert payment.decision(fresh, key="qualified-reply") == receipt
    after = financial_state(path)
    assert after[:3] == before[:3] and len(after[3]) == len(before[3]) + 1
    assert (payment.finding()["balance_sen"], payment.finding()["reminders"]) == (120000, "active")


@pytest.mark.parametrize("same_message", [False, True])
def test_delivery_question_preserves_payment_approval(desk, same_message):
    call, path = desk
    payment = Payment(call, "D08")
    before = financial_state(path)
    approval = "I approve the allocation of BANK-D08-wire."
    question = "When will my delivery arrive?"
    customer_note(call, f"{approval} {question}" if same_message else approval, thread=payment.case_id)
    if not same_message:
        customer_note(call, question, thread=payment.case_id)
    eligible = payment.preview()
    assert eligible["preview"]["action"] == "allocate"
    customer_note(call, "When finance confirms the remittance.", thread=payment.case_id)
    payment.decision(eligible, status=409)
    assert payment.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


@pytest.mark.parametrize("reply,expected", [
    ("Send the receipt, but this approval requires finance confirmation and I approve the allocation of BANK-D08-wire.",
     ("request", "allocate")),
    ("I approve the allocation of BANK-D08-wire, and please email the receipt, but this approval requires finance confirmation.",
     ("allocate", "request")),
    ("Please send the receipt when it is available.", ("allocate", "allocate")),
    ("My approval is unconditional.", ("allocate", "allocate")),
    ("My approval remains valid.", ("allocate", "allocate")),
    ("Our approval\nremains valid.", ("allocate", "allocate")),
    ("My approval still stands.", ("allocate", "allocate")),
    ("My approval has not been withdrawn.", ("allocate", "allocate")),
    ("My approval is not conditional on receiving a receipt.", ("allocate", "allocate")),
    ("Our approval isn't contingent on receiving a receipt.", ("allocate", "allocate")),
])
def test_approval_qualification_follows_clause_order(desk, reply, expected):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    before = financial_state(path)
    thread = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    customer_note(call, reply, thread=thread)
    assert tuple(p.preview()["preview"]["action"] for p in (a, b)) == expected
    assert financial_state(path) == before


@pytest.mark.parametrize("condition", [
    "That authorization is conditional on finance checking the remittance.",
    "Our approval is valid only if finance confirms the remittance.",
    "My approval is no longer valid.",
])
def test_approval_reply_tracks_last_transfer_and_origin(desk, condition):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    before = financial_state(path)
    thread = customer_note(call, "I approve the allocation of BANK-D07-wire.")
    customer_note(call, "If finance confirms, I approve the allocation of BANK-D08-wire.", thread=thread)
    assert a.preview()["preview"]["action"] == "allocate"
    assert b.preview()["preview"]["action"] == "request"
    # A verified reply releases the initial qualification on B. Now approve both
    # independently and qualify just the last approval from its original thread.
    customer_note(call, "I confirm BANK-D08-wire for INV-D08.", thread=thread)
    assert b.preview()["preview"]["action"] == "allocate"
    customer_note(call, "I approve the allocation of BANK-D07-wire. I approve the allocation of BANK-D08-wire.", thread=thread)
    customer_note(call, condition, thread=a.case_id)
    assert a.preview()["preview"]["action"] == b.preview()["preview"]["action"] == "allocate"
    customer_note(call, "Thanks!", thread=thread)
    call("/inbox/events", dict(thread_ref=thread, message_id="qualify-last-approval",
                               sender="customer", text=condition))
    assert a.preview()["preview"]["action"] == "allocate"
    assert b.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


@pytest.mark.parametrize("other_first", [False, True])
@pytest.mark.parametrize("qualification", [
    "Only after finance verifies it.",
    "This approval is conditional on finance verifying the remittance.",
])
def test_conditional_approval_keeps_its_own_transfer(desk, other_first, qualification):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    before = financial_state(path)
    conditional = f"I approve the allocation of BANK-D07-wire to INV-D07.\r\n{qualification}"
    independent = "I approve the allocation of BANK-D08-wire to INV-D08."
    clauses = (independent, conditional) if other_first else (conditional, independent)
    customer_note(call, " ".join(clauses))
    assert a.preview()["preview"]["action"] == "request"
    assert b.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


def test_continuation_preserves_opaque_payment_references():
    from desk.payment_scope import withdrawal_targets

    refs = {"Batch.Only If", "REF-B"}
    for boundary in (". ", "\n", "; ", ".\r\n\r\n"):
        msg = f"I approve the allocation of Batch.Only If{boundary}Subject to finance verifying REF-B."
        assert withdrawal_targets(msg, refs, payment_only=True) == {"Batch.Only If"}
    conditional = "If finance confirms, I approve the allocation of REF-B."
    assert withdrawal_targets(conditional, refs, payment_only=True) == {"REF-B"}
    assert withdrawal_targets(f"I approve the allocation of Batch.Only If. {conditional}", refs) == {"REF-B"}
    explicit = "That authorization depends on finance verifying REF-B, I approve the allocation of REF-B."
    assert withdrawal_targets(f"I approve the allocation of Batch.Only If. {explicit}", refs) == {"Batch.Only If"}
    separate = "This approval is valid and I approve the allocation of REF-B only if finance confirms."
    assert withdrawal_targets(f"I approve the allocation of Batch.Only If. {separate}", refs) == {"REF-B"}


@pytest.mark.parametrize("withdrawal", ["retract my approval of REF-X", "authorization for REF-X is withdrawn"])
def test_embedded_withdrawal_targets_its_own_bank_reference(desk, withdrawal):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    for kind in ("transfer", "remittance"):
        b.import_row(export(kind, "D08", version=2, reference="REF-X"))
    stale, before = b.preview(), financial_state(path)
    assert stale["preview"]["action"] == "allocate"
    customer_note(call, f"Hold all payments for INV-D07 until finance checks BANK-D07-wire ({withdrawal}).")
    b.decision(stale, status=409)
    customer_note(call, "Release the payment hold on INV-D07.")
    assert a.preview()["preview"]["action"] == "allocate"
    assert b.finding()["outcome"] == "Reference disputed" and financial_state(path) == before


@pytest.mark.parametrize("hold", [
    "hold all payments for INV-D08", "pause all payments for INV-D08", "stop all payments for INV-D08",
    "suspend all payments for INV-D08", "never allocate any payments to INV-D08",
    "do not use any payments for INV-D08", "don't post payments to INV-D08", "do not apply payments to INV-D08",
    "put payments on hold for INV-D08", "place payments for INV-D08 on hold",
    "for INV-D08, please suspend all payments", "also suspend all payments for INV-D08",
])
def test_invoice_hold_forms_after_an_independent_release(desk, hold):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    customer_note(call, "Hold all payments for INV-D07.")
    old, before = b.preview(), financial_state(path)
    customer_note(call, "Release the payment hold on INV-D07 and " + hold + ".")
    assert a.preview()["preview"]["action"] == "allocate"
    assert b.preview()["preview"]["action"] == "request"
    b.decision(old, status=409)
    assert financial_state(path) == before


@pytest.mark.parametrize("message", [
    "Release the payment hold on INV-D07 and suspend all payments for INV-D08 if finance agrees.",
    "Release the payment hold on INV-D07 and hold all payments for INV-D07.",
    "Release the payment hold on INV-D07 and suspend all payments for the other disputed invoice.",
    "Release the payment hold on INV-D07 and suspend all payments for INV-D08?",
])
def test_compound_release_requires_unambiguous_unconditional_scope(desk, message):
    call, path = desk
    a = Payment(call)
    customer_note(call, "Hold all payments for INV-D07.")
    before = financial_state(path)
    customer_note(call, message)
    assert a.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


@pytest.mark.parametrize("order", [
    "Please do not apply any payments to INV-D07 and INV-D08.",
    "For INV-D08 and INV-D07, please place all payments on hold.",
    "Please put all payments on hold for either INV-D08 or INV-D07 until finance confirms.",
])
def test_coordinated_invoice_hold_and_independent_release(desk, order):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    old_a, old_b = a.preview(), b.preview()
    before = financial_state(path)
    customer_note(call, order)
    for case, old in ((a, old_a), (b, old_b)):
        case.decision(old, status=409)
        assert case.preview()["preview"]["action"] == "request"
        assert case.finding()["balance_sen"] == 120000 and case.finding()["reminders"] == "active"
    assert financial_state(path) == before
    customer_note(call, "Release the payment hold on INV-D07.")
    a.decision(old_a, status=409)
    receipt = a.decision(a.preview(), key="released-invoice")
    assert receipt["effect"]["amount_sen"] == 120000 and receipt["effect"]["reminders"] == "stopped"
    b.decision(old_b, status=409)
    assert b.preview()["preview"]["action"] == "request"
    assert b.finding()["balance_sen"] == 120000 and b.finding()["reminders"] == "active"


@pytest.mark.parametrize("order", [
    "Hold all payments for INV-D07 and the other disputed invoice.",
    "For the pending invoice, please put all payments on hold.",
])
def test_invoice_hold_with_unresolved_target_needs_finance_clarification(desk, order):
    call, path = desk
    a, b = Payment(call), Payment(call, "D08")
    old = b.preview()
    before = financial_state(path)
    customer_note(call, order)
    b.decision(old, status=409)
    for case in (a, b):
        assert case.preview()["preview"]["action"] == "request"
        assert "unclear invoice scope" in case.finding()["reason"]
    customer_note(call, "Release the payment hold on INV-D08.")
    assert b.preview()["preview"]["action"] == "allocate"
    assert a.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


def test_release_one_invoice_preserves_separate_transfer_withdrawal(desk):
    call, path = desk
    a = Payment(call)
    customer_note(call, "Do not apply any payments to INV-D07 and INV-D08 until finance confirms, "
                  "and do not use BANK-D07-wire.", thread=a.case_id)
    b = Payment(call, "D08")
    assert b.preview()["preview"]["action"] == "request"
    customer_note(call, "Release the payment hold on INV-D07.")
    assert a.finding()["outcome"] == "Reference disputed"
    customer_note(call, "Release the payment hold on INV-D08.")
    assert b.preview()["preview"]["action"] == "allocate"
    assert not financial_state(path)[0]


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("order", [
    "Please put all payments on hold for INV-D07.",
    "Please do not apply any payments to INV-D07 until finance confirms.",
    "For INV-D07, please hold all incoming payments until further notice.",
])
def test_invoice_hold_blocks_old_and_fresh_allocations(desk, linked, order):
    call, path = desk
    held, other = Payment(call), Payment(call, "D08")
    old, before = held.preview(), financial_state(path)
    origin = customer_note(call, order, thread=held.case_id if linked else None)
    held.decision(old, status=409)
    assert held.finding()["outcome"] == "Invoice payments on hold"
    assert held.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    customer_note(call, "I confirm BANK-D07-wire for INV-D07.", thread=origin)
    customer_note(call, "Please release the payment hold on INV-D07 if finance approves.", thread=origin)
    customer_note(call, "Release the payment hold on INV-D08.", thread=origin)
    assert held.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before
    customer_note(call, "Please release the payment hold on INV-D07.")
    held.decision(old, status=409)
    new = held.preview()
    assert new["preview"]["action"] == "allocate"
    receipt = held.decision(new, key="after-release")
    assert receipt["effect"]["amount_sen"] == 120000
    assert held.decision(new, key="after-release") == receipt


def test_invoice_hold_precedes_import_and_release_preserves_transfer_dispute(desk):
    call, path = desk
    origin = customer_note(call, "Please do not allocate any payments to INV-D07.")
    p = Payment(call)
    assert p.finding()["outcome"] == "Invoice payments on hold"
    dispute = customer_note(call, "For INV-D07, do not use payment reference BANK-D07-wire.")
    customer_note(call, "I confirm BANK-D07-wire. Do not allocate any payments to INV-D07.", thread=dispute)
    customer_note(call, "For INV-D07, please resume applying payments.", thread=origin)
    assert p.finding()["outcome"] == "Reference disputed"
    customer_note(call, "I confirm BANK-D07-wire for INV-D07.", thread=dispute)
    assert p.preview()["preview"]["action"] == "allocate"
    assert not financial_state(path)[0]


def test_invoice_hold_release_is_scoped_to_customer_and_account(desk, monkeypatch):
    from desk import api

    call, path = desk
    p = Payment(call)
    order = "Put all payments for INV-D07 on hold."
    release = "Lift the payment hold on INV-D07."
    customer_note(call, order)
    p.reply("operator", release)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO customer VALUES (?,?)", (WORKSPACE, "another-account"))
    with monkeypatch.context() as other:
        other.setattr(api, "ACCOUNT", "another-account")
        call("/session", {})
        customer_note(call, release)
    call("/session", {})
    assert p.preview()["preview"]["action"] == "request"
    assert not financial_state(path)[0]


@pytest.mark.parametrize("message", [
    "Do not allocate any payments to INV-D07 until finance confirms BANK-D08-wire.",
    "Place payments for INV-D07 on hold until finance confirms BANK-D08-wire.",
    "Hold all payments for INV-D07 until finance clears it (authorization for BANK-D08-wire is not withdrawn).",
    "Hold all payments for INV-D07 until finance clears it — do not cancel BANK-D08-wire.",
])
def test_invoice_hold_condition_does_not_become_a_transfer_dispute(desk, message):
    call, path = desk
    held, other = Payment(call), Payment(call, "D08")
    customer_note(call, message, thread=held.case_id)
    assert held.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    customer_note(call, "Release the payment hold on INV-D07.")
    assert held.preview()["preview"]["action"] == "allocate"
    assert not financial_state(path)[0]


@pytest.mark.parametrize("revision,instruction", [
    ("036_compound_payment_orders", "authorization for BANK-D08-wire is withdrawn"),
    ("037_embedded_withdrawals", "I withdraw my consent for BANK-D08-wire"),
    ("038_payment_consent", "My approval for BANK-D08-wire has now been withdrawn"),
    ("038_payment_consent", "I do not approve the allocation of BANK-D08-wire"),
    ("039_payment_refusal", "I approve the allocation of BANK-D08-wire. Only if finance confirms it."),
    ("039_payment_refusal", "I approve the allocation of BANK-D08-wire\nonly if finance confirms it."),
    ("040_conditional_approval", "I approve the allocation of BANK-D08-wire. This approval is valid only if finance confirms it."),
    ("040_conditional_approval", "I approve the allocation of BANK-D08-wire. This approval is conditional on finance confirming it."),
    ("041_approval_qualifications", "This approval is valid only if finance confirms the remittance."),
])
def test_upgrade_embedded_withdrawal_preserves_posting(desk, monkeypatch, revision, instruction):
    from alembic import command
    from alembic.config import Config
    from desk import payment_scope

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    posted, held = Payment(call), Payment(call, "D08")
    posted.decision(posted.preview(), key="prior-posting")
    with monkeypatch.context() as legacy:
        if revision == "041_approval_qualifications":
            legacy.setattr(payment_scope, "qualifies_previous_approval", lambda reply, identifiers: False)
            customer_note(call, "I approve the allocation of BANK-D08-wire.", thread=held.case_id)
            customer_note(call, instruction, thread=held.case_id)
        elif revision in {"039_payment_refusal", "040_conditional_approval"}:
            legacy.setattr(payment_scope, "join_payment_conditions", lambda text, identifiers: text)
            legacy.setattr(payment_scope, "qualifies_previous_approval", lambda reply, identifiers: False)
            customer_note(call, instruction, thread=held.case_id)
        else:
            legacy.setattr(payment_scope, "transfer_correspondence", lambda text, invoices:
                           [("" if text.startswith("Hold all payments") else text, False)])
            customer_note(call, f"Hold all payments for INV-D07 until finance clears it ({instruction}).")
        old = held.preview()
        assert old["preview"]["action"] == "allocate"
    before = financial_state(path)
    assert all(before)
    command.upgrade(config, "head")
    assert held.finding()["outcome"] == "Reference disputed"
    held.decision(old, status=409)
    assert held.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


@pytest.mark.parametrize("revision,reply,old_action,new_action", [
    ("042_approval_reply", "This approval is valid only if finance confirms the remittance.", "allocate", "request"),
    ("042_approval_reply", "When will my delivery arrive?", "request", "allocate"),
    ("043_outstanding_approval", "Email a receipt, but this approval requires finance confirmation.", "allocate", "request"),
    ("044_approval_clause_scope", "My approval is conditional on finance confirming the remittance.", "allocate", "request"),
    ("045_customer_approval", "My approval is no longer valid.", "allocate", "request"),
])
def test_upgrade_outstanding_approval_rechecks_saved_preview(desk, monkeypatch, revision, reply, old_action, new_action):
    from alembic import command
    from alembic.config import Config
    from desk import payment_scope

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    posted, payment = Payment(call), Payment(call, "D08")
    posted.decision(posted.preview())
    approval = "I approve the allocation of BANK-D08-wire."
    customer_note(call, approval, thread=payment.case_id)
    if old_action == "allocate":
        customer_note(call, "Please email me a copy of the receipt.", thread=payment.case_id)
    # Recreate the saved decision produced by the previous parser.
    with monkeypatch.context() as legacy:
        legacy.setattr(payment_scope, "qualifies_previous_approval",
                       lambda sentence, names: old_action == "request" and sentence.strip() == reply)
        customer_note(call, reply, thread=payment.case_id)
        old = payment.preview()
        assert old["preview"]["action"] == old_action
    before = financial_state(path)
    command.upgrade(config, "head")
    payment.decision(old, status=409)
    assert payment.preview()["preview"]["action"] == new_action
    assert financial_state(path) == before


@pytest.mark.parametrize("revision,order", [
    ("033_unresolved_payment_holds", "For INV-D07, please hold all incoming payments."),
    ("034_invoice_payment_holds", "Do not apply any payments to INV-D07 and INV-D08."),
    ("035_coordinated_invoice_holds", "Lift the payment hold on INV-D08 and suspend all payments for INV-D07."),
])
def test_upgrade_invoice_hold_invalidates_preview_and_preserves_posting(desk, monkeypatch, revision, order):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    held, posted = Payment(call), Payment(call, "D08")
    assert posted.decision(posted.preview(), key="prior-posting")["effect"]["action"] == "allocate"
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "invoice_payment_held", lambda *args: False)
        customer_note(call, order)
        old = held.preview()
        assert old["preview"]["action"] == "allocate"
    before = financial_state(path)
    assert all(before)
    command.upgrade(config, "head")
    assert held.finding()["outcome"] == "Invoice payments on hold"
    held.decision(old, status=409)
    assert held.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


def test_bank_correction_keeps_withdrawal_with_original_transfer(desk):
    call, path = desk
    p = Payment(call)
    before = financial_state(path)
    stale = p.preview()
    origin = customer_note(call, "For INV-D07, do not use payment reference BANK-D07-wire.")
    correct_bank_reference(p)
    assert p.finding()["outcome"] == "Reference disputed"
    # A newly started API must enforce the same hold from the on-disk records.
    script = """import sys
from fastapi.testclient import TestClient
from desk.api import app
with TestClient(app) as client:
    client.post("/session").raise_for_status()
    path = "/cases/" + sys.argv[1]
    case = client.get(path).json()
    response = client.post(path + "/proposals", json={
        "issue": sys.argv[2], "expected_revision": case["facts_revision"]})
    response.raise_for_status()
    print(response.json()["preview"]["action"])
"""
    restarted = subprocess.run([sys.executable, "-c", script, p.case_id, p.issue],
                               check=True, capture_output=True, text=True)
    assert restarted.stdout.strip() == "request"
    for thread, ref in ((origin, "BANK-D07-wire"), (p.case_id, "BANK-corrected")):
        customer_note(call, f"I confirm {ref} for INV-D07.", thread=thread)
        assert p.preview()["preview"]["action"] == "request"
    p.decision(stale, key="stale-after-import", status=409)
    assert financial_state(path) == before
    customer_note(call, "For INV-D07, I confirm BANK-corrected. Please do not cancel it.", thread=origin)
    fresh = p.preview()
    assert fresh["preview"]["action"] == "allocate"
    assert p.decision(fresh) == p.decision(fresh)
    assert len(financial_state(path)[1]) == 1


def test_unlinked_pronoun_uses_only_its_own_customer_thread_and_invoice(desk):
    call, path = desk
    p = Payment(call)
    before = financial_state(path)
    origin = customer_note(call, "For INV-D07, I mean the transfer BANK-D07-wire.")
    assert origin != p.case_id
    customer_note(call, "Cancel the allocation of that transfer.")
    changed = customer_note(call, "For INV-D07, I mean BANK-D07-wire.")
    customer_note(call, "For INV-OTHER, I mean a separate payment.", thread=changed)
    customer_note(call, "Please cancel it.", thread=changed)
    assert p.preview()["preview"]["action"] == "allocate"
    correct_bank_reference(p)
    stale = p.preview()
    text = "Cancel the allocation of that transfer and use OTHER-WIRE instead."
    assert customer_note(call, text, thread=origin) == customer_note(call, text, thread=origin)
    assert p.finding()["outcome"] == "Reference disputed"
    p.decision(stale, status=409)
    while drain():
        pass
    customer_note(call, "I confirm it.", thread=origin)
    assert p.preview()["preview"]["action"] == "request" and financial_state(path) == before
    customer_note(call, "I confirm BANK-corrected for INV-D07.", thread=origin)
    assert p.preview()["preview"]["action"] == "allocate"


@pytest.mark.parametrize("withdrawal", [
    "My authorization for that transfer is withdrawn. Please leave it unapplied.",
    "My authorization for that transfer is withdrawn.",
    "For INV-D07, my authorization for BANK-D07-wire is withdrawn.",
    "Please leave it unapplied.",
    "Please do not apply either of those transfers until finance confirms.",
])
def test_withdrawn_authorization_blocks_posting(desk, withdrawal):
    call, path = desk
    p = Payment(call)
    origin = customer_note(call, "For INV-D07, I mean the transfer BANK-D07-wire.")
    stale, before = p.preview(), financial_state(path)
    customer_note(call, withdrawal, thread=origin)
    p.decision(stale, status=409)
    assert p.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before and before[2][0][-2:] == (120000, "active")
    customer_note(call, "I confirm BANK-D07-wire for INV-D07.", thread=origin)
    assert p.preview()["preview"]["action"] == "allocate"


def test_negated_cancellation_is_neither_a_withdrawal_nor_permission(desk):
    call, path = desk
    p = Payment(call)
    before = financial_state(path)
    origin = customer_note(call, "For INV-D07, I confirm BANK-D07-wire. Please do not cancel it.")
    assert p.finding()["action"] == "allocate"
    customer_note(call, "For INV-D07, do not cancel the allocation of BANK-D07-wire.", thread=origin)
    assert p.finding()["action"] == "allocate"
    customer_note(call, "For INV-D07, do not cancel it, but hold the allocation of BANK-D07-wire.", thread=origin)
    customer_note(call, "Please do not cancel it.", thread=origin)
    assert p.preview()["preview"]["action"] == "request" and financial_state(path) == before


@pytest.mark.parametrize("opening,aside", [
    ("For INV-D07, I mean the transfer BANK-D07-wire. Thank you.", None),
    ("For INV-D07, I mean the transfer BANK-D07-wire.", "Thank you so much for your help!"),
    ("For INV-D07, I mean BANK-D07-wire. Thanks in advance. Kind regards.", None),
    ("For INV-D07, I mean the transfer BANK-D07-wire.", "When can I expect an update?"),
    ("For INV-D07, I mean BANK-D07-wire. Any updates?", None),
    ("For INV-D07, I mean BANK-D07-wire.", "When will I hear back?"),
    ("For INV-D07, I mean BANK-D07-wire. I am waiting for your response.", "Is there an ETA?"),
    ("For INV-D07, I mean BANK-D07-wire.", "I have no delivery dispute. This is still about that same payment."),
    ("For INV-D07, I mean BANK-D07-wire.", "Switching topics. I mean the delivery."),
    ("For INV-D07, I mean BANK-D07-wire.", "I am not referring to a different transfer. This is still the same payment."),
    ("For INV-D07, I mean BANK-D07-wire.", "Could this be a second deposit? I am not sure."),
    ("For INV-D07, I mean BANK-D07-wire.", "I do not mean the transfer OTHER-WIRE."),
    ("For INV-D07, I mean BANK-D07-wire.", "I mean the transfer OTHER-WIRE?"),
])
def test_payment_cancellation_after_courtesy(desk, opening, aside):
    call, path = desk
    p = Payment(call)
    origin = customer_note(call, opening)
    if aside:
        customer_note(call, aside, thread=origin)
    stale, before = p.preview(), financial_state(path)
    assert stale["preview"]["action"] == "allocate"
    customer_note(call, "Cancel the allocation of that transfer and use OTHER-WIRE instead.", thread=origin)
    p.decision(stale, status=409)
    assert p.preview()["preview"]["action"] == "request"
    while drain():
        pass
    assert p.finding()["outcome"] == "Reference disputed"
    assert financial_state(path) == before
    assert before[2][0][-2:] == (120000, "active")


@pytest.mark.parametrize("topic", [
    "Thanks for the update. I now mean payment reference OTHER-WIRE for INV-D07.",
    "For INV-OTHER, I mean the delivery. Thank you.",
    "I mean the transfer OTHER-WIRE.",
    "Switching topics. I mean the delivery.",
])
def test_real_topic_change_clears_payment_antecedent(desk, topic):
    call, path = desk
    p = Payment(call)
    origin = customer_note(call, "For INV-D07, I mean BANK-D07-wire. Thank you.")
    customer_note(call, topic, thread=origin)
    customer_note(call, "Cancel it.", thread=origin)
    assert p.preview()["preview"]["action"] == "allocate" and not financial_state(path)[1]


@pytest.mark.parametrize("known", [False, True])
@pytest.mark.parametrize("followup,hold", [
    ("I am not referring to INV-D08. This is still about the same payment on INV-D07.", True),
    ("This is still about the same payment on INV-D07. I am not referring to INV-D08.", True),
    ("Could it be for INV-D08?", True),
    ("Correction: I mean INV-D08.", False),
])
def test_invoice_change_requires_affirmation(desk, known, followup, hold):
    call, path = desk
    original = Payment(call)
    other = Payment(call, "D08") if known else None
    origin = customer_note(call, "For INV-D07, I mean the transfer BANK-D07-wire.")
    customer_note(call, followup, thread=origin)
    stale, before = original.preview(), financial_state(path)
    assert stale["preview"]["action"] == "allocate"
    customer_note(call, "Cancel the allocation of that transfer.", thread=origin)
    if hold:
        original.decision(stale, status=409)
    assert original.preview()["preview"]["action"] == ("request" if hold else "allocate")
    if other:
        assert other.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


@pytest.mark.parametrize("verb", ["apply", "allocate"])
@pytest.mark.parametrize("condition", ["", " until we know whether INV-D08 is correct"])
def test_named_transfer_hold_in_first_message(desk, verb, condition):
    call, path = desk
    original, other = Payment(call), Payment(call, "D08")
    stale, before = original.preview(), financial_state(path)
    customer_note(call, f"Please do not {verb} BANK-D07-wire to INV-D07{condition}.")
    original.decision(stale, status=409)
    assert original.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


@pytest.mark.parametrize("refs", [" BANK-D07-wire or BANK-D08-wire", " BANK-D08-wire or BANK-D07-wire",
                                  "\nBANK-D07-wire or BANK-D08-wire",
                                  " either of the following transfers:\nBANK-D07-wire or BANK-D08-wire",
                                  " either of these transfers: BANK-D07-wire or BANK-D08-wire",
                                  " the following transfers:\n1. BANK-D07-wire\n2. BANK-D08-wire",
                                  " the entries listed below: BANK-D07-wire and BANK-D08-wire",
                                  " the two entries marked for reconciliation:\n1) BANK-D07-wire\n2) BANK-D08-wire",
                                  " the entries flagged below (BANK-D07-wire or BANK-D08-wire)",
                                  " the following transfers:\nBANK-D07-wire\nBANK-D08-wire",
                                  " the following transfers:\r\n- BANK-D08-wire\r\n- BANK-D07-wire"])
@pytest.mark.parametrize("condition", ["", " until we know whether INV-D07 or INV-D08 is correct"])
def test_one_hold_blocks_both_named_transfers(desk, refs, condition):
    call, path = desk
    payments = [Payment(call), Payment(call, "D08")]
    stale = [payment.preview() for payment in payments]
    assert all(p["preview"]["action"] == "allocate" for p in stale)
    before = financial_state(path)
    customer_note(call, f"Please do not apply{refs}{condition}.")
    for payment, old in zip(payments, stale):
        payment.decision(old, status=409)
    assert financial_state(path) == before

    for payment in payments:
        fresh = payment.preview()
        assert fresh["preview"]["action"] == "request"
        receipt = payment.decision(fresh, key=payment.issue)
        assert receipt["effect"]["action"] == "request"
        assert payment.decision(fresh, key=payment.issue) == receipt
    after = financial_state(path)
    assert after[:3] == before[:3]  # allocations, ledger, and balances including reminders
    assert len(after[3]) == len(before[3]) + 2
    assert {json.loads(r[-1])["effect"]["action"] for r in set(after[3]) - set(before[3])} == {"request"}


@pytest.mark.parametrize(("names", "reverse"), [
    (("BANK.D07", "BANK.D08"), False),
    (("BANK.D07", "BANK-D08"), True),
    (("BANK-Alpha", "BANK-ALPHA"), False),
    (("BANK-Alpha", "BANK-ALPHA"), True),
])
def test_hold_survives_missing_evidence_and_opaque_aliases(desk, names, reverse):
    call, path = desk
    payments = [Payment(call), Payment(call, "D08")]
    imports = list(zip(("D07", "D08"), payments, names))
    for fixture, payment, name in (reversed(imports) if reverse else imports):
        for adapter in ("transfer", "remittance"):
            row = export(adapter, fixture, version=2, reference=name)
            assert payment.import_row(row)["status"] == "accepted"
    first, last = reversed(names) if reverse else names
    stale = [p.preview() for p in payments]
    assert all(p["preview"]["action"] == "allocate" for p in stale)
    before = financial_state(path)
    origin = customer_note(call, f"Please do not apply {first}, BANK.PENDING, and {last} "
                                 "until we know whether INV-D07 or INV-D08 is correct.")
    for payment, old in zip(payments, stale):
        payment.decision(old, status=409)
        assert payment.finding()["outcome"] == "Reference disputed"
        fresh = payment.preview()
        assert fresh["preview"]["action"] == "request"
        receipt = payment.decision(fresh, key=payment.issue)
        assert receipt["effect"]["action"] == "request"
        assert payment.decision(fresh, key=payment.issue) == receipt
    after = financial_state(path)
    assert after[:3] == before[:3]
    assert [json.loads(r[-1])["effect"]["action"] for r in after[3]] == ["request", "request"]
    if names[0].casefold() == names[1].casefold():
        customer_note(call, "I confirm bank-alpha.", thread=origin)
        assert all(p.finding()["outcome"] == "Reference disputed" for p in payments)
    customer_note(call, "I confirm D07-wire for INV-D07.", thread=origin)
    assert payments[0].preview()["preview"]["action"] == "allocate"
    other = payments[1]
    assert other.finding()["outcome"] == "Reference disputed"
    call(other.path + "/proposals", dict(issue=other.issue, expected_revision=other.case()["facts_revision"]), status=409)
    assert financial_state(path) == after


@pytest.mark.parametrize("import_when", ["before", "after"])
def test_unrelated_bank_label_preserves_customer_hold(desk, import_when):
    call, path = desk
    held, other = Payment(call), Payment(call, "D08")

    def rename_other():
        for kind in ("transfer", "remittance"):
            row = export(kind, "D08", version=2, reference="APPLY")
            assert other.import_row(row)["status"] == "accepted"

    if import_when == "before":
        rename_other()
    stale = held.preview()
    assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    customer_note(call, "Please do not apply BANK-D07-wire until we know whether INV-D07 or INV-D08 is correct.")
    if import_when == "after":
        assert held.finding()["outcome"] == "Reference disputed"
        rename_other()
    held.decision(stale, status=409)
    fresh = held.preview()
    assert fresh["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before
    receipt = held.decision(fresh, key=held.issue)
    assert receipt["effect"]["action"] == "request"
    assert held.decision(fresh, key=held.issue) == receipt
    assert financial_state(path)[:3] == before[:3]


@pytest.mark.parametrize(("instruction", "expected"), [
    ("Do not apply AND or APPLY until we confirm.", {"AND", "APPLY"}),
    ("Do not apply PAYMENT and APPLY.", {"PAYMENT", "APPLY"}),
    ("Do not apply APPLY;\nAND until we confirm.", {"APPLY", "AND"}),
    ("Do not apply PAYMENT, and OR until we confirm.", {"PAYMENT", "OR"}),
    ("Do not apply ALL and APPLY until we confirm.", {"ALL", "APPLY"}),
    ("Do not apply AND and apply PAYMENT instead.", {"AND"}),
])
def test_keyword_bank_labels_only_match_as_hold_operands(instruction, expected):
    from desk.payment_scope import withdrawal_targets

    assert withdrawal_targets(instruction, {"ALL", "AND", "APPLY", "OR", "PAYMENT"}) == expected


def test_following_payment_instruction_keeps_its_own_transfer(desk):
    call, path = desk
    held, other = Payment(call), Payment(call, "D08")
    before = financial_state(path)
    customer_note(call, "Please do not apply BANK-D07-wire and use BANK-D08-wire instead.")
    assert held.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


@pytest.mark.parametrize("following", [" until we verify BANK-D08-wire", " and use BANK-D08-wire instead"])
def test_unresolved_hold_only_blocks_its_candidate(desk, following):
    call, path = desk
    held, other = Payment(call), Payment(call, "D08")
    stale, before = held.preview(), financial_state(path)
    customer_note(call, "Please do not apply the entry flagged below: BANK-D07-wire" + following + ".")
    held.decision(stale, status=409)
    assert held.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


def test_upgrade_unresolved_hold_preserves_posted_payment(desk, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, "032_payment_conjunction_labels")
    held, posted = Payment(call), Payment(call, "D08")
    receipt = posted.decision(posted.preview(), key=posted.issue)
    assert receipt["effect"]["action"] == "allocate"
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", lambda *args: False)
        customer_note(call, "Do not apply either of these transfers: BANK-D07-wire or BANK-D08-wire "
                            "until we know whether INV-D07 or INV-D08 is correct.")
        stale = held.preview()
        assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    assert all(before)
    command.upgrade(config, "head")
    assert held.finding()["outcome"] == "Reference disputed"
    held.decision(stale, status=409)
    assert held.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


def test_uncertain_invoice_with_cancellation_in_same_clause(desk):
    call, path = desk
    original, other = Payment(call), Payment(call, "D08")
    origin = customer_note(call, "For INV-D07, I mean the transfer BANK-D07-wire.")
    stale, before = original.preview(), financial_state(path)
    customer_note(call, "Cancel the allocation of that transfer until we know whether INV-D08 is relevant.", thread=origin)
    original.decision(stale, status=409)
    assert original.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate" and financial_state(path) == before


@pytest.mark.parametrize("reply", [
    "I confirm BANK-D07-wire for INV-D07. Only if INV-D08 has been settled.",
    "Only if INV-D08 has been settled. I confirm BANK-D07-wire for INV-D07.",
])
def test_conditional_confirmation_preserves_payment_hold(desk, reply):
    call, path = desk
    p = Payment(call)
    origin = customer_note(call, "For INV-D07, I mean the transfer BANK-D07-wire.")
    stale, before = p.preview(), financial_state(path)
    customer_note(call, "Cancel the allocation of that transfer.", thread=origin)
    assert p.preview()["preview"]["action"] == "request"
    customer_note(call, reply, thread=origin)
    p.decision(stale, status=409)
    assert p.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before
    customer_note(call, "I confirm BANK-D07-wire for INV-D07.", thread=origin)
    assert p.preview()["preview"]["action"] == "allocate"
    assert financial_state(path) == before


@pytest.mark.parametrize("revision,aside", [
    ("025_invoice_change", None),
    ("017_payment_consent_history", None),
    ("022_payment_thread_context", "I have no delivery dispute. This is still about that same payment."),
    ("023_scoped_payment_hold", "I am not referring to a different transfer. This is still the same payment."),
    ("024_affirmative_transfer_change", "I am not referring to INV-D08. This is still about the same payment on INV-D07."),
])
def test_upgrade_rechecks_cancellation_after_courtesy_without_posting(desk, monkeypatch, revision, aside):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", lambda *args: False)
        p = Payment(call)
        origin = customer_note(call, "For INV-D07, I mean BANK-D07-wire. Thank you.")
        if aside:
            customer_note(call, aside, thread=origin)
        customer_note(call, "Please cancel that transfer.", thread=origin)
        if revision == "025_invoice_change":
            customer_note(call, "I confirm BANK-D07-wire for INV-D07. Only if INV-D08 has been settled.", thread=origin)
        stale = p.preview()
        assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    assert p.finding()["outcome"] == "Reference disputed"
    p.decision(stale, status=409)
    assert financial_state(path) == before


@pytest.mark.parametrize(("revision", "withdrawal"), [
    ("026_message_consent", "For INV-D07, do not allocate BANK-D07-wire until we know whether INV-D08 is correct."),
    ("027_explicit_hold", "Please do not apply BANK-D07-wire to INV-D07 until we know whether INV-D08 is correct."),
])
def test_upgrade_rechecks_first_message_with_explicit_transfer_hold(desk, monkeypatch, revision, withdrawal):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    p = Payment(call)
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", lambda *args: False)
        customer_note(call, withdrawal)
        stale = p.preview()
        assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    p.decision(stale, status=409)
    assert p.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


@pytest.mark.parametrize(("revision", "refs"), [
    ("028_direct_reference_hold", "BANK-D07-wire or BANK-D08-wire"),
    ("029_coordinated_payment_holds", "BANK-D07-wire, BANK.PENDING, and BANK-D08-wire"),
    ("030_payment_reference_identity", "the following transfers:\nBANK-D07-wire and BANK-D08-wire"),
    ("031_payment_hold_context", "APPLY;\nAND"),
    ("032_payment_conjunction_labels", "either of these transfers: BANK-D07-wire or BANK-D08-wire"),
])
def test_upgrade_rechecks_second_transfer_in_an_existing_hold(desk, monkeypatch, revision, refs):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    first, second = Payment(call), Payment(call, "D08")
    if revision == "031_payment_hold_context":
        for payment, fixture, name in ((first, "D07", "APPLY"), (second, "D08", "AND")):
            for kind in ("transfer", "remittance"):
                assert payment.import_row(export(kind, fixture, version=2, reference=name))["status"] == "accepted"
    current = payments.linked_reference_disputed

    def first_transfer_only(db, scope, issue, inventory, linked):
        return issue["id"] == first.issue and current(db, scope, issue, inventory, linked)

    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", first_transfer_only)
        customer_note(call, f"Please do not apply {refs} until we know whether INV-D07 or INV-D08 is correct.")
        assert first.preview()["preview"]["action"] == "request"
        stale = second.preview()
        assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    second.decision(stale, status=409)
    assert second.finding()["outcome"] == "Reference disputed"
    assert first.preview()["preview"]["action"] == second.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before


def test_reused_bank_label_does_not_move_an_old_hold_to_another_invoice(desk):
    call, path = desk
    old, new = Payment(call), Payment(call, "D08")
    customer_note(call, "For INV-D07, do not use payment reference BANK-D07-wire.")
    correct_bank_reference(old)
    for kind in ("transfer", "remittance"):
        new.import_row(export(kind, "D08", version=2, reference="BANK-D07-wire"))
    assert old.finding()["outcome"] == "Reference disputed"
    assert new.preview()["preview"]["action"] == "allocate" and not financial_state(path)[1]


def test_withdrawal_before_finance_import_survives_but_unverified_confirmation_cannot_release(desk):
    call, path = desk
    origin = customer_note(call, "For INV-D07, do not use payment reference BANK-D07-wire.")
    customer_note(call, "I confirm BANK-D07-wire for INV-D07.", thread=origin)
    p = Payment(call)
    correct_bank_reference(p)
    assert p.finding()["outcome"] == "Reference disputed"
    customer_note(call, "I confirm BANK-corrected for INV-D07.", thread=origin)
    assert p.preview()["preview"]["action"] == "allocate" and not financial_state(path)[1]


def test_upgrade_restores_withdrawn_payment_from_superseded_sources(desk, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, "016_finding_sources_and_consent")
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", lambda *args: False)
        p = Payment(call)
        customer_note(call, "For INV-D07, do not use payment reference BANK-D07-wire.")
        correct_bank_reference(p)
        stale = p.preview()
        assert stale["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    assert p.finding()["outcome"] == "Reference disputed"
    p.decision(stale, status=409)
    assert financial_state(path) == before


@pytest.mark.parametrize("withdrawal", [
    "For INV-D07, do not use payment reference BANK-D07-wire.",
    "For INV-D07, cancel the allocation of BANK-D07-wire and use OTHER-WIRE instead.",
    "For INV-D07, use OTHER-WIRE instead and stop payment on BANK-D07-wire.",
    "For INV-D07, I mean the transfer BANK-D07-wire. Cancel the allocation of that transfer and use OTHER-WIRE instead.",
    "For INV-D07, the payment reference is BANK-D07-wire. Cancel its allocation and use OTHER-WIRE instead.",
    "For INV-D07, I mean BANK-D07-wire. Cancel it and use OTHER-WIRE instead.",
])
def test_unlinked_customer_withdrawal_protects_the_named_transfer_at_intake(desk, monkeypatch, withdrawal):
    from desk import api

    call, path = desk
    p = Payment(call)
    before = financial_state(path)
    def new_message(mid, text):
        return call("/inbox/events", dict(message_id=mid, sender="customer", text=text))
    new_message("other-transfer", "For INV-D07, do not use payment reference OTHER-WIRE.")
    new_message("other-cancellation", "For INV-D07, cancel the allocation of OTHER-WIRE and use BANK-D07-wire instead.")
    new_message("other-antecedent", "For INV-D07, I mean the transfer OTHER-WIRE. Cancel the allocation of that "
                                   "transfer and use BANK-D07-wire instead.")
    new_message("different-target", "For INV-D07, I confirm BANK-D07-wire. Cancel the allocation of OTHER-WIRE.")
    new_message("other-invoice", "For INV-OTHER, do not use payment reference BANK-D07-wire.")
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO customer VALUES (?,?)", (WORKSPACE, "other-review-account"))
    with monkeypatch.context() as other:
        other.setattr(api, "ACCOUNT", "other-review-account")
        call("/session", {})
        new_message("foreign-withdrawal", "For INV-D07, do not use payment reference BANK-D07-wire.")
        new_message("foreign-conditional-hold",
                    "Please do not apply BANK-D07-wire to INV-D07 until we know whether INV-D08 is correct.")
        call(p.path, status=404)
    call("/session", {})
    old = p.preview()
    assert old["preview"]["action"] == "allocate"
    hold = dict(message_id="withdraw-new", sender="customer", text=withdrawal)
    origin = call("/inbox/events", hold)["case_id"]
    assert origin != p.case_id and not call("/cases/"+origin)["issues"]
    assert call("/inbox/events", hold)["case_id"] == origin
    p.decision(old, key="stale", status=409)
    assert p.preview()["preview"]["action"] == "request"
    while drain():
        pass
    inspection = call("/cases/"+origin)["runs"][-1]["result"]["inspection"]["payment"]
    assert (inspection["action"], inspection["owner"]) == ("request", "finance")
    p.reply("customer", "I confirm BANK-D07-wire for INV-D07.")
    assert p.finding()["outcome"] == "Reference disputed"
    assert financial_state(path) == before
    call("/inbox/events", dict(thread_ref=origin, message_id="confirm-new", sender="customer",
                               text="I confirm BANK-D07-wire for INV-D07."))
    p.decision(old, key="still-stale", status=409)
    fresh = p.preview()
    assert fresh["preview"]["action"] == "allocate"
    assert p.decision(fresh, key="confirmed") == p.decision(fresh, key="confirmed")
    allocations, ledger, balances, _ = financial_state(path)
    assert len(allocations) == len(ledger) == 1 and balances[0][-2:] == (0, "stopped")


@pytest.mark.parametrize("revision,withdrawal", [
    ("013_review_holds", "For INV-D07, do not use payment reference BANK-D07-wire."),
    ("014_receipt_and_payment_holds", "For INV-D07, cancel the allocation of BANK-D07-wire and use OTHER instead."),
    ("015_recheck_transfer_receiving", "For INV-D07, I mean BANK-D07-wire. Cancel that transfer and use OTHER instead."),
])
def test_upgrade_holds_preexisting_unlinked_withdrawal(desk, monkeypatch, revision, withdrawal):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, revision)
    with monkeypatch.context() as legacy:
        legacy.setattr(payments, "linked_reference_disputed", lambda *args: False)
        p = Payment(call)
        call("/inbox/events", dict(sender="customer", message_id="new-hold", text=withdrawal))
        old = p.preview()
        assert old["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    assert p.finding()["outcome"] == "Reference disputed"
    p.decision(old, key="pre-upgrade", status=409)
    assert financial_state(path) == before


@pytest.mark.parametrize("correction", [
    "For INV-D07, do not use payment reference BANK-D07-wire.",
    "For INV-D07 please ask finance to distinguish payment references BANK-D07-wire or UNKNOWN. We cannot tell which deposit it was.",
    "For INV-D07, was it UNKNOWN or BANK-D07-wire?",
    "For INV-D07 please distinguish payment references OTHER-A or OTHER-B.",
    "Correction for INV-D07: the correct payment reference is OTHER-WIRE. Please use this one instead.",
    "Correction for INV-D07: use OTHER-WIRE instead. A separate payment is also on the way.",
    "For INV-D07, please use payment reference OTHER-WIRE.",
    "I withdraw my earlier confirmation for INV-D07. Please do not allocate this payment. Finance is checking which deposit is ours.",
    "For INV-D07, please do not allocate this payment.",
])
def test_linked_payment_retraction_blocks_shared_issue_and_fresh_approval(desk, correction):
    call, path = desk
    first = Payment(call)
    other = Payment(call, second=True)
    assert first.issue == other.issue
    old = first.preview()
    sibling = other.preview()
    before = financial_state(path)
    first.reply("customer", correction)
    # Intake must protect the ledger before the asynchronous interpreter runs.
    for branch, preview in ((first, old), (other, sibling)):
        assert branch.finding()["outcome"] == "Reference disputed"
        assert branch.preview()["preview"]["action"] == "request"
        branch.decision(preview, key=branch.case_id+"-stale", status=409)
    receipt = call("/inbox/events", dict(sender="customer", message_id="unlinked-lookup",
                   text="Please check payment reference BANK-D07-wire for INV-D07."))
    while drain():
        pass
    lookup = call("/cases/"+receipt["case_id"])["runs"][-1]["result"]["inspection"]["payment"]
    assert (lookup["action"], lookup["owner"]) == ("request","finance")
    confirm = "I verified the payment reference BANK-D07-wire for INV-D07. Please use this one."
    other.reply("customer", "I confirm BANK-D07-wire for INV-D07.")
    first.reply("operator", confirm)
    for text in ("Could it be BANK-D07-wire?", "I verified BANK-D07-wire or UNKNOWN for INV-D07.",
                 "I verified BANK-D07-wire for INV-OTHER.", "Please check BANK-D07-wire."):
        first.reply("customer", text)
        assert first.preview()["preview"]["action"] == "request"
    assert financial_state(path) == before
    first.reply("customer", confirm)
    assert first.finding()["action"] == other.finding()["action"] == "allocate"
    first.decision(old, key="still-stale", status=409)
    fresh = first.preview()
    assert fresh["preview"]["effect"]["amount_sen"] == 120000
    receipt = first.decision(fresh, key="reconfirmed-payment")
    assert first.decision(fresh, key="reconfirmed-payment") == receipt
    allocations, ledger, balances, _ = financial_state(path)
    assert len(allocations) == len(ledger) == 1 and balances[0][-2:] == (0, "stopped")
    first.reply("customer","Do not use payment reference BANK-D07-wire for INV-D07.")
    assert financial_state(path)[:3] == (allocations,ledger,balances)


@pytest.mark.parametrize("old_revision,correction", [
    ("010_proof_scope", "For INV-D07, do not use payment reference BANK-D07-wire."),
    ("011_payment_scope_review", "Correction for INV-D07: the correct payment reference is OTHER-WIRE."),
    ("012_payment_alternatives", "For INV-D07, please do not allocate this payment."),
])
def test_payment_scope_upgrade_refreshes_old_unposted_finding(desk, monkeypatch, old_revision, correction):
    from alembic import command
    from alembic.config import Config
    from desk.domain import payments

    call, path = desk
    config = Config("alembic.ini")
    command.downgrade(config, old_revision)
    # Simulate the old approval behavior before upgrading the persisted finding.
    with monkeypatch.context() as old:
        old.setattr(payments,"linked_reference_disputed",lambda *args: False)
        p = Payment(call)
        p.reply("customer", correction)
        previous = p.preview()
        assert p.finding()["action"] == previous["preview"]["action"] == "allocate"
    before = financial_state(path)
    command.upgrade(config, "head")
    assert p.finding()["outcome"] == "Reference disputed"
    p.decision(previous, key="pre-upgrade", status=409)
    assert p.preview()["preview"]["action"] == "request" and financial_state(path) == before


def test_editing_claim_split_does_not_release_another_parents_payment_hold(desk):
    call, path = desk
    first = Payment(call)
    sibling = Payment(call, second=True)
    first.reply("customer", "The payment is not BANK-D07-wire for INV-D07.")
    view = first.case()
    call(first.path+"/issues", dict(message=view["claims"][0]["message"], expected_revision=view["facts_revision"],
         claims=[], request_key="unlink-retracted"), method="PUT")
    assert not first.case()["issues"]
    assert sibling.preview()["preview"]["action"] == "request"
    first.reply("customer", "I confirm BANK-D07-wire for INV-D07.")
    assert sibling.preview()["preview"]["action"] == "allocate" and not financial_state(path)[0]


def test_reference_correction_is_scoped_to_the_invoice_in_a_shared_complaint(desk):
    call, path = desk
    first, other = Payment(call), Payment(call, "D08")
    # Both verified issues are on the same complaint, and D08 also has its own parent.
    first.reply("customer", "Check payment reference BANK-D08-wire for INV-D08.")
    view = first.case()
    msg = next(m for m in view["messages"] if "BANK-D08-wire" in m["body"])
    split = call(first.path+"/issues", dict(expected_revision=view["facts_revision"], request_key="link-second",
        message=msg["id"], claims=[dict(category="payment", span=msg["body"], invoice="INV-D08",
                                        reference="BANK-D08-wire")]), method="PUT")
    assert split["issues"][0]["id"] == other.issue
    first.reply("customer", "For INV-D07, a separate payment has payment references OTHER-A or OTHER-B.")
    assert first.preview()["preview"]["action"] == "allocate"
    first.reply("customer", "For INV-D07, do not allocate a separate payment with payment reference OTHER-A.")
    assert first.preview()["preview"]["action"] == "allocate"
    first.reply("customer", "I withdraw my earlier confirmation of the delivery for INV-D07.")
    assert first.preview()["preview"]["action"] == "allocate"
    first.reply("customer", "For INV-D07, do not allocate the payment. For INV-D08, I confirm BANK-D08-wire.")
    assert first.preview()["preview"]["action"] == "request"
    assert other.preview()["preview"]["action"] == "allocate"
    assert not financial_state(path)[1]


@pytest.mark.parametrize(("kind", "fields"), [
    ("allocation_preview", dict(transfer_id="wire", amount_sen=100, status="unapproved", created_utc="2026-11-18T09:30:00Z")),
    ("allocation_receipt", dict(transfer_id="wire", amount_sen=100, request_key="key", payload="original", status="committed", receipt_id="original")),
    ("finance_search", dict(currency="MYR", candidate_count=0, scope_account=ACCOUNT, result="No matches")),
])
def test_historical_import_contract(kind, fields):
    def export_row(**changes):
        return Export(**record(kind, "sample", invoice="INV-D07", **(fields | changes)))
    scope = (WORKSPACE, ACCOUNT)
    parse(export_row(), scope, "finance")
    with pytest.raises(InvalidExport):
        parse(export_row(), scope, "customer")
    invalid = [dict(account="foreign"), dict(workspace="foreign")]
    if "amount_sen" in fields:
        invalid.extend([dict(amount_sen=0), dict(status="pending")])
    if "created_utc" in fields:
        invalid.append(dict(created_utc="2026-11-18T09:30:00+02:00"))
    for changes in invalid:
        with pytest.raises(InvalidExport):
            parse(export_row(**changes), scope, "finance")


def test_operator_can_look_up_original_without_posting(desk):
    call, path = desk
    for kind in ("invoice", "transfer", "remittance", "allocation"):
        call("/imports", export(kind, "D07"))
    original = record("allocation_receipt", "original", invoice="INV-D07", transfer_id="D07-wire",
                      amount_sen=120000, request_key="D07-alloc", payload="Original payload",
                      status="committed", receipt_id="finance-original")
    call("/imports", original)
    before = financial_state(path)
    async def wrong_category(context):
        return "inspect_delivery", dict(claims=[dict(category="delivery", span=context["text"], handle="INV-D07")],
                                        additional=[], answer_span=None), {}
    for attempt, interpreter in enumerate((None, wrong_category)):
        event = call("/inbox/events", dict(message_id=f"lookup-{attempt}", sender="operator",
                     text="Find D07-alloc for INV-D07.", message_date="2026-12-03"))
        assert drain(interpreter)
        case = "/cases/" + event["case_id"]
        result = call(case)["runs"][-1]["result"]["inspection"]
        assert result["receipt_lookup"]
        assert result["payment"]["original_receipt"] == dict(id="finance-original", source="original@1")
        assert call(case+"/sources/original@1")["parsed_fields"]["payload"] == "Original payload"
        assert financial_state(path) == before


@pytest.mark.parametrize("reversed_sen, status", [(60000, "reversed"), (20000, "partially reversed")])
def test_operator_receipt_lookup_selects_exact_request_after_reversal(desk, reversed_sen, status):
    call, path = desk
    p = Payment(call)
    for label in ("early", "later"):
        key = "request-" + label
        p.import_row(export("allocation", "D07", source_id="allocation-"+label, origin_action=key, applied_sen=60000))
        p.import_row(record("allocation_receipt", "proof-"+label, invoice="INV-D07", transfer_id="D07-wire",
                            amount_sen=60000, request_key=key, payload="allocate-"+label, status="committed",
                            receipt_id="receipt-"+label))
    p.import_row(export("allocation", "D07", source_id="undo", origin_action="reverse-early",
                        entry_type="reversal", reversal_ref="request-early", applied_sen=reversed_sen))
    before = financial_state(path)

    def inspect(key, followup="", invoice_first=False):
        # Use the already-linked complaint as well as the new-thread path in the original lookup test.
        target = f"on INV-D07 for {key}" if invoice_first else f"for {key} on INV-D07"
        msg = call("/inbox/events", dict(thread_ref=p.case_id, sender="operator",
                   message_id=f"lookup-{len(p.case()['messages'])}", text=f"Find the allocation receipt {target}.{followup}"))
        while drain():
            pass
        result = next(r for r in p.case()["runs"] if r["message"] == msg["receipt_id"])["result"]["inspection"]
        assert result["receipt_lookup"] and financial_state(path) == before
        return result["payment"]

    for label, expected, net in (("early", status, 60000-reversed_sen), ("later", "posted", 60000)):
        f = inspect("request-"+label)
        assert f["original_receipt"] == {"id":"receipt-"+label, "source":"proof-"+label+"@1"}
        assert (f["posting_status"], f["net_applied_sen"], f["balance_sen"]) == (expected, net, reversed_sen)
        assert expected in f["reason"] and f["action"] == "explanation" and not f["effect"]
        assert call(p.path+"/sources/"+f["original_receipt"]["source"])["parsed_fields"]["payload"] == "allocate-"+label
    assert inspect("request-early on INV-D07. Do not use request-later")["request_key"] == "request-early"
    for original, corrected in (("early", "later"), ("later", "early")):
        for invoice_first in (False, True):
            f = inspect("request-"+original, f" Correction: I meant request-{corrected} instead.", invoice_first)
            assert f["original_receipt"] == {"id":"receipt-"+corrected, "source":"proof-"+corrected+"@1"}
    for suffix in (" Correction: I meant request-unknown instead.",
                   " Use request-unknown instead.",
                   " Correction: I meant request-later instead. Do not use request-later."):
        for invoice_first in (False, True):
            f = inspect("request-early", suffix, invoice_first)
            assert f["owner"] == "finance" and "original_receipt" not in f
    for invoice_first in (False, True):
        for operand in ("request-early;02", "request-early!02", "request-early+02"):
            f = inspect(operand, invoice_first=invoice_first)
            assert f["owner"] == "finance" and "original_receipt" not in f
    for key in ("request-early or request-later", "unknown-request-key",
                "request-missing on INV-D07. Do not use request-early"):
        f = inspect(key)
        assert f["owner"] == "finance" and not f["action"] and "original_receipt" not in f
    p.import_row(record("allocation_receipt", "conflict", invoice="INV-D07", transfer_id="D07-wire",
                        amount_sen=60000, request_key="request-early", payload="different",
                        status="committed", receipt_id="receipt-early"))
    before = financial_state(path)
    assert "original_receipt" not in inspect("request-early")


def test_request_keys_are_literal_and_longer_keys_remain_distinct(desk):
    call, path = desk
    for kind in ("invoice", "transfer", "remittance"):
        call("/imports", export(kind, "D07"))
    keys = ("Allocation-A", "allocation-a", "allocation-a.2", "batch;01")
    for i, key in enumerate(keys):
        call("/imports", export("allocation", "D07", source_id=f"payment-{i}", origin_action=key, applied_sen=30000))
        call("/imports", record("allocation_receipt", f"proof-{i}", invoice="INV-D07", transfer_id="D07-wire",
                                amount_sen=30000, request_key=key, payload=f"payload-{i}", status="committed",
                                receipt_id=f"receipt-{i}"))
    before = financial_state(path)
    lookups = [(*pair, False) for pair in enumerate((*keys, "ALLOCATION-A", "allocation-a.3"))]
    lookups.append((3, "batch;01", True))
    for i, key, invoice_first in lookups:
        target = f"on INV-D07 for {key}" if invoice_first else f"for {key} on INV-D07"
        case = call("/inbox/events", dict(sender="operator", message_id=f"lookup-{i}-{invoice_first}",
                    text=f"Find the allocation receipt {target}."))["case_id"]
        while drain():
            pass
        finding = call("/cases/"+case)["runs"][-1]["result"]["inspection"]["payment"]
        if i < len(keys):
            assert finding["request_key"] == key
            assert finding["original_receipt"] == dict(id=f"receipt-{i}", source=f"proof-{i}@1")
        else:
            assert finding["owner"] == "finance" and "original_receipt" not in finding
        assert financial_state(path) == before


def test_receipt_exclusions_preserve_punctuation_inside_keys():
    from desk.inspection import requested_keys

    keys = {"batch", "batch;01", "batch!02", "do not use"}
    assert requested_keys(keys, "Find batch;01; exclude batch!02.") == {"batch;01"}
    assert requested_keys(keys, "Exclude batch;01. Find batch!02.") == {"batch!02"}
    assert requested_keys(keys, "Find do not use; exclude batch.") == {"do not use"}
    assert not requested_keys(keys, "Retrieve batch;99 for this cumulative report.")


def test_passive_revocation_only_disputes_the_named_transfer():
    from desk.payment_scope import withdrawal_targets

    aliases = {"BANK-A", "BANK-B"}
    assert withdrawal_targets("My approval for BANK-B has been revoked.", aliases, {"BANK-A"}) == {"BANK-B"}
    assert not withdrawal_targets("My approval for BANK-B is not withdrawn.", aliases)


def test_direct_apply_only_withdraws_the_named_reference():
    from desk.payment_scope import withdrawal_targets

    refs = {"REF-A", "REF-AB", "REF-B"}
    assert withdrawal_targets('Do not apply "ref-ab"; use REF-B instead.', refs, payment_only=True) == {"REF-AB"}
    assert not withdrawal_targets("Do not apply the discount while checking REF-B.", refs, payment_only=True)


@pytest.mark.parametrize(("wording", "expected"), [
    ('Do not apply either "ref-ab" or REF-A and use REF-B instead.', {"REF-AB", "REF-A"}),
    ("Do not apply the transfer REF-A or the payment reference REF-AB.", {"REF-A", "REF-AB"}),
    ("Do not allocate both REF-A and REF-AB pending confirmation of REF-B.", {"REF-A", "REF-AB"}),
    ("Do not post REF-A, REF-AB, or REF-C; apply REF-B instead.", {"REF-A", "REF-AB", "REF-C"}),
])
def test_hold_consumes_only_the_coordinated_references(wording, expected):
    from desk.payment_scope import withdrawal_targets

    refs = {"REF-A", "REF-AB", "REF-B", "REF-C"}
    assert withdrawal_targets(wording, refs, payment_only=True) == expected


@pytest.mark.parametrize("joiner", [", ", ",\n", "; ", " and ", " or ", "/", " & ", " | "])
def test_unimported_reference_never_truncates_a_hold(joiner):
    from desk.payment_scope import withdrawal_targets

    names = {"Wire.A", "WIRE.A", "Wire; B", "replacement"}
    for order in permutations(("wire.a", '"Wire; B"', 'awaiting bank import')):
        references = joiner.join(order)
        for hold in (f"Do not apply {references}", f"Hold {references}",
                     f"My approval for {references} is withdrawn"):
            text = f"{hold}; use replacement instead."
            assert withdrawal_targets(text, names, payment_only=True) == names - {"replacement"}, text


def test_historical_preview_is_read_only_and_shows_spent_funds(desk):
    call, path = desk
    p = Payment(call)
    before = financial_state(path)
    old = record("allocation_preview", "preview-history", invoice="INV-D07", transfer_id="D07-wire",
                 amount_sen="120000", status="unapproved", created_utc="2026-11-18T09:30:00Z")
    assert p.import_row(old)["new_versions"] == 1
    assert p.finding()["action"] == "allocate" and financial_state(path) == before
    p.import_row(export("allocation", source_id="spent-funds", case="D07", invoice="INV-other"))
    after_spend = financial_state(path)
    assert after_spend == before
    finding = p.finding()
    assert "stale" in finding["reason"].lower() and "preview-history@1" in finding["sources"]
    assert finding["action"] is None and finding["balance_sen"] == 120000
    assert p.import_row({**old, "filename":"renamed.csv"})["new_versions"] == 0
    assert financial_state(path) == after_spend
    proof = call(p.path+"/sources/preview-history@1")
    assert proof["role"] == "finance" and proof["raw_header"] + proof["raw_row"] == old["content"]


def test_historical_receipt_needs_a_matching_posting_and_preserves_original(desk):
    call, path = desk
    p = Payment(call)
    details = dict(invoice="INV-D07", transfer_id="D07-wire", amount_sen=120000, request_key="legacy-action",
                   payload="Allocate the agreed amount", status="committed", receipt_id="finance-original")
    source = record("allocation_receipt", "receipt-history", **details)
    before = financial_state(path)
    p.import_row(source)
    assert p.finding()["action"] is None and financial_state(path) == before
    p.import_row(export("allocation", "D07", origin_action="legacy-action"))
    posted_state = financial_state(path)
    assert not posted_state[0] and not posted_state[1] and not posted_state[3]
    assert p.finding()["balance_sen"] == 0 and p.finding()["reminders"] == "stopped"
    assert "finance-original" in p.finding()["reason"] and "receipt-history@1" in p.finding()["sources"]
    assert p.finding()["original_receipt"] == dict(id="finance-original", source="receipt-history@1")
    assert p.import_row({**source, "filename":"replay.csv"})["new_versions"] == 0
    assert financial_state(path) == posted_state
    proof = call(p.path+"/sources/receipt-history@1")
    assert proof["parsed_fields"]["payload"] == details["payload"] and proof["raw_header"]+proof["raw_row"] == source["content"]
    p.import_row(record("allocation_receipt", "different-payload", **{**details, "payload":"Changed payload"}))
    assert p.finding()["state"] == "Needs review" and p.finding()["action"] is None
    assert financial_state(path) == posted_state


def test_finance_search_scope_versions_and_provenance(desk):
    call, path = desk
    p = Payment(call, "D09")
    before = financial_state(path)
    fields = dict(invoice="INV-D09", currency="MYR", candidate_count=0, scope_account=ACCOUNT, result="No linked transfer")
    def search(**changes):
        return record("finance_search", "search-history", **{**fields, **changes})
    for invalid in [dict(scope_account="AC-other"), dict(account="AC-other"), dict(candidate_count="-1"), dict(candidate_count="1.5")]:
        call("/imports", search(**invalid), 422)
    p.import_row(search())
    assert p.finding()["action"] == "request" and ACCOUNT in p.finding()["reason"]
    assert "search-history@1" in p.finding()["sources"]
    conflict = call("/imports", {**search(result="Conflicting content"), "case_id":p.case_id}, 409)
    assert conflict["status"] == "quarantined" and "conflicting" in p.finding()["reason"]
    p.import_row(search(version=2, result="Search repeated"))
    assert "search-history@2" in p.finding()["sources"] and "search-history@1" not in p.finding()["sources"]
    assert call(p.path+"/sources/search-history@1")["current"] is False
    assert call(p.path+"/sources/search-history@2")["parsed_fields"]["candidate_count"] == 0
    assert financial_state(path) == before


@pytest.mark.parametrize("conditional_reply", [
    None,
    "Please email a receipt, but this approval requires finance confirmation.",
    "Our approval is valid only if finance confirms the remittance.",
    "My approval is not valid.",
    "My approval is no longer valid.",
])
def test_full_match_replay_and_restart(desk, conditional_reply):
    call, path = desk
    p = Payment(call)
    preview = p.preview()
    assert preview["preview"]["effect"]["amount_sen"] == 120000
    if conditional_reply:
        customer_note(call, "I approve the allocation of BANK-D07-wire.", thread=p.case_id)
        preview = p.preview()
        customer_note(call, conditional_reply, thread=p.case_id)
        p.decision(preview, status=409)
        preview = p.preview()
        assert preview["preview"]["action"] == "request"
    original = financial_state(path)
    receipt = decision_after_restart(preview)
    before = financial_state(path)
    assert decision_after_restart(preview) == p.decision(preview) == receipt and financial_state(path) == before
    assert p.case()["state"] == "Open"
    if conditional_reply:
        assert receipt["effect"]["action"] == "request"
        assert before[:3] == original[:3] and len(before[3]) == len(original[3]) + 1
        assert (p.finding()["balance_sen"], p.finding()["reminders"]) == (120000, "active")
    else:
        assert receipt["effect"]["balance_sen"] == 0 and receipt["effect"]["reminders"] == "stopped"
        assert list(map(len, before)) == [1, 1, 1, 1]
        assert p.finding()["outcome"] == "Allocation posted"


def test_racing_two_cases(desk):
    call, path = desk
    first, second = Payment(call), Payment(call, second=True)
    assert first.case_id != second.case_id
    previews = [first.preview(), second.preview()]
    def approve(preview):
        result = first.decision(preview, key=preview["id"], status=(200, 409))
        if "detail" in result:
            assert "Preview changed" in result["detail"] or "Eligibility changed" in result["detail"]
            return "stale"
        assert result["effect"]["action"] == "allocate"
        return "posted"
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(approve, previews)) == ["posted", "stale"]
    assert list(map(len, financial_state(path))) == [1, 1, 1, 1]
    for case in (first, second):
        assert case.finding()["reminders"] == "stopped" and case.case()["state"] == "Open"


def test_version_rejection_and_receipt_failure_roll_back(desk):
    call, path = desk
    p = Payment(call)
    first = p.preview()
    current = call("/proposals/"+first["id"], dict(**token(first), wording="courteous"), method="PATCH")
    before = financial_state(path)
    p.decision(first, status=409)
    assert financial_state(path) == before
    engine = engine_for_demo()
    with pytest.raises(IntegrityError, match="receipt unavailable"):
        with engine.begin() as db:
            db.exec_driver_sql("""CREATE TEMP TRIGGER unavailable BEFORE INSERT ON action_receipt
                BEGIN SELECT RAISE(ABORT,'receipt unavailable'); END""")
            decide(db, (WORKSPACE, ACCOUNT), current["id"],
                   Decision(**token(current), request_key="interrupted", decision="approve"), OPERATOR)
    engine.dispose()
    assert financial_state(path) == before
    receipt = p.decision(current, choice="reject")
    assert receipt["effect"] is None and financial_state(path)[:3] == before[:3]


def test_posted_precedence_mirror_and_reversal(desk):
    call, path = desk
    p = Payment(call, "D08")
    fields = dict(invoice="INV-D08", transfer_id="D08-wire", origin_action="applied", applied_sen=70000)
    p.import_row(export("allocation", "D07", source_id="prior", **fields))
    p.import_row({**export("allocation", "D07", source_id="mirror", **fields), "adapter":"ledger_entry"})
    for kind in ("transfer", "remittance"):
        p.import_row(export(kind, "D08", index=1))
    f = p.finding()
    assert f["outcome"] == "Already posted" and f["balance_sen"] == 50000 and f["reminders"] == "active"
    assert call(p.path+"/sources/prior@1")["kind"] == "allocation"
    p.decision(p.preview())
    assert p.finding()["state"] == "Resolved" and p.case()["state"] == "Open"
    p.import_row(export("allocation", "D07", source_id="undo", **{**fields, "origin_action":"undo"},
                        entry_type="reversal", reversal_ref="applied"))
    f = p.finding()
    assert f["balance_sen"] == 120000 and f["transfers"]["D08-wire"]["available_sen"] == 120000
    assert f["outcome"] == "Competing transfers" and not financial_state(path)[1]


@pytest.mark.parametrize("change", ["second", "funds", "balance"])
def test_stale_or_changed_under_lock(desk, change):
    call, path = desk
    p = Payment(call, "D08")
    preview = p.preview()
    if change == "second":
        for kind in ("transfer", "remittance"):
            p.import_row(export(kind, "D08", index=1))
        assert p.finding()["outcome"] == "Competing transfers"
    else:
        # Simulate a source writer changing financial facts independently of the complaint revision.
        engine = engine_for_demo()
        with engine.begin() as db:
            row = (export("invoice", "D08", version=2, billed_boxes=75) if change == "balance" else
                   export("allocation", "D07", source_id="other-application", invoice="INV-other",
                          transfer_id="D08-wire", applied_sen=60000))
            save_export(db, (WORKSPACE, ACCOUNT), Export(**row))
        engine.dispose()
        assert p.case()["facts_revision"] == preview["preview"]["facts_revision"]
    before = financial_state(path)
    p.decision(preview, status=409)
    assert financial_state(path) == before


def test_partial_and_pending_credit(desk):
    call, path = desk
    p = Payment(call, "D10")
    assert p.finding()["outcome"] == "Partial payment"
    p.import_row(export("approval", "D10"))
    f = p.finding()
    assert (f["balance_sen"], f["available_sen"], f["pending_credits"]) == (120000, 80000, {"D10-fix":40000})
    assert f["owner"] == "billing" and f["action"] is None
    before = financial_state(path)
    call(p.path+"/proposals", dict(issue=p.issue, expected_revision=p.case()["facts_revision"]), 409)
    assert financial_state(path) == before
    p.import_row(export("billing_completion", "D10"))
    assert p.finding()["balance_sen"] == 80000 and p.preview()["preview"]["action"] == "allocate"


def test_unreferenced_and_other_account(desk):
    call, path = desk
    engine = engine_for_demo()
    with engine.begin() as db:
        db.exec_driver_sql("INSERT INTO customer VALUES (?,?)", (WORKSPACE, "AC-other"))
        for kind in ("transfer", "remittance"):
            row = export(kind, "D07", account="AC-other", invoice="INV-D09", reference="BANK-D09-wire")
            save_export(db, (WORKSPACE, "AC-other"), Export(**row))
    engine.dispose()
    p = Payment(call, "D09")
    f = p.finding()
    assert f["balance_sen"] == 120000 and f["action"] == "request" and f["owner"] == "finance"
    assert not f["transfers"] and "invoice-linked remittance" in f["reason"]
    assert all("D07" not in ref for ref in f["sources"])
    before = financial_state(path)
    req = p.preview()
    assert req["preview"]["action"] == "request"
    p.decision(req)
    assert financial_state(path)[:3] == before[:3] and p.finding()["request"] == req["id"]
    p.reply("finance", "Invoice advice attached.", [export("remittance", "D07", source_id="D09-advice",
            invoice="INV-D09", reference="BANK-D09-wire", remittance="ADV-D09-wire")], request_ref=req["id"])
    assert p.finding()["outcome"] == "Reference verified" and not p.finding().get("request")
    case = p.case()
    msg = next(m for m in case["messages"] if m["sender"] == "customer")
    call(p.path+"/issues", dict(message=msg["id"], request_key="link-advice",
         expected_revision=case["facts_revision"], claims=[dict(category="payment", span=msg["body"],
         invoice="INV-D09", reference="BANK-D09-wire")]), method="PUT")
    assert p.finding()["action"] == "allocate"
