# Invoice Resolution Assistant

**Should you stop sending payment reminders?** You’re the accounts receivable clerk at Fern Distribution. The invoice says **RM1,200**. The customer says they have paid in full.

> Only forty arrived, sales agreed RM20 and we paid RM800. Please check all three.

The assistant identifies the delivery, price and payment claims, checks the underlying records and proposes the next action. You decide what to approve and what to tell the customer.

[Try the demo](#try-the-demo) · [Evaluation](#evaluation)

![The guided dispute desk shows the outstanding balance, customer message and three claims](docs/desk.png)

## Try the demo

In a checkout of **this revision**, use Python 3.12 and Node.js 22 with npm. From the project root run

```sh
python start.py
```

Open **[the guided desk](http://127.0.0.1:8100)** when the server starts. On macOS or Linux use `python3.12` if needed. First launch downloads the dependencies into a private Python environment and the frontend folder. The launcher builds the interface and runs the API and worker together. No API key is required. You can also create a private Codespace from this revision and open forwarded port 8100.

1. Select **Delivery** to inspect the signed receipt. Compare the 40 boxes received with the 50 billed.
2. Select **Review claims**. Check the three matches, then choose **Confirm three claims**. No financial change occurs here.
3. Select **Choose reply**. Decide which warehouse report to test. Read the message and attached row before submitting it.

| Warehouse report | What to try next |
| --- | --- |
| **Ten boxes never shipped** | Review the sales agreement and both credits. Confirm billing’s reply, apply the rechecked payment and read the final customer update. |
| **All 50 boxes left the depot** | Request carrier evidence. Send an interim update and leave the dispute open. The **Saved example** lets you try settlement on a separate invoice. |

Use **Evidence** for original rows, **Messages** for correspondence and **Activity** for decisions and interpretation traces. The **Full workspace** allows manual edits, retries and imports. **Receipt practice** is a separate exercise.

Stop with Ctrl+C. Restart the same round to resume or run `python start.py --round 2` with an unused positive number for a fresh case. This is a single-operator demo with fictional records. Fixed rules interpret messages by default. Hosted interpretation is optional. Mail, billing and payments are simulated.

<details>
<summary>Host the demo for multiple visitors</summary>

Use the [Render configuration](render.yaml) to build the frontend and run `python -m phase10.public` as a single process behind HTTPS. No API key or persistent disk is needed. The health check is `/healthz`. Run `python -m phase10.verify_public` to check isolation and expiry.

Each browser gets a separate in-memory copy of the examples. Reload to resume, or use a new private browser session to start over. Use fictional data only. Each copy expires after 30 minutes of inactivity or when the service restarts. The public demo uses fixed rules and limits each visit to 250 write requests, with up to 40 active visits. The local launcher keeps its original single-operator storage.
</details>

<details>
<summary>How the credits and payment work</summary>

Development case D10 starts with 50 boxes billed at RM24, 40 signed for, a claimed RM20 price, and an RM800 transfer. The invoice opens at **RM1,200**. Each new record answers a different question. [D10 message and evidence sequence](phase0/development/threads/D10.json)

| Evidence or clerk action | What changes | Balance due |
| --- | --- | ---: |
| Receiving signs for 40 boxes | Ten boxes need an explanation. A dispatch record alone leaves delivery unverified. | RM1,200 |
| Warehouse confirms ten permanently unshipped. Sales supplies accepted RM20 terms. | Shortage credit is 10 × RM24 = RM240. Price credit applies to the 40 retained boxes, 40 × RM4 = RM160. | RM1,200 |
| Clerk approves both components | Billing receives one staged remedy for RM400. | RM1,200 |
| Billing confirms the exact approved components | Both credits post together. The worker rechecks the transfer against the revised balance. | RM800 |
| Clerk approves the fresh RM800 allocation | The local ledger records one allocation and reminders stop. The clerk can send the itemized final update, then close the complaint. | RM0 |

If the warehouse confirms only that all 50 left the depot, the delivery investigator owns the missing proof. The clerk can request a carrier signature or exception report and send an interim update. The complaint stays open. A later substantive dispute can also reopen a closed case while preserving earlier receipts. [Open transit example](phase0/development/threads/D12.json) · [Closure and reopening checks](tests/test_communication.py)

</details>

## Explore the implementation

| Start here | What it contains |
| --- | --- |
| [Dashboard](frontend/dashboard.tsx) and [guided steps](frontend/guide.ts) | The case view, source links, and rules for offering a next action |
| [Application](desk/) and [domain logic](desk/domain/) | Interpretation, investigation, financial controls and communications |
| [Demo runner](phase10/release.py) and [development cases](phase0/development/) | Launch, isolated rounds and fictional records |
| [Evaluation](phase9/evidence-06003c0/README.md) | Paired results, limitations and supporting traces |
| [Technical documents](docs/) | Requirements, architecture and design |

<details>
<summary>Developer setup, receipt practice and independent imports</summary>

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

To try your own synthetic CSV, choose **Import an independent export**, select its registered adapter, and upload the header and released rows for the current account. Development CSVs contain rows for several accounts. For a reply attachment, the synthetic sender must also match the adapter's producer (for example, **receiving** for a signed receipt). A rejected attachment stays visible beside the message with its reason. [Development exports](phase0/development/exports/) · [Adapter contracts](desk/adapters.py)

</details>

### Optional access controls

The guided service binds to loopback. For a shared session, keep it on loopback behind an authenticated HTTPS proxy. Set `DESK_DEMO_PASSWORD_FILE` to a private file outside Git with a generated password of at least 16 characters. The username is `operator`. Verify unauthenticated requests return HTTP 401 before allowing access. Use `DESK_DEMO_STORAGE` for a separate directory of numbered rounds. Keep forwarded ports private in Codespaces.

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

For the guided demo with Chrome installed, build the frontend, set `DESK_BROWSER=chrome` and run `python -m phase10.verify` with the dependencies installed. It uses disposable rounds.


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

- [Product requirements](docs/Invoice_Resolution_PRD_v2.md) and [software requirements](docs/Invoice_Resolution_SRS_v2.md) describe the intended clerk workflow and evidence policies.
- [Architecture](docs/Invoice_Resolution_SAD_v2.md) and [software design](docs/Invoice_Resolution_SDD_v2.md) cover components, data, and decisions.
