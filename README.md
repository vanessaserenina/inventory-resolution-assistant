# Invoice Resolution Assistant

**Turn an invoice complaint into reviewable claims backed by source records.**

[Start the local demo](#phase-3-local-demo) · [Try a claim split](#review-a-proposed-issue-split) · [Run verification](#verification)

## Workflow

```mermaid
flowchart LR
    A["Clerk opens a complaint"] --> B["Worker finds candidate invoices"]
    B --> C["Clerk reviews proposed issues"]
    C --> D["Confirm categories and line coverage"]
    D --> E["Inspect the evidence and review record"]
```

## Example walkthrough

Open the seeded **D01** case and check the signed **40-box** finding. Load and submit the D01 receiving reply to see the cumulative signed total reach **50**. Submit the same reply again to see the original receipt returned. The later walkthrough shows how to review a message that combines delivery, price, and payment claims.

## Phase 3 local demo

Run from the repository root with Python 3.12 and Node 22. These PowerShell commands install the dependencies and build the clerk view.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
python -m desk.manage migrate
python -m desk.manage seed
```

Start one API process and one worker in separate activated terminals from the repository root.

```powershell
python -m uvicorn desk.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

```powershell
python -m desk.worker
```

Open [the local clerk desk](http://127.0.0.1:8000). The API serves the built browser bundle from the same origin. For frontend development, `npm.cmd --prefix frontend run dev` proxies the desk API to port 8000.

The local demo issues an eight-hour opaque session for the designated AR clerk in Fern Distribution, account AC-D01. Anyone with local access can open that demo session. Fixtures D01 and D03 use the first message and its three released source versions. The second account exercises access boundaries. Each case starts with a seeded delivery issue. The worker routes new messages with the fixed keyword interpreter by default. Seeding reads only development exports.

Both processes use `.demo/desk.sqlite3`. Repeated migrations and seeds preserve the existing checkpoint. To rebuild the isolated demo, stop both processes and run `python -m desk.manage reset`, then restart them. Reset rebuilds the demo schema and invalidates its sessions. For testing, set `DESK_DB` to a separate SQLite path for both processes. Reset refuses overrides.

## Work a development complaint

Open D01 and inspect the signed 40-box finding. The original CSV row shows the receiving event, shipment and source version. In **Intake**, choose **Load D01 receiving reply**, then **Submit reply**. The second signature contributes ten boxes. The thread records both messages and the signed total becomes 50. Repeating the fixture reply returns its original receipt.

To import a file independently, choose **Import an independent export**, select its registered adapter and upload the CSV. Use only the released rows from the development checkpoint for the current account. The original suite CSVs include several accounts. For a reply, the selected synthetic sender must also match the adapter's producer. A rejected attachment and its reason stay beside the message. A pending row offers compatible same-account line choices.

The API schema is available at `/docs` on the local server.

## Review a proposed issue split

In **Intake**, choose **Open a complaint for this account**. Try the D10 wording with the seeded invoice reference: “Only forty arrived, sales agreed RM20 and we paid RM800. Please check all three. Invoice INV-D01.” The worker records its shortlist before interpreting the message. **Issue review** shows the proposed categories and exact spans. Select the line and coverage for delivery and price. Payment applies to the invoice. A missing or ambiguous payment reference keeps that claim provisional. Confirm the split, then select any message to inspect or correct its claims.

The account comes from the clerk's demo session. The shortlist includes up to five invoices in a 90-day window around the envelope's optional ISO `message_date` or receipt date. An exact invoice reference can fall outside the window. Set `DESK_WINDOW_DAYS` consistently on both processes to change it. Use the account search to select a candidate outside the shortlist. **Interpretation trace** shows each attempt, snapshot revision, shortlist, outcome and available model metadata. An interrupted, invalid or stale attempt leaves manual editing and explicit retry available.

For hosted interpretation, make `OPENAI_API_KEY` available in the worker's server environment. Run `python -m desk.routing` there to smoke-test the configured model on one synthetic message. The smoke command prints the returned model, token counts and route. Set `DESK_ROUTER=openai` for the API and worker before starting them. The pinned SDK sends one Responses request using `gpt-5.4-mini-2026-03-17`, low reasoning effort, strict function arguments, a 900-token output cap, a 12-second provider timeout, zero SDK retries and `store=false`. The local fixed variant uses the same queue, candidate selection, issue editor and evidence checks.

| Operation | Request and receipt |
|---|---|
| `POST /imports` | Send JSON with `adapter`, `filename`, the CSV string in `content`, and optionally `case_id`. The receipt reports accepted rows and new immutable versions. Invalid CSV returns 422. A source/version collision returns 409 and a quarantine receipt. |
| `POST /inbox/events` | Send `message_id`, `sender`, `text`, optional `thread_ref`, `request_ref`, `mailbox` (default `demo`) and an optional array of exports in `attachments`. A new conversation receives a case ID. Open `/?case=<case_id>` to view it. Retry with the same envelope to recover the initial receipt. |
| `POST /cases/{id}/links` | Send the case's `expected_revision`, `invoice`, `line` and optional `source_ref`. Stale choices return 409. |
| `PUT /cases/{id}/issues` | Submit the internal `message` ID, current `expected_revision`, unique `request_key` and the complete `claims` list for that message. Each claim has a category, exact span, optional invoice, line, coverage and payment reference. Exact replay returns the original receipt. A protected removal returns 409 and records a review event. |
| `POST /cases/{id}/runs` | Submit the internal `message` ID and `expected_revision`. The 202 receipt identifies the queued attempt. An already active attempt for the message is returned on repeat. |
| `GET /cases/{id}/sources/{ref}` | Inspect the exact version, original header and row, registered role, importer, receipt time and parsed fields through a case evidence link. Phase 1 seed rows identify their checkpoint importer. Their historical receipt time was never recorded. |

Development fixtures supply the field names for the common adapters. The additional replacement, amendment, ledger and completion contracts are defined in [the adapter registry](desk/adapters.py). Intake stores these records as evidence. The local ledger receives no financial postings from this workflow.

## Verification

```powershell
python -m pytest tests -q
python -B phase0/verify.py
```

Pytest uses temporary databases. It restarts the API and worker, checks scope and storage constraints, and exercises intake over HTTP from an empty source store. The Phase 2 tests cover rollback, event deduplication, quarantine, attachment outcomes, concurrent mailbox replay, confirmed mappings and historical source inspection.

For the browser check, build the frontend first. With Google Chrome installed, run the following in the activated terminal. The test starts its own isolated server.

```powershell
$env:DESK_BROWSER='chrome'
$env:DESK_E2E='1'
$env:DESK_ROUTER='fixed'
python -m pytest tests -q -s
```

Alternatively install Playwright Chromium from the frontend directory with `npx playwright install chromium` and omit `DESK_BROWSER`. To run Playwright alone, point `DESK_URL` at a freshly seeded disposable demo and run `npm.cmd --prefix frontend test`. The browser checks submit replies, import records and confirm a line.
