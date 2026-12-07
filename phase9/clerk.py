"""Scripted clerk operations in a disposable replay database, after blind capture."""
from desk.routing import mentioned
from desk.payment_scope import PAYMENT_ALIASES, confirms_payment, named_payment_references


def latest_findings(view):
    findings = {}
    for category in ("delivery", "price", "payment"):
        for finding in view[category+"_findings"]:
            findings[finding["issue"]] = finding
    return list(findings.values())


def checkpoint(view):
    return dict(state=view["state"], facts_revision=view["facts_revision"],
                issues=view["issues"], findings=latest_findings(view),
                receipts=[{k:v for k,v in row.items() if k!="preview"} for row in view["decisions"]],
                sends=[row["receipt"] for row in view["updates"]],
                closure=[h["details"] for h in view["history"] if h["kind"]=="complaint_closed"],
                final_blocker=view["final_blocker"])


def authorizes(event, command):
    """Only a complete affirmative operator command can authorize an effect."""
    return event["sender"] == "operator" and event["text"].strip() in (command, command + ".")


def authorizes_preview(event, proposal):
    body = proposal["preview"]
    if authorizes(event, f"Approve proposal {proposal['id']} version {proposal['version']} digest {proposal['digest']}"):
        return True
    if body.get("action") == "allocate":
        effect = body["effect"]
        return authorizes(event, f"Approve allocation of {effect['amount_sen']} sen from "
                                 f"{effect['transfer_id']} to {body['invoice']}")
    if body.get("kind") == "final":
        return authorizes(event, f"Send final update for {body['complaint']} to {body['recipient']}: {body['text']}")
    return False


def clerk_step(client, path, view, event, visible, categories, log, run):
    """Use a supplied reference category only for a recorded clerk correction."""
    def act(method, route, payload):
        response = client.request(method, route, json=payload)
        log.append(dict(route=route, method=method, status=response.status_code,
                        request=payload, result=response.json()))
        return response.json() if response.is_success else None

    def refresh():
        response = client.get(path)
        response.raise_for_status()
        return response.json()

    if not view["issues"]:
        pending = (run["result"] or {}).get("inspection", {}).get("pending_delivery_invoices")
        if pending is not None:
            log.append(dict(operation="await_scope", candidates=len(pending)))
            return view
        candidates = view["candidate_lines"]
        if run["shortlist"].get("excluded_invoices"):
            eligible = {c["handle"] for c in run["shortlist"]["candidates"]}
            candidates = [line for line in candidates if line["invoice"] in eligible]
        selected = [line for line in candidates if any(mentioned(line[k],event["text"])
                    for k in ("invoice","order","line","sku"))]
        if len(selected or candidates) != 1:
            log.append(dict(operation="await_scope", candidates=len(selected or candidates)))
            return view
        line, = selected or candidates
        # A replay can begin with an operator retry rather than a customer mail.
        message = next((m for m in view["messages"] if m["sender"]=="customer"),view["messages"][0])
        claims = []
        refs = {r["fields"].get("reference") for r in visible["records"].values()
                if r["adapter"]=="transfer" and r["fields"].get("invoice")==line["invoice"]}
        if "payment" in categories:
            finance = [r["fields"] for r in visible["records"].values() if r["adapter"] in ("transfer","remittance")]
            supplied, disputed = named_payment_references(finance, message["body"])
            # A scoped finance question must stay open even when one of the
            # candidates is imported. Bind the later verified reply itself.
            original = next(((r["result"] or {}).get("inspection", {}).get("payment", {})
                             for r in view["runs"] if r["message"] == message["id"] and r["status"] == "completed"), {})
            if len(supplied) > 1 and original.get("action") == "allocate" and original.get("transfer_id"):
                # Multiple aliases verified by inspection can identify one transfer.
                supplied = {original["transfer_id"]}
            awaiting = bool(disputed or len(supplied) > 1 or original.get("outcome") == "Reference needs clarification")
            origin_invoices = {c["invoice"] for c in view["candidate_lines"] if mentioned(c["invoice"], message["body"])}
            if (awaiting and categories == ["payment"] and event["sender"] == "customer"
                    and run["message"] != message["id"] and origin_invoices <= {line["invoice"]}
                    and (run["result"] or {}).get("inspection", {}).get("reply_category") == "payment"):
                reply = next(m for m in view["messages"] if m["id"] == run["message"])
                named, denied = named_payment_references(finance, reply["body"])
                local_refs = {r[k] for r in finance if r.get("invoice") == line["invoice"]
                              for k in PAYMENT_ALIASES if r.get(k)}
                if (len(named) == 1 and not denied and named <= local_refs
                        and confirms_payment(reply["body"], line["invoice"], named)):
                    message, supplied, awaiting = reply, named, False
            if awaiting:
                log.append(dict(operation="await_payment_reference", references=sorted(disputed or supplied)))
                if categories == ["payment"]:
                    return view
                refs = set()
            elif supplied:
                refs = supplied
        for category in categories:
            scope = (dict(reference=next(iter(refs)) if len(refs)==1 else None) if category=="payment"
                     else dict(line=line["line"], coverage="Whole line"))
            claims.append(dict(category=category, span=message["body"], invoice=line["invoice"], **scope))
        act("PUT", path+"/issues", dict(message=message["id"], expected_revision=view["facts_revision"],
                                        request_key=event["message_id"]+"-split", claims=claims))
        view = refresh()

    def approve(preview):
        action = "/proposals/"+preview["id"]+"/decisions"
        act("POST",action,dict(expected_revision=preview["preview"]["facts_revision"],
            version=preview["version"], digest=preview["digest"], decision="approve",
            request_key=event["message_id"]+"-"+preview["id"]))

    for finding in latest_findings(view):
        action = finding["action"]
        if not action or finding["state"]=="Resolved" or finding.get("request"):
            continue
        payload = dict(expected_revision=view["facts_revision"])
        if action=="reconcile":
            bundle = finding["bundle_basis"]
            payload.update(issues=[bundle["delivery"],bundle["price"]],line=finding["line"])
            endpoint = "/reconciliations"
        else:
            payload.update(issue=finding["issue"])
            endpoint = "/proposals"
        preview = act("POST",path+endpoint,payload)
        if preview and authorizes_preview(event, preview):
            approve(preview)
        view = refresh()
    if view["issues"] and not view["final_blocker"] and view["state"]=="Open":
        preview = act("POST",path+"/updates",dict(kind="final",expected_revision=view["facts_revision"]))
        if preview and authorizes_preview(event, preview):
            approve(preview)
            view = refresh()
    if view["state"]=="Ready to close" and authorizes(
        event, f"Close complaint {path.rsplit('/', 1)[-1]} at revision {view['facts_revision']}"
    ):
        act("POST",path+"/closure",dict(expected_revision=view["facts_revision"],outcome_reason=event["text"]))
    return refresh()
