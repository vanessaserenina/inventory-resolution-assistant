"""Customer questions and scope recovery for the guided desk. Never bind an issue here."""
import json
import re

from .routing import WORDS, shortlist


# Only an affirmative, standalone reference can replace the scope of an earlier
# question. A new complaint, a denial and a choice between two bills are different.
REFERENCE = re.compile(
    r"\s*(?:(?:hi|sorry|yes|thanks|confirmed|sure)[,!. ]+)*"
    r"(?:(?:it['’]s|it is|it was|i meant|i mean|this is for|it['’]s for|it is for|"
    r"the correct|the|my|our|here['’]s|here is)\s+)*"
    r"(?:invoice(?:\s*(?:number|no\.?|id|ref(?:erence)?))?\s*(?:is|was)?\s*)?"
    r"[:#-]?\s*((?:INV[- ]?)?D\d+)(?:[,.! ]+(?:thanks|thank you))?[.! ]*", re.I)


def distinguish_quantity(result, text):
    """A billed count by itself cannot establish a second, unit-price dispute."""
    claims = {c["category"]: c for c in result["claims"]}
    if (result["operation"] != "propose_issues" or not {"delivery", "price"} <= claims.keys()
            or re.search(r"\b(?:RM|MYR)\s*\d|\b(?:price|pricing|rate|each|agreed|discount|cost|per)\b", text, re.I)):
        return
    span = claims["price"]["span"]
    if not re.fullmatch(r"(?:i was |we were |you )?(?:charged|billed|invoiced) (?:us |me )?for "
                        r"\d+(?: (?:units|boxes|cartons|tins))?[.!?]?", span.strip(), re.I):
        return
    result["claims"].remove(claims["price"])
    result["additional"].append(span)
    if len(result["claims"]) == 1:
        result["operation"] = "inspect_delivery" if claims["delivery"]["handle"] else "clarify_link"


def resume(db, args, received, inventory, context, day, numbers):
    """Re-run intake over the customer text that owns the quote, with a resolved reference."""
    if db.exec_driver_sql("SELECT 1 FROM complaint_issue WHERE w=? AND a=? AND complaint=? LIMIT 1", args).first():
        return
    prior = db.exec_driver_sql("""SELECT m.id,r.shortlist,r.status,r.result
        FROM intake_receipt i JOIN message m ON (m.w,m.a,m.complaint,m.id)=(i.w,i.a,i.complaint,i.message)
        JOIN run r ON (r.w,r.a,r.complaint,r.message)=(m.w,m.a,m.complaint,m.id)
        WHERE i.w=? AND i.a=? AND i.complaint=? AND i.received<? AND m.sender='customer'
        AND r.operation='interpret' ORDER BY i.received DESC,r.queued_at DESC LIMIT 1""",
        (*args, received)).first()
    if not prior or prior.status != "completed":
        return
    listing = context["shortlist"]
    previous = json.loads(prior.shortlist)
    earlier = json.loads(prior.result)
    answer = REFERENCE.fullmatch(context["text"])
    # Before any issue is confirmed the answer is still intake, not a staff reply.
    context["reply"] = None
    if not answer and (listing.get("excluded_invoices") or len(listing["candidates"]) > 1) and re.fullmatch(
            r"(?:maybe |possibly |not |either )?INV-D\d+(?: (?:or|and) INV-D\d+)?[.? ]*", context["text"], re.I):
        # Preserve the unanswered question without choosing between competing references.
        context["claim_message"] = earlier.get("claim_message") or prior.id
        return
    if answer:
        invoice = "INV-" + re.sub("^INV[- ]?", "", answer[1].upper())
        original = earlier.get("claim_message") or prior.id
        text = db.exec_driver_sql("""SELECT body FROM message WHERE w=? AND a=? AND complaint=?
            AND id=? AND sender='customer'""", (*args, original)).scalar_one()
        if REFERENCE.fullmatch(text):
            return
        # Keep the source quote through an unsuccessful correction as well.
        context["claim_message"] = original
        if invoice not in numbers:
            listing.update(candidates=[], total=0, unknown=[invoice])
            return
        context["text"] = text
    elif (not listing["candidates"] and not listing.get("unknown") and not listing.get("excluded_invoices")
          and not previous.get("unknown") and len(previous["candidates"]) == 1
          and "Exact invoice reference" in previous["candidates"][0]["reasons"]
          and not re.search(r"\b(?:inv[- ]|D\d+|different invoice|wrong invoice|another invoice)", context["text"], re.I)):
        invoice = previous["candidates"][0]["handle"]
    else:
        return
    # Rebuild today's candidate and line list from records, never from an old finding.
    exact = [c for c in shortlist(inventory, invoice, day, listing["window_days"], customer_intake=True)["candidates"]
             if c["handle"] == invoice and "Exact invoice reference" in c["reasons"]]
    if len(exact) == 1:
        listing.update(candidates=exact, total=1, truncated=False)
        context["confirmed_invoice"] = invoice


