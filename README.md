<div align="center">

<img src="assets/hero.svg" alt="YUGERTEN COLLECT" width="100%" />

<br/>

![Status](https://img.shields.io/badge/status-early%20development-f0883e?style=flat&labelColor=30363d)
![Python](https://img.shields.io/badge/python-3.12-3776AB?style=flat&logo=python&logoColor=white&labelColor=30363d)
![FastAPI](https://img.shields.io/badge/framework-FastAPI-009688?style=flat&logo=fastapi&logoColor=white&labelColor=30363d)
![CI](https://github.com/achh-914/yugerten-collect/actions/workflows/ci.yml/badge.svg)

**A product of YUGERTEN TECHNOLOGY**

</div>

---

## Vision

A **digital collections department** for B2B companies. Connect invoices, set policies and limits, and the platform tracks receivables, understands client replies, records promises, reconciles payments and escalates what needs human judgment.

> Not a chatbot. An execution engine: finance knowledge, multilingual conversation, promise memory, payment proof, governance and auditability.

## Principles

| | Principle | Meaning |
|---|---|---|
| 💶 | **Cash outcome, not AI theatre** | Every feature must improve a measurable result |
| 🧑‍⚖️ | **Human authority** | The company sets policy; the AI acts within limits |
| 🔎 | **Evidence before assertion** | No payment claim without a source |
| 🏢 | **One customer, one tenant** | Strict isolation of data, files, memory and logs |
| 🛑 | **Graceful escalation** | The agent knows when to stop and hand over |

## How a receivable moves

<img src="assets/architecture.svg" alt="YUGERTEN COLLECT architecture" width="100%" />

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
| P1 | Screenshot or receipt | Proof received, verification needed |
| P2 | Authenticated provider notice | Confirmed by provider |
| P3 | Imported bank statement line | Cash detected |
| P4 | Validated match with invoice | Reconciled |

## Roadmap

- [x] Repository, Python environment, CI
- [ ] Tenants and invoices data model
- [ ] Tenant isolation tests
- [ ] CSV import and aging engine
- [ ] Promise tracker
- [ ] Text agent (FR / AR / EN / Darija) with approval flow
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

- No real client data or secrets in this repository.
- Only synthetic data in `sample-data/`.
- Every query is scoped by `tenant_id`.
- Amounts use `Decimal`, never `float`.

---

<div align="center">

**YUGERTEN TECHNOLOGY** · Built with method, shipped with proof.

</div>
