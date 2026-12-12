<div align="center">

# 🧾 Invoice Resolution Assistant

**Investigate delivery, pricing and payment disputes before sending another reminder.**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-009688?logo=fastapi&logoColor=white)](desk/api.py)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)](desk/db.py)
[![React 18](https://img.shields.io/badge/React-18-20232A?logo=react&logoColor=61DAFB)](frontend/dashboard.tsx)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178C6?logo=typescript&logoColor=white)](frontend/package.json)
[![Vite 6](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)](frontend/package.json)

### [Open the AI workspace ↗](https://fern-invoice-desk.onrender.com/)

[Walkthrough](#walkthrough) · [Quick start](#quick-start) · [Architecture](#architecture) · [Evaluation](#evaluation) · [Documentation](#documentation)

</div>

**Can an RM800 payment settle an RM1,200 invoice?** You’re the accounts receivable clerk at Fern Distribution. Your customer was billed for 50 boxes at RM24 each. Then this message arrives.

> Only forty arrived, sales agreed RM20 and we paid RM800. Please check all three.

[Open the AI inbox](https://fern-invoice-desk.onrender.com/) and select **Analyze with AI**. GPT-5.4 mini identifies the claims. Open **Delivery** to compare the signed receipt with the invoice. Can the records explain the ten missing boxes?

> [!TIP]
> Visitors need no sign-in or API key. Use fictional records only. OpenAI receives submitted messages and candidate invoice details. Billing, payments and outbound messages are simulated. The free service may take a minute to wake up.

**Try your own wording.** Replace the sample with “Our order for INV-D10 came up ten cartons short.” The full workspace opens at **Issue review** so you can inspect the proposed claim, correct the invoice match and check the original records.

[![Editable AI inbox with a sample complaint and an Analyze with AI button](docs/inbox.png)](https://fern-invoice-desk.onrender.com/)

[![The AI workspace shows the RM1,200 outstanding balance, customer message and three claims.](docs/desk.png)](https://fern-invoice-desk.onrender.com/)

---

## 📌 Platform Overview

A single complaint can affect several decisions. The quantity received determines which boxes qualify for a price correction. That correction changes the balance against which a payment must be checked.

The assistant connects each claim to the original records and proposes a next step. **The clerk approves each financial action and customer message.** When proof is missing, the case stays open with a named owner.

## 🎯 Key Features

| Feature | What the clerk can do |
| --- | --- |
| **Claim review** | Check how one message was split into delivery, pricing and payment claims. Correct a match in **Full workspace**. |
| **Source inspection** | Open **Evidence** to compare the signed receipt, dispatch record, sales terms and transfer with the invoice. |
| **Credit and payment checks** | Review separate credits for missing boxes and incorrect prices. Recheck the payment after billing posts the credits. |
| **Customer updates** | Preview an interim request or an itemized final reply. Review previous correspondence in **Messages**. |
| **Decision history** | Open **Activity** to see what changed, which records were used and who approved each step. |

---

<a name="walkthrough"></a>

## 📸 Walkthrough & Screenshots

### 1. Review the three claims

Keep the supplied message and select **Analyze with AI**. Select **Delivery** and compare the 40 boxes signed for with the 50 billed. Select **Close source**, then **Review claims**. Expand **Matched record** to check the invoice and transfer references. **Confirm three claims** starts the investigation and leaves the balance unchanged.

### 2. Choose a warehouse reply

Select **Choose reply**, inspect the attached record and select **Submit reply**. Follow the **Next action** prompt. The warehouse evidence determines what you can approve.

```mermaid
flowchart TD
    Q{"What did the warehouse confirm?"}:::choice
    Q -->|Ten boxes never shipped| S["Check the RM20 sales agreement"]
    S --> C["Review RM240 + RM160 in credits"]
    C --> B["Billing posts RM400 in credits"]
    B --> P["Recheck and apply the RM800 transfer"]
    P --> F["Send the final update and close at RM0"]:::settled
    Q -->|All 50 boxes left the depot| R["Request proof from the carrier"]
    R --> U["Send an interim update"]
    U --> W["Keep the case open for delivery evidence"]:::pending
    classDef choice fill:#25242a,stroke:#25242a,color:#fff
    classDef settled fill:#dbf6e9,stroke:#19845d,color:#103d30
    classDef pending fill:#fff0e6,stroke:#e75720,color:#722b12
```

| Review the customer’s claims | Check both credits after a confirmed shortage |
| :---: | :---: |
| [![Three claims with their matched records](docs/claims.png)](docs/claims.png) | [![The shortage and price credits total RM400](docs/credits.png)](docs/credits.png) |

<details>
<summary><strong>Why does the shortage reduce the bill by RM400?</strong></summary>

| Correction | Calculation | Credit |
| --- | --- | ---: |
| Ten boxes never shipped | 10 × RM24 | RM240 |
| Forty boxes retained at the agreed price | 40 × (RM24 − RM20) | RM160 |

The price correction applies only to the 40 boxes the customer kept. Approving the credits sends them to billing. The balance stays at RM1,200 until billing confirms both postings. The remaining RM800 then matches the transfer. You approve the payment separately.

[Read the case records](phase0/development/threads/D10.json) · [Compare a transit dispute](phase0/development/threads/D12.json)

</details>

### 3. Check the outcome

| ✅ Shortage confirmed | 🔎 Delivery still unverified |
| :---: | :---: |
| [![Closed invoice with RM0 outstanding and reminders stopped](docs/closed.png)](docs/closed.png) | [![Open invoice waiting for carrier evidence](docs/transit.png)](docs/transit.png) |
| Once the payment is applied, reminders stop. Send the final update and record the reason for closure. | Dispatch alone cannot prove receipt. Send an interim update and leave the request with the delivery investigator. |

**Try the other path.** Open the [AI inbox](https://fern-invoice-desk.onrender.com/) in a fresh private browsing session. From the open transit case, **Open saved example** also lets you settle a different invoice without changing the original dispute.

Return to **AI inbox** and select **Resume dispute** to reopen the sample. A visit allows 10 model calls. The server shares a limit of 100 calls per UTC day across visitors. Opening, refreshing and resuming use no calls. Progress expires after 30 minutes of inactivity or a service restart.

---

<a name="quick-start"></a>

## 🚀 Quick Start

### Run locally

Install **Python 3.12** and **Node.js 22** with npm. Set `OPENAI_API_KEY` privately in your terminal environment before running the launcher. Local model calls use your account and do not share the public limits.

```sh
git clone https://github.com/vanessaserenina/inventory-resolution-assistant.git
cd inventory-resolution-assistant
python start.py
```

Open the [local desk](http://127.0.0.1:8100) when the server starts. On macOS or Linux, use `python3.12` if needed. The first launch installs dependencies, builds the interface and starts the API and worker together.

| Goal | How |
| --- | --- |
| Resume a local case | Stop with Ctrl+C and run `python start.py` again. |
| Start a fresh case | Run `python start.py --round 2` with an unused positive round number. |
| Explore manual processing | Choose **Full workspace** for imports and corrections, or **Receipt practice** for a separate exercise. |

[Developer setup and API guide](docs/development.md) · [Public hosting and local access controls](docs/development.md#hosting)

---

<a name="architecture"></a>

## 🧠 System Architecture

```mermaid
flowchart LR
    UI["React clerk desk"] <--> API["FastAPI"]
    API --> I["Messages and CSV imports"]
    I --> DB[("SQLite records")]
    DB --> R["Interpret claims"]
    R --> E["Check evidence and propose actions"]
    E --> UI
    API -->|Clerk approval| A["Recheck evidence and record the decision"]
    A --> DB
```

| Component | Role in the workflow |
| --- | --- |
| [Intake](desk/intake.py) and [adapters](desk/adapters.py) | Validate CSV rows against 17 contracts. Preserve the original rows and quarantine conflicting versions. |
| [Routing](desk/routing.py) and [interpretation](desk/runs.py) | Shortlist up to five invoices on the account, identify claims and retain each attempt for review. |
| [Domain rules](desk/domain/) and [proposals](desk/proposals.py) | Calculate corrections from accepted evidence and check the evidence revision again at approval. |
| [Rechecks](desk/rechecks.py) and [communication](desk/communication.py) | Revisit affected decisions when the balance changes and prepare customer updates for approval. |

**Public workspace.** The [Render service](phase10/public.py) gives each visit an isolated in-memory SQLite database. GPT-5.4 mini selects an operation and identifies claims in the message. The server validates the proposed links, checks the records and calculates amounts. Use **Activity → Interpretation trace** to inspect the model and operation. If interpretation fails, review the message manually or retry in **Full workspace**.

**Local workspace.** A [worker](desk/worker.py) processes jobs against persistent SQLite storage. The [local launcher](start.py) opens the AI inbox by default.

---

<a name="evaluation"></a>

## 📊 Evaluation

The [archived comparison](phase9/evidence-06003c0/README.md) at revision `06003c0` scored the first visible decision and the decision after a reply on 24 previously exposed synthetic threads. Delivery, pricing and payment each accounted for eight threads.

| Measured outcome | Historical rules baseline | GPT-5.4 mini |
| --- | ---: | ---: |
| Correct first decision with required evidence | 24/24 | 24/24 |
| First outcome visible within 30 seconds | 24/24 | 24/24 |
| Both decisions correct | 5/24 | 11/24 |
| Threads with an avoidable referral or follow-up | 19/24 | 12/24 |

**Follow-up decisions remain the main limitation.** All scored complaints were still open at grading. The 48 hosted calls cost an estimated US$0.04227 at the evaluation rates. Cost per completed complaint and human handling time remain unmeasured.

[Reproduce the checks](docs/development.md#verification) · [Evaluation methods](phase9/README.md) · [255 adapter validation trials](phase9/simulation/README.md)

---

## 📂 Repository Structure

```text
frontend/       React interface, guided steps and browser tests
desk/           FastAPI, evidence checks, approvals and worker
migrations/     Alembic database migrations
phase0/         Development cases and frozen benchmark
phase9/         Evaluation reports and supporting evidence
phase10/        Workspace launchers and verification
tests/          Regression tests
docs/           Screenshots, developer guide and specifications
start.py        Local setup and launch
render.yaml     Public service configuration
```

<a name="documentation"></a>

## 📚 Documentation

| Document | Where to start |
| --- | --- |
| [Developer guide](docs/development.md) | Run the API, import sample data, configure interpretation and verify the desk. |
| [Product requirements](docs/Invoice_Resolution_PRD_v2.md) | Understand the clerk’s work and the problem being investigated. |
| [Software requirements](docs/Invoice_Resolution_SRS_v2.md) | Review expected behavior and evidence policies. |
| [Architecture](docs/Invoice_Resolution_SAD_v2.md) | Explore system boundaries and data flow. |
| [Software design](docs/Invoice_Resolution_SDD_v2.md) | Inspect implementation decisions and data structures. |

---

<div align="center">

**[Open the AI inbox](https://fern-invoice-desk.onrender.com/)** · [View the dashboard code](frontend/dashboard.tsx) · [Explore the guided steps](frontend/guide.ts)

</div>
