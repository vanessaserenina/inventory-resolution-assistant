# Competition judging guide

[English presentation slides](judging-slides.pdf) · [Start a private judging desk in GitHub Codespaces](https://codespaces.new/vanessaserenina/inventory-resolution-assistant/tree/dev/phase-10-competition-release)

## Open the desk

For the shared demonstration, use the HTTPS address and judge login supplied privately by the presenter. That desk serves one operator at a time. Use fictional data. A Cloudflare Quick Tunnel lasts while the presenter's computer and tunnel are running. Use the Codespaces link for an independent workspace on another computer.

In Codespaces, sign in to GitHub, choose **Create codespace**, and wait for the frontend build. Open **Ports → Judging desk (8100) → Open in Browser**. Keep the port private. GitHub applies the account's Codespaces quota. The checkout contains the app, development exports and operator instructions. The workspace persists across stops until the codespace is deleted. [GitHub port forwarding](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace)

For a local run, check out the Phase 10 branch or the exact release revision in the handoff. From the repository root, with Python 3.12 and Node 22, run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
python -m phase10.release --round 1
```

Open [the local judging desk](http://127.0.0.1:8100) in a new browser profile. On Linux, activate with `source .venv/bin/activate` and use `npm`. The page shows **Synthetic judging workspace** and the active interpreter. FastAPI serves the compiled React app and API at one origin. One worker shares the persistent SQLite database. The default fixed interpreter runs offline. For hosted interpretation, set `DESK_ROUTER=openai` and supply `OPENAI_API_KEY` through the server environment before starting. The application pins `gpt-5.4-mini-2026-03-17`. The browser receives only the interpreter mode and case results.

**Restart or reset.** Stop the service with Ctrl+C. Start the same round to recover the existing case, source versions and receipts. Start an unused number, e.g. `python -m phase10.release --round 2`, for a clean desk. Previous rounds remain available. For the Codespaces background service, run `ps -ef | grep '[p]ython -m phase10.release'`, then `kill -TERM <service-PID>` before restarting from the terminal. Judging data lives under `.demo/judging`; `DESK_JUDGE_STORAGE` can point to a persistent volume. Each round includes an independent D11 checkpoint assembled by replaying synthetic intake and confirming scope. It starts before any financial approval.

**Shared HTTPS access.** Keep the origin bound to loopback. Point `DESK_JUDGE_PASSWORD_FILE` to a private file containing a generated password of at least 16 characters, outside Git. Start the service, verify anonymous requests receive HTTP 401, then route the HTTPS host to its port. On the rehearsal computer the authenticated username is `judge`. In a Codespace, the private forwarded port already requires GitHub access. Publish only the release guide and slides to the repository. Give shared-desk credentials directly to judges.

## Run the live complaint

1. Click **Open or resume compound complaint**. In **Original thread**, read the D10 customer message. The invoice bills 50 boxes at RM24. Open **receipt-D10-signed@1** in **Source versions**. Inspect the receiving event, unit and signed quantity of 40. The judging imports map each fixture to the clerk's synthetic account, AC-D01. Close the source.
2. In **Issue review**, wait for interpretation. Confirm delivery and price against **INV-D10**, line **PO-D10-1**, coverage **Whole line**. For payment choose **INV-D10** and enter **BANK-D10-wire**, visible in the remittance and transfer records. Click **Confirm issue split**. If the model refers the message, use **Add claim** and copy the appropriate exact words from the opening message. **Interpretation trace** preserves the attempted route and error.
3. Ask the judge to choose a warehouse reply. In **Intake**, each sample fills the original message and CSV. Review both, click **Submit reply**, and wait for **Attachment accepted**.
   - **Warehouse confirms dispatch only.** The corrected dispatch records 50 leaving the depot. Receiving still supports 40. Under **Delivery investigation**, preview and approve the request for carrier proof or an exception report. Wait for **Outstanding request**. Preview and approve the interim customer update. The delivery investigator owns the ten unverified boxes. Final update and closure remain unavailable. Open the warehouse message's **Interpretation trace** and compare its shortlist and route with the dispatch and receiving rows. Leave this complaint open.
   - **Warehouse confirms shortage.** The final fulfillment export establishes ten unshipped boxes. Load and submit **Load accepted sales terms**. The agreement covers the 40 retained boxes at RM20. Continue on D10.
4. If the judge chose dispatch only, say **“I am leaving the unresolved complaint open and switching to the saved D11 confirmed-shortage checkpoint.”** Click **Open confirmed-shortage checkpoint**. Its invoice, bank reference and source IDs use D11. It already has the accepted sales terms and final warehouse reply.
5. In **Delivery investigation**, choose **Preview reconciliation**. Check RM240 for ten unshipped boxes and RM160 for forty retained boxes. Approve once. Wait for **Awaiting completion**, then load and submit **Load billing completion** in Intake. The billing row cites the actual staged remedy and both components.
6. Wait for the payment recheck and an invoice balance of **RM800**. Preview and approve allocation of the matched transfer. Confirm **RM0** and **Reminders · stopped**. Preview the final update, read its amounts, then choose **Approve and send**. **Ready to close** and the send receipt establish completion of the simulated communication. Closure is a separate clerk decision.
7. Reopen the same case after a service restart. The final communication and zero balance should still be present. In a new round, D10 should again begin at RM1,200 and the D11 checkpoint should await approval.

## Ten-minute presentation and five-minute Q&A

Use the [presenter notes](pitch.md) for the spoken walkthrough and both warehouse choices.

| Time | Presenter and judge |
| --- | --- |
| 0–2 | Slides 1–2. Read the clerk's complaint. Show how the invoice and signed row disagree about quantity. Explain that the workflow is demonstrated on synthetic records. Clerk burden and handling time await field measurement. |
| 2–5 | Slide 3 and live desk. Let the judge choose the warehouse reply. Inspect the source and show either the open investigator request or the accepted terms. Announce any checkpoint switch aloud. |
| 5–7 | Live desk and slide 4. Review both credits. Import billing's completion, wait for the payment recheck, approve RM800 and read the itemized final update. |
| 7–9 | Slides 5–7. Read the archived H147 wording. The negotiated rate required an executed schedule. The trace shows the later RM75.96 proposal had the wrong next owner. Explain what the hosted comparison measured and what the clerk controls. |
| 9–10 | Slide 8. Show the live interpreter label, explain setup and describe the missing field evidence. |
| 10–15 | Questions. For authority, inspect an exact source and a decision receipt. For impact, use the software comparison below. For adoption, explain the 17 adapter contracts and the need to observe one distributor's exports. |

## Evidence for the judging criteria

| Criterion | Evidence the presenter can show |
| --- | --- |
| Problem and relevance · 20% | D10 requires one AR clerk to reconcile three claims. The invoice, receiving signature and bank transfer each answer different questions. Field observations of frequency and burden are pending. |
| Innovation · 20% | Chaser supports dispute marking and reminder workflows. HighRadius supports deductions investigation. This project's contribution is the combination of scoped interpretation, exact source versions, dependent credits and a fresh payment approval. On exposed cases, hosted had nine paired wins and two losses for avoidable follow-ups. [Chaser](https://help.chaserhq.com/invoice-dispute-marking) · [HighRadius](https://www.highradius.com/resources/platform/deductions-management/) |
| Functionality · 25% | Demonstrate both warehouse choices, a scoped original row, posting receipts and recovery. React/Vite and FastAPI share an origin. One Python worker and SQLite implement durable workflow and recovery. |
| Practical impact · 20% | Both variants produced 24/24 correct first decisions within 30 seconds. Whole sequences were correct in 11/24 hosted and 5/24 fixed cases. Hosted's 48 scored calls cost an estimated USD 0.04227 at the evaluation rates. All scored cases ended open, so cost per completion is undefined. Simulation produced 255 validation trials on 17 adapters. Human time savings, distributor setup effort and production costs remain unmeasured. [Paired evaluation](../phase9/evidence-06003c0/README.md) · [Simulation](../phase9/simulation/README.md) |
| Presentation · 15% | Eight English slides, live operator choice, an explicitly labeled checkpoint, a failure trace and five minutes for questions. |

**Tools and contribution.** The project implements the intake adapters, investigation logic, linked-credit checks, clerk approval flow, traces, fictional fixtures and evaluation harness. Reused components include React, TypeScript, Vite, FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite, Uvicorn, OpenAI's Python SDK, pytest and Playwright/Chrome. GitHub hosts source and CI. Codespaces supplies a per-operator deployment option. Cloudflare supplied temporary HTTPS forwarding for the rehearsal. Codex assisted implementation and ReportLab generated the slides.

**Release check.** Run `python -B phase0/verify.py` and `git diff --exit-code origin/main -- phase0/benchmark`. With Chrome installed, set `DESK_BROWSER=chrome` and run `python -m phase10.verify`. It uses disposable storage, exercises both decisions in fresh browsers, crashes and restarts the service, and verifies the next round. For regression, additionally set `DESK_E2E=1`, `DESK_ROUTER=fixed` and `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, then run `python -m pytest tests -q -s --tb=short`.

**Before submission.** Have the second operator follow the guide and report the selected branch, exact inspected source, final or interim receipt, and explanation of the escalated case. Confirm the access instructions from a separate browser. The team leader reviews the slides, prototype access, disclosures and registration before submitting once. The handbook gives 16 December 2026 as the deadline without a submission hour and requires the team leader on site. The Word proposal is optional.
