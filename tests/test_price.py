"""Phase 5 standalone pricing exits via clerk, sales and billing HTTP routes."""
import json
import sqlite3

import pytest

from test_delivery import Branch, billing
from test_intake import desk, export


class Pricing(Branch):
    def __init__(self,call,fixture="D04"):
        self.call = call
        self.case_id = self.open(fixture)
        self.path = "/cases/"+self.case_id
        self.import_row(export("invoice",fixture))
        case = self.case()
        msg = case["messages"][0]
        result = call(self.path+"/issues",dict(message=msg["id"],request_key="confirm",
                      expected_revision=case["facts_revision"],claims=[dict(span=msg["body"],category="price",
                      invoice="INV-"+fixture,line="PO-"+fixture+"-1",coverage="Whole line")]),method="PUT")
        self.issue = result["issues"][0]["id"]

    def finding(self):
        return self.case()["price_findings"][-1]


def posted_balance(path):
    with sqlite3.connect(path) as db:
        return db.execute("""SELECT sum(boxes*unit_sen)-(SELECT coalesce(sum(amount_sen),0) FROM credit_entry)
                          FROM invoice_line""").fetchone()[0]


def test_sales_reply_through_posted_credit(desk):
    call,path = desk
    p = Pricing(call)
    req = p.preview()
    assert req["preview"]["recipient"] == "sales"
    p.decision(req,"sales-request")
    p.reply("sales","The rate is RM20.",request_ref=req["id"])
    assert p.finding()["request"] == req["id"]
    p.reply("sales","Accepted terms attached.",[export("agreement","D04")],request_ref=req["id"])
    old = p.preview()
    p.import_row(export("agreement","D04",version=2))
    p.decision(old,"stale",status=409)
    assert posted_balance(path) == 240000
    preview = p.preview()
    assert preview["preview"]["basis"]["agreement_source"] == "agreement-D04-terms@2"
    component = preview["preview"]["effect"]["component"]
    assert (component["reason"],component["quantity_boxes"],component["amount_sen"]) == ("price",100,40000)
    decision = p.decision(preview)
    assert p.decision(preview) == decision and posted_balance(path) == 240000
    assert p.finding()["posted_line_sen"] == 240000 and p.finding()["projected_line_sen"] == 200000
    bad = billing(preview,"bad",invoice="INV-D04",external_id="wrong",total_sen=39000,
                  components=json.dumps([{**component,"amount_sen":39000}]))
    p.reply("billing","Partial amount.",[bad])
    assert p.finding()["state"] == "Awaiting completion" and posted_balance(path) == 240000
    good = billing(preview,invoice="INV-D04")
    receipt = p.reply("billing","Correction posted.",[good])["completion_receipts"]
    assert p.import_row(good)["completion_receipts"] == receipt
    assert posted_balance(path) == 200000 and p.finding()["state"] == "Resolved" and p.case()["state"] == "Open"
    assert p.finding()["posted_line_sen"] == 200000
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM credit_entry").fetchone() == (1,)


def test_conflicting_versions_and_explicit_amendment(desk):
    call,_ = desk
    p = Pricing(call,"D05")
    p.import_row(export("agreement","D05"))
    second = export("agreement","D05",index=1)
    p.import_row(second)
    assert p.finding()["owner"] == "sales" and "which accepted" in p.finding()["reason"]
    # Correct the second source's registered identity via a verified source version.
    # Two independent original agreements still conflict. A higher version alone cannot win.
    p.import_row(export("agreement","D05",index=1,version=2))
    assert p.finding()["action"] == "request"
    # The accepted amendment replaces the first agreement. The other independent
    # agreement no longer covers the order date after the verified correction.
    p.import_row(export("agreement","D05",index=1,version=3,effective_to="2026-11-10"))
    amended = export("agreement","D05",source_id="amend-terms",agreement_id="revised",
                     supersedes_id="D05-sheet",unit_sen=1900)
    p.reply("sales","Accepted amendment.",[{**amended,"adapter":"amendment"}])
    f = p.finding()
    assert f["basis"]["agreement_source"] == "amend-terms@1" and f["basis"]["adjustment_sen"] == 50000
    assert "superseded" in f["candidates"]["agreement-D05-sheet@1"]


def test_accepted_agreement_can_reference_predecessor_source_identity(desk):
    call, _ = desk
    p = Pricing(call, "D05")
    p.import_row(export("agreement", "D05"))
    revised = dict(source_id="revised-source", agreement_id="revised-terms", supersedes_id="agreement-D05-sheet", unit_sen=1900)
    p.import_row(export("agreement", "D05", **revised))
    assert p.finding()["basis"]["agreement_source"] == "revised-source@1"
    p.import_row(export("agreement", "D05", source_id="ambiguous-alias", agreement_id="agreement-D05-sheet"))
    assert p.finding()["action"] == "request"


@pytest.mark.parametrize("changes,action,reason",[
    ({"effective_to":"2026-11-10"},"request","effective dates"),
    ({"min_boxes":101},"request","quantity tier"),
    ({"acceptance":""},"request","acceptance"),
    ({"terms":"discount pending"},"request","tax and discount"),
    ({"unit_sen":2400},"explanation","0 sen"),
    ({"unit_sen":2500},None,"underbilling"),
])
def test_price_decision_table(desk,changes,action,reason):
    call,path = desk
    p = Pricing(call,"D06")
    p.import_row(export("agreement","D06",**{"effective_to":"2026-11-30",**changes}))
    f = p.finding()
    assert f["action"] == action and reason in (f["reason"]+" "+" ".join(f["candidates"].values()))
    if action == "explanation":
        p.decision(p.preview())
        assert p.finding()["state"] == "Resolved"
    assert posted_balance(path) == 240000


@pytest.mark.parametrize("kind",["approval","billing_completion"])
def test_prior_adjustment_blocks_duplicate(desk,kind):
    call,path = desk
    p = Pricing(call)
    p.import_row(export("agreement","D04"))
    old = p.preview()
    p.import_row(export(kind,"D04"))
    f = p.finding()
    assert f["action"] is None and "overlapping" in f["reason"]
    p.decision(old,status=409)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT count(*) FROM remedy").fetchone() == (0,)


def test_tier_selection_and_unidentified_amendment(desk):
    call,path = desk
    p = Pricing(call)
    p.import_row(export("agreement","D04",max_boxes=99))
    p.import_row(export("agreement","D04",source_id="tier-b",agreement_id="hundred",
                        min_boxes=100,max_boxes=150,unit_sen=1800))
    f = p.finding()
    assert f["basis"]["agreement_source"] == "tier-b@1" and f["basis"]["adjustment_sen"] == 60000
    assert "quantity tier excludes" in f["candidates"]["agreement-D04-terms@1"]
    staged = p.preview()
    p.decision(staged)
    amendment = export("agreement","D04",source_id="orphan",agreement_id="unverified",
                       supersedes_id="unidentified",unit_sen=1750)
    p.reply("sales","Revised agreement.",[{**amendment,"adapter":"amendment"}])
    assert p.finding()["state"] == "Needs review" and "predecessor" in p.finding()["reason"]
    p.reply("billing","Completion on old terms.",[billing(staged,invoice="INV-D04")])
    assert posted_balance(path) == 240000