def question(db, args, facts):
    """Return a reviewable question, never an inference about missing evidence."""
    if facts:
        # After a customer supplies extra evidence on an already confirmed issue,
        # let the clerk review the new facts instead of repeating the same request.
        answered = db.exec_driver_sql("""SELECT 1 FROM complaint_update u
            JOIN update_decision d USING(w,a,complaint,version)
            JOIN intake_receipt i USING(w,a,complaint)
            JOIN message m ON (m.w,m.a,m.complaint,m.id)=(i.w,i.a,i.complaint,i.message)
            WHERE u.w=? AND u.a=? AND u.complaint=? AND json_extract(u.preview,'$.kind')='clarification'
            AND json_array_length(u.preview,'$.issues')>0 AND json_extract(d.receipt,'$.decision')='approve'
            AND json_extract(i.receipt,'$.facts_revision')>u.facts_revision AND m.sender='customer' LIMIT 1""",args).first()
        if answered or any(i["pending"] for i in facts):
            return
        for issue in facts:
            f = issue["finding"]
            if issue["state"] == "Resolved" or f.get("action") in ("credit", "allocate", "reconcile"):
                continue
            if not issue["invoice"]:
                return ("Which invoice is this about?", "Could you send the full invoice number shown on your invoice?")
            if issue["category"] == "payment" and (issue["provisional"] or f.get("outcome") in (
                    "Amount differs", "Competing transfers", "Reference disputed", "Reference needs clarification")):
                return ("Confirm the transfer details",
                        f"Could you confirm the payment date, amount and bank transfer reference for {issue['invoice']}? "
                        "That will help us check the payment against our records.")
            if issue["provisional"]:
                return ("Which items are affected?",
                        f"Which item or shipment on {issue['invoice']} should we check? Please include the quantity or line number.")
        return

    run = db.exec_driver_sql("""SELECT r.status,r.result,r.shortlist,m.body FROM run r
        JOIN message m ON (m.w,m.a,m.complaint,m.id)=(r.w,r.a,r.complaint,r.message)
        JOIN complaint c ON (c.w,c.a,c.id,c.facts_revision)=(r.w,r.a,r.complaint,r.facts_revision)
        WHERE r.w=? AND r.a=? AND r.complaint=? AND r.operation='interpret' AND m.sender='customer'
        ORDER BY r.queued_at DESC LIMIT 1""", args).first()
    if not run or run.status != "completed":
        return
    route, listing = json.loads(run.result), json.loads(run.shortlist)
    candidates = listing["candidates"]
    categories = {c["category"] for c in route["claims"]}
    if not categories:
        categories = {k for k, pattern in WORDS.items() if re.search(pattern, run.body, re.I)}
    topic = {"price": "the unit price", "delivery": "the delivery", "payment": "the payment"}
    subject = " and ".join(topic[k] for k in topic if k in categories)
    detail = "Could you tell us what needs checking, such as the quantity delivered, the unit price or a payment?"
    if not candidates or listing.get("unknown") or len(candidates) > 1:
        if listing.get("unknown"):
            title = "Check the invoice number"
            intro = "We couldn’t match that reference. Could you double-check the full invoice number and send it to us?"
        elif candidates:
            title = "Which invoice should we check?"
            intro = "Could you confirm which invoice this concerns? If several are affected, please list the issue for each one."
        else:
            title = "Ask for the invoice number"
            intro = "Could you send the full invoice number" + (f" so we can check {subject}?" if subject else "?")
        return title, intro if subject else intro + " " + detail
    invoice = candidates[0]["handle"]
    if not route["claims"] or route["operation"] in ("clarify_link", "refer_to_clerk", "check_reply"):
        if categories == {"price"}:
            return "Confirm the agreed price", f"Which item on {invoice} should we check, and what unit price were you quoted?"
        if categories == {"delivery"}:
            return "Confirm the delivery", f"Which item on {invoice} was affected, and how many units did you receive?"
        if categories == {"payment"}:
            return "Confirm the transfer details", f"Could you share the transfer reference, payment date and amount for {invoice}?"
        return "Clarify the customer’s concern", f"We’d like to check {invoice} for you. " + detail
    if "payment" in categories and not route.get("inspection", {}).get("payment", {}).get("transfers"):
        return "Confirm the transfer details", f"Could you share the transfer reference, payment date and amount for {invoice}?"
    if any(c["handle"] != invoice or not route.get("inspection", {}).get(c["category"]) for c in route["claims"]):
        return "Confirm the affected items", f"Could you confirm which items or shipment on {invoice} we should check?"
