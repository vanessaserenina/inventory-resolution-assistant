# Developer Guide

[Return to the overview](../README.md) · [Open the live demo](https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/)

Use Python 3.12 and Node.js 22 with npm. For the guided case on port 8100, follow the [quick start](../README.md#quick-start). The steps below run the API and worker separately for development.

## GitHub Codespaces

[Open the hosted app](https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/) to try Fern immediately. A new codespace installs dependencies and builds the interface. Without a key, the workspace stays idle.

To run your own AI inbox, add `OPENAI_API_KEY` as a private Codespaces secret for this repository and restart the codespace. Open **Ports → 8100** and keep the port private. Model calls use your account. Cases live in `.demo/agent-rounds` and startup messages appear in `.demo/demo-service.log`.

## Developer setup

The standard clerk service on port 8000 opens receipt practice without the guided round. Use this for development and regression tests.

From the repository root in PowerShell, install the dependencies, build the clerk interface, and prepare the demo database.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
python -m desk.manage migrate
python -m desk.manage seed
```

On macOS or Linux, create the environment with `python3.12 -m venv .venv`, activate it with `source .venv/bin/activate`, and use `npm` in place of `npm.cmd`.

Start the API in the activated terminal.

```powershell
python -m uvicorn desk.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open a second terminal in the repository root, activate the same environment, and start one worker.

```powershell
python -m desk.worker
```

Open the desk. A fresh demo shows **Case D01**, the demo AR clerk for account `AC-D01`, and a finding of **40 boxes supported by signed receipts**. The API serves the built React interface. For frontend development, run `npm.cmd --prefix frontend run dev` and open the URL printed by Vite. Its proxy uses the API on port 8000. [Local clerk desk](http://127.0.0.1:8000)

**Returning to a case.** Stop both processes with Ctrl+C. Restart them to resume from `.demo/desk.sqlite3`. To start over, stop both and run `python -m desk.manage reset` before restarting. Reset erases the default demo's case history and sessions. For a separate workspace, set `DESK_DB` to the same new SQLite path in both terminals before migration, seeding, and startup.

### Receipt practice

1. **Inspect the first signature.** In D01, open `receipt-D01-signed@1`. The original receiving row records 40 signed boxes against 50 billed. The other ten are still unverified.
2. **Add the second signature.** Close the source. In **Intake**, choose **Load D01 receiving reply**, then **Submit reply**. The signed total reaches 50. Load and submit the same sample again. The desk returns the original intake receipt and counts the signature once.

To investigate your own message, choose **Open a complaint for this account**. Check the customer, invoice and available records. After the worker proposes a split, review the exact claims and their scope. A missing transfer reference leaves payment provisional. The receipt exercise uses a different invoice from the guided dispute.

To try your own synthetic CSV, choose **Import an independent export**, select its registered adapter, and upload the header and released rows for the current account. Development CSVs contain rows for several accounts. For a reply attachment, the synthetic sender must also match the adapter's producer (for example, **receiving** for a signed receipt). A rejected attachment stays visible beside the message with its reason. [Development exports](../phase0/development/exports/) · [Adapter contracts](../desk/adapters.py)

## Local API

Open the desk to obtain its eight-hour demo session, or call `POST /session` and retain the cookie. Submit a message through `POST /inbox/events` or a CSV through `POST /imports`. Read the case with `GET /cases/{case_id}` and inspect a cited row with `GET /cases/{case_id}/sources/{ref}`. The local API reference includes payloads for issue edits, reconciliation, proposal decisions, updates, and closure. Anyone with access to the local service can open the demo clerk session. [Interactive API reference](http://127.0.0.1:8000/docs)

## Interpretation

The agent waits up to 35 seconds for the model to respond. Each analysis has a 45-second total limit, including validation. The server makes one attempt. If it times out, the message stays in its case. **Retry analysis** makes a new call using the same message. A retry counts towards the visit and daily limits on the hosted app.

Customer messages use low reasoning effort. Warehouse, sales and billing replies use the same model and tools with reasoning effort set to `none` so the 900-token output allowance is available for the tool call. The server still validates the response and the evidence. An incomplete response cannot authorize an action.

`python start.py` opens the AI inbox with `OPENAI_API_KEY` set privately on the server. The model is `gpt-5.4-mini-2026-03-17`. Local AI rounds live in `.demo/agent-rounds`. Use `python start.py --offline` for keyless practice in `.demo/rounds`. Keep the storage locations separate when overriding `DESK_DEMO_STORAGE`.

The separate development processes above default to offline interpretation. For AI routing, set `DESK_ROUTER=openai` in both processes and supply `OPENAI_API_KEY` in the worker environment. Run `python -m desk.routing` there for a one-message provider check. Local calls are billable and uncapped. Both interpreters use the same evidence rules and clerk approvals. `DESK_WINDOW_DAYS` sets the candidate search window in both processes (default 90 days). An exact invoice reference can match outside the window.

## Flexible investigations

A visitor can type a complaint or edit any card. The example focus and the original card's resume ID have no authority over evidence. Each new custom submission uses a random ID retained on retry. **Messages** accepts a follow-up in the current case. For a correction, include the correct reference and disputed details. Review or edit the resulting scope before continuing.

The guided agent receives the original text, numbered clauses and scoped invoice candidates. An explicit unknown invoice forces clarification. A date alone cannot identify a catalogue invoice. A recognised order, line or bank identifier can support a candidate. The model selects a read-only inspection, issue proposal, clarification, referral or reply check. Only original spans and valid handles survive server validation. Single and combined claims share **Review claims**. An invoice with no linked transfer can be confirmed for investigation with an empty reference. The clerk can inspect the invoice, then check with finance. **Review matches** displays unresolved cases without a direct confirmation action. **Edit matches** opens the original scope editor. The agent's interpretation of staff correspondence never adds a customer claim or posts funds on its own.

### Records and decisions

- [Starting data](../phase10/invoices.csv) supplies the bill, dispatch, signed receipt and any transfer with remittance. The active session contains only these starting fields and example wording. The QA examples D01 and D11 remain separate.
- [Department records](../phase10/departments.csv) contain independent sales rates in sen and final warehouse status. A blank sales rate means terms are unavailable. A short dispatch with a final shortage uses the difference between the matched bill and signed units. The offline transit exercise uses a corrected full dispatch and leaves proof of receipt outstanding.
- [Reply simulation](../phase10/simulation.py) checks the current case, account, issue, requested record, target and line. The current finding opens a simulated lookup. The clerk can also approve an explicit request from **Review findings**. A missing payment can return a zero-result finance search. The bank reference and remittance still need verification. The public service accepts customer text and reviewed server-generated department records. Use the separate private desk for arbitrary CSV intake.
- A preview adds no evidence. Adding it checks the revision and digest and recreates the export on the server. The normal adapters, provenance, issue refresh and recheck queue apply. Only a staged credit belonging to that case can produce a billing receipt. It mirrors the approved component IDs, quantities, coverage and integer amounts. Repeated complaints share actual invoice postings within a visit and retain separate messages.
- The clerk approves a single credit or a reconciliation. A shortage receives the original rate and the price difference applies to retained units only. A standalone price claim with incomplete receipt coverage waits for review. Related unresolved claims delay payment. A confirmed, supported partial transfer can be applied in the guided desk, leaving reminders active on the remaining balance. Review disputed amounts and references with finance. A settled payment enquiry can close with a positive invoice balance. Closure requires all linked issues resolved and a clerk-approved final reply.
- Use one invoice per investigation. Competing references require clerk selection, and missing evidence can leave a case open. The simulation covers whole units and flat-net MYR prices. Sales commitments, carrier evidence and bank entries cannot be created from a customer's assertions. To extend the catalogue add consistent rows to both CSVs, use distinct INV-D identifiers, check the order date and quantity band, extend the test variants and start a new round.

### Verification and release

Run the existing checks below and run `python -m pytest phase10/verify_flexible.py -q` in its own process. It uses controlled tool decisions for 60 catalogue cases, ten exact messages and financial, isolation and retry checks. These tests validate what happens after interpretation. They do not measure model accuracy.

For a billable rehearsal start a disposable local instance with `python -m phase10.public` and a private server key. In a separate shell set `FERN_LIVE=1` and `DESK_BROWSER=chrome`. Run `node frontend/flexible-live.mjs http://127.0.0.1:8200 1 0`. Each ID opens a fresh session. IDs 0, 1 and 2 exercise complete resolutions. IDs 3 to 9 check intake. The additional scenarios are `price`, `partial`, `missing` and `delivery`. Keep automated matrices off the public quota.

The existing Northflank service is **Default / fern-invoice-desk**. At preflight, CI was off and CD was on. Pushing alone did not trigger a build. After reviewing and merging a green PR, fast-forward **dev/public-demo** to the tested tree. Verify the branch SHA, then build that commit in the existing service. A successful branch build deploys automatically. Check the running commit, instance readiness, original public port, root and health endpoint, logs and a fresh rehearsal. Leave Render and all service settings unchanged.

Before releasing, note the currently deployed build. The pre-change build was **small-dolls-7270** at `439e3a32450ee342ac12025039dc36ae3d3d42ff`. If a critical regression occurs, restore that successful build on the same service. If the build is unavailable, rebuild that commit on the deployment branch using the existing workflow. Verify the running commit, readiness, health and walkthrough after recovery. Never rewrite branch history. A replacement clears active visits.

## Hosting

### Public demo

Northflank builds the [Dockerfile](../Dockerfile) from the repository root on `dev/public-demo`. Run one instance with public HTTPS routed to HTTP port `8200`. Set `OPENAI_API_KEY` as a runtime secret before deployment. Allow time for the initial data import when configuring the readiness check. Keep the value out of Git, frontend variables and build logs. Startup fails without a key. The health check at `/healthz` makes no model calls.

The [public launcher](../phase10/public.py) gives each browser a separate in-memory database. It supports up to 40 active visits and limits each visit to 250 write requests.

The public agent accepts up to 10 calls per visit and 100 per UTC day per process. Failed attempts count. The provider client makes no automatic retries. A new browser session starts a separate visit. Restarts reset both counters and clear all visits. These in-memory limits cannot guarantee a monthly spending ceiling. Keep a single process running. Each visit expires after 30 minutes of inactivity. The [Render backup](../render.yaml) can take a minute or more to wake up. Each host has separate cases and usage counters. A case opened on one host cannot be resumed on the other.

Use fictional data only. Submitting a message, a sample reply or a retry can send text and invoice candidates to OpenAI. The agent selects one structured tool call per interpretation. The server validates the result and retains the evidence and approval checks. An unavailable model or exhausted allowance produces a visible failed run without switching interpreters.

### Local access controls

The guided service binds to loopback. For a shared session, keep it on loopback behind an authenticated HTTPS proxy. Set `DESK_DEMO_PASSWORD_FILE` to a private file outside Git with a generated password of at least 16 characters. The username is `operator`. Verify unauthenticated requests return HTTP 401 before allowing access. Use `DESK_DEMO_STORAGE` for a separate directory of numbered rounds. Keep forwarded ports private in Codespaces.

## Verification

For the guided demo with Chrome installed, build the frontend, set `DESK_BROWSER=chrome` and run `python -m phase10.verify` with the dependencies installed. It uses disposable rounds for both private scenarios, restart recovery and a separate walkthrough of the public interface with an offline test provider.

Run these commands from the repository root with the Python environment active. They check fixture integrity, show the evidence available at D10's first message, recompute the archived comparison without provider calls, and run the regression suite.

```powershell
python -B phase0/verify.py
python -B phase0/replay.py development D10 1
python -m phase9.compare phase9/evidence-06003c0
python -m pytest tests -q
```

Use the 12 development threads to build or debug. Keep the 24-thread frozen benchmark intact and its evaluator key out of application inputs. [Fixture and replay policy](../phase0/README.md) · [Evaluation methods](../phase9/README.md)

For the browser scenarios, build the frontend first and install Google Chrome. Then run the following in PowerShell. The pytest harness starts a disposable desk and worker and runs Playwright against them.

```powershell
$env:DESK_BROWSER='chrome'
$env:DESK_E2E='1'
$env:DESK_ROUTER='fixed'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest tests/test_foundation.py::test_restart_and_scope -q -s
```

Playwright's bundled Chromium also works. From `frontend/`, run `npx playwright install chromium`, leave `DESK_BROWSER` unset, and run the same pytest command from the repository root.

Run the public session checks separately with `python -m phase10.verify_public`. A simulated provider tests all ten [starting invoices](../phase10/invoices.csv), edited drafts, missing credentials, errors, concurrent limits, UTC rollover, browser isolation, reloads, capacity and expiry without making billable calls.

For existing local installations, start a fresh round to load the catalogue. Each new round imports invoices, dispatches, receipts and available payment records through the ordinary CSV adapters. The public service copies a fresh template into each visit.

In guided mode, `PATCH /cases/{case_id}/updates` accepts the current draft version, digest, expected revision and edited text. It returns a new preview for approval and invalidates older versions. Approval rechecks the underlying facts and records the exact text. The clerk is responsible for the accuracy of edits.
