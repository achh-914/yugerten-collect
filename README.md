<img src="assets/logo.svg" alt="YUGERTEN COLLECT" width="560" />
<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=12,20,24&height=220&section=header&text=YUGERTEN%20COLLECT&fontSize=52&fontColor=ffffff&animation=fadeIn&fontAlignY=36&desc=Autonomous%20Receivables%20%26%20Collections%20Platform&descAlignY=58&descSize=18" alt="YUGERTEN COLLECT" />

<a href="https://git.io/typing-svg">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=20&pause=1200&color=2F81F7&center=true&vCenter=true&width=720&lines=Track+every+receivable+with+method;Speak+to+each+client+in+their+language;Remember+every+promise%2C+prove+every+payment;Governed+by+policy.+Approved+by+humans." alt="Typing animation" />
</a>

<br/>

![Status](https://img.shields.io/badge/status-early%20development-orange?style=for-the-badge)
![Python](https://img.shields.io/badge/python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge)
![Languages](https://img.shields.io/badge/languages-Darija%20%7C%20AR%20%7C%20FR%20%7C%20EN-blueviolet?style=for-the-badge)

**A product of [YUGERTEN TECHNOLOGY](https://github.com/achh-914)**

</div>

---

## Vision

YUGERTEN COLLECT is designed as a **digital collections department** for B2B companies.
Connect your invoices, define your policies and limits, and the platform monitors
receivables, prioritizes accounts, understands client replies, records promises,
tracks deadlines, reconciles payments and escalates what needs human judgment.

> Not a chatbot. An execution engine: finance knowledge, multilingual conversation,
> promise memory, payment proof, governance and auditability.

## Core principles

| Principle | Meaning |
|---|---|
| **Cash outcome, not AI theatre** | Every feature must improve a measurable result |
| **Human authority** | The company sets policy; the AI acts within limits |
| **Evidence before assertion** | No payment claim without a source |
| **One customer, one tenant** | Strict isolation of data, files, memory and logs |
| **Graceful escalation** | The agent knows when to stop and hand over |

## How a receivable moves

```mermaid
flowchart LR
    A[Invoice import] --> B[Validation]
    B --> C[Aging and priority]
    C --> D{Policy engine}
    D -->|allowed| E[Contact]
    D -->|sensitive| H[Human approval]
    H --> E
    E --> F[Understand reply]
    F --> G[Promise / Dispute / Payment]
    G --> I[Reconciliation]
    I --> J[Closed]
```

## Payment proof levels

| Level | Source | Displayed status |
|---|---|---|
| P0 | Client says they paid | Declared |
| P1 | Screenshot or receipt uploaded | Proof received, verification needed |
| P2 | Authenticated payment provider notice | Confirmed by provider |
| P3 | Imported bank statement line | Cash detected |
| P4 | Validated match with invoice / ledger | Reconciled |

## Autonomy levels

- **A – Automatic:** standard pre-due reminders, acknowledgements
- **B – Approval required:** payment plans, dispute replies, unusual commitments
- **C – Forbidden to the agent:** legal threats, debt forgiveness, changing principal

## Roadmap

- [x] Repository and Python environment
- [ ] Tenants and invoices data model
- [ ] Tenant isolation tests
- [ ] CSV import and aging engine
- [ ] Promise tracker
- [ ] Text agent (FR / AR / Darija) with approval flow
- [ ] Bank statement import and matching
- [ ] Super Admin console
- [ ] Voice (after quality and compliance validation)

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest
```

## Project rules

- No real client data or secrets in this repository (`.env` is git-ignored).
- Only synthetic data in `sample-data/`.
- Every query is scoped by `tenant_id`.
- Amounts use `Decimal`, never `float`.

---

<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=12,20,24&height=100&section=footer" alt="footer" />

**YUGERTEN TECHNOLOGY** · Built with method, shipped with proof.

</div>
