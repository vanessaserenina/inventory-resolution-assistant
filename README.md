# Invoice Resolution Assistant

“Only forty arrived, sales agreed RM20 and we paid RM800.” One customer message raises three questions for an accounts receivable clerk. The Invoice Resolution Assistant brings the signed receipts, sales terms, and bank records into one case. The clerk can trace each finding to its source row, approve a supported correction, or tell the customer who is investigating an open question.

This is a local prototype for one fictional distributor. It uses English-language messages, structured CSV exports, whole boxes, and Malaysian ringgit (MYR) stored as integer sen. Mail, financial postings, and customer communications are simulated. The default interpreter runs locally without an API key.

[Run the local desk](#run-the-local-desk) · [Try a complaint](#try-a-complaint) · [See the evaluation](#evaluation) · [Open the competition demo guide](https://github.com/vanessaserenina/inventory-resolution-assistant/blob/a0475df8178e0b45fd1a8a09491e4cb1d73f6034/phase10/README.md)

## Run the local desk

Use Python 3.12, Node.js 22, and npm. If you need a checkout, clone the repository first.

```sh
git clone https://github.com/vanessaserenina/inventory-resolution-assistant.git
cd inventory-resolution-assistant
```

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

**Presenting the competition demo.** The `dev/phase-10-competition-release` branch packages a separate judging desk, a private GitHub Codespaces option, and a guided choice between two warehouse replies. Use its operator guide for setup on port 8100, persistent judging rounds, and the D11 checkpoint. [Judging guide](https://github.com/vanessaserenina/inventory-resolution-assistant/blob/a0475df8178e0b45fd1a8a09491e4cb1d73f6034/phase10/README.md) · [Presentation slides (PDF)](https://github.com/vanessaserenina/inventory-resolution-assistant/blob/a0475df8178e0b45fd1a8a09491e4cb1d73f6034/phase10/judging-slides.pdf)

## Try a complaint

1. **Inspect the first signature.** In D01, open `receipt-D01-signed@1`. The original receiving row records 40 signed boxes against 50 billed. The other ten are still unverified.
2. **Add the second signature.** Close the source. In **Intake**, choose **Load D01 receiving reply**, then **Submit reply**. The signed total reaches 50. Load and submit the same sample again. The desk returns the original intake receipt and counts the signature once.
3. **Split a new complaint.** Under **Intake → Operation**, choose **Open a complaint for this account**. Enter “Only forty arrived, sales agreed RM20 and we paid RM800. Please check all three. Invoice INV-D01.” Click **Open complaint** and wait for the worker. Under **Issue review**, inspect the three proposed claims and their exact words.
4. **Confirm what each claim covers.** Select line `PO-D01-1` for delivery and price. Choose `LOAD-D01` for delivery and **Whole line** for price. Leave the invoice-wide payment reference blank and click **Confirm issue split**. Payment stays provisional until the transfer is identified. Expand **Interpretation trace** to see which invoices the worker considered.

To try your own synthetic CSV, choose **Import an independent export**, select its registered adapter, and upload the header and released rows for the current account. Development CSVs contain rows for several accounts. For a reply attachment, the synthetic sender must also match the adapter's producer (for example, **receiving** for a signed receipt). A rejected attachment stays visible beside the message with its reason. [Development exports](phase0/development/exports/) · [Adapter contracts](desk/adapters.py)

## How a compound complaint settles

Development case D10 starts with 50 boxes billed at RM24, 40 signed for, a claimed RM20 price, and an RM800 transfer. The invoice opens at **RM1,200**. Each new record answers a different question. [D10 message and evidence sequence](phase0/development/threads/D10.json)

| Evidence or clerk action | What changes | Balance due |
| --- | --- | ---: |
| Receiving signs for 40 boxes | Ten boxes need an explanation. A dispatch record alone leaves delivery unverified. | RM1,200 |
| Warehouse confirms ten permanently unshipped. Sales supplies accepted RM20 terms. | Shortage credit is 10 × RM24 = RM240. Price credit applies to the 40 retained boxes, 40 × RM4 = RM160. | RM1,200 |
| Clerk approves both components | Billing receives one staged remedy for RM400. | RM1,200 |
| Billing confirms the exact approved components | Both credits post together. The worker rechecks the transfer against the revised balance. | RM800 |
| Clerk approves the fresh RM800 allocation | The local ledger records one allocation and reminders stop. The clerk can send the itemized final update, then close the complaint. | RM0 |

If the warehouse confirms only that all 50 left the depot, the delivery investigator owns the missing proof. The clerk can request a carrier signature or exception report and send an interim update. The complaint stays open. A later substantive dispute can also reopen a closed case while preserving earlier receipts. [Open transit example](phase0/development/threads/D12.json) · [Closure and reopening checks](tests/test_communication.py)

## Architecture and integration

The React/TypeScript desk calls FastAPI on the same origin. SQLite holds the complaint thread, versioned source rows, worker jobs, decisions, and local ledger. One Python worker interprets messages and rechecks affected issues as new evidence arrives. Alembic manages the schema.

| Component | Responsibility |
| --- | --- |
| [Intake](desk/intake.py) and [adapter registry](desk/adapters.py) | Validate CSVs against 17 contracts and the clerk's account. Keep original rows, immutable versions, and import receipts. A conflicting reuse of a source version goes to quarantine. |
| [Routing](desk/routing.py) and [worker runs](desk/runs.py) | Shortlist up to five same-account invoices, propose exact claim spans, and retain each attempt. The clerk can correct scope or retry an interrupted interpretation. |
| [Domain rules](desk/domain/), [proposals](desk/proposals.py), and [rechecks](desk/rechecks.py) | Use signed receiving events, accepted terms, and finance records to calculate remedies. Check the evidence revision at approval and return the original receipt on an exact replay. |
| [Communication](desk/communication.py) and [clerk interface](frontend/) | Preview and approve interim or final updates, record the closure decision, and keep the earlier correspondence when a complaint reopens. |

**Optional hosted interpretation.** The fixed interpreter is the default. To use the hosted router, set `DESK_ROUTER=openai` for the API and worker, and supply `OPENAI_API_KEY` in the worker's environment. Run `python -m desk.routing` there for a one-message provider check. The configured model is `gpt-5.4-mini-2026-03-17`. Both interpreters use the same evidence rules and clerk approvals. `DESK_WINDOW_DAYS` sets the candidate search window in both processes (default 90 days). An exact invoice reference can match outside the window.

**Using the API.** Open the desk to obtain its eight-hour demo session, or call `POST /session` and retain the cookie. Submit a message through `POST /inbox/events` or a CSV through `POST /imports`. Read the case with `GET /cases/{case_id}` and inspect a cited row with `GET /cases/{case_id}/sources/{ref}`. The local API reference includes payloads for issue edits, reconciliation, proposal decisions, updates, and closure. Anyone with access to the local service can open the demo clerk session. [Interactive API reference](http://127.0.0.1:8000/docs)

## Evaluation

The archived paired comparison at revision `06003c0` used 24 previously exposed synthetic threads, eight each for delivery, pricing, and payment. It graded the first visible decision and the decision after a reply. [Paired evaluation report and traces](phase9/evidence-06003c0/README.md)

| Measured outcome | Fixed router | Hosted router |
| --- | ---: | ---: |
| Correct first decision with required evidence | 24/24 | 24/24 |
| First outcome visible within 30 seconds | 24/24 | 24/24 |
| Both decisions correct | 5/24 | 11/24 |
| Threads with an avoidable referral or follow-up | 19/24 | 12/24 |

All scored complaints ended open. The 48 scored hosted calls cost an estimated US$0.04227 at the evaluation rates. Cost per completed complaint is undefined. Human handling time and distributor setup effort still need field observation. The separate adapter simulation recorded 255 validation trials across 17 contracts. [Simulation and limitations](phase9/simulation/README.md)

## Verification

Run these commands from the repository root with the Python environment active. They check fixture integrity, show the evidence available at D10's first message, recompute the archived comparison without provider calls, and run the regression suite.

```powershell
python -B phase0/verify.py
python -B phase0/replay.py development D10 1
python -m phase9.compare phase9/evidence-06003c0
python -m pytest tests -q
```

Use the 12 development threads to build or debug. Keep the 24-thread frozen benchmark intact and its evaluator key out of application inputs. [Fixture and replay policy](phase0/README.md) · [Evaluation methods](phase9/README.md)

For the browser scenarios, build the frontend first and install Google Chrome. Then run the following in PowerShell. The pytest harness starts a disposable desk and worker and runs Playwright against them.

```powershell
$env:DESK_BROWSER='chrome'
$env:DESK_E2E='1'
$env:DESK_ROUTER='fixed'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest tests/test_foundation.py::test_restart_and_scope -q -s
```

Playwright's bundled Chromium also works. From `frontend/`, run `npx playwright install chromium`, leave `DESK_BROWSER` unset, and run the same pytest command from the repository root.

## Project documents

- [Product requirements](Invoice_Resolution_PRD_v2.md) and [software requirements](Invoice_Resolution_SRS_v2.md) describe the intended clerk workflow and evidence policies.
- [Architecture](Invoice_Resolution_SAD_v2.md) and [software design](Invoice_Resolution_SDD_v2.md) cover components, data, and decisions.
- [Development phases and handoffs](development_phase.md) record implementation milestones, verification results, and outstanding work.
