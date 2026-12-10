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

## What works today

| Area | Status | Details |
|---|---|---|
| **Tenant isolation** | ✅ Done | PostgreSQL Row-Level Security (`ENABLE` + `FORCE`) on every business table; the app connects as `app_user` (no `BYPASSRLS`); composite foreign keys `(tenant_id, id)` make cross-tenant links impossible; sessions without a tenant are refused |
| **Data model** | ✅ Done | `tenants`, `customers`, `invoices`, `promises`, `agent_actions`, `invoice_holds`, `tenant_controls`, `api_tokens` (5 Alembic migrations) |
| **CSV import** | ✅ Done | `,` / `;` delimiters, `12 500,00` and `12,500.00` amounts, `DD/MM/YYYY` and ISO dates, row-level errors, in-file duplicates rejected, idempotent upsert by `(tenant, invoice_number)` |
| **Aging engine** | ✅ Done | Buckets `not_due`, `0-30`, `31-60`, `61-90`, `90+`; totals per currency, never mixed |
| **Promise tracker** | 🟡 Core | Table + state machine (`declared → confirmed → kept / broken / cancelled`); the agent can create `declared` promises. No confirmation / follow-up endpoints yet |
| **Policy engine** | ✅ Done | Deterministic mandate: min confidence, max days ahead, min partial ratio, no discount. Stop-contact and dispute rules cannot be bypassed |
| **Agent orchestrator** | 🟡 Core | The LLM only *extracts* (intent, amount, date, language); the policy *decides* (`auto`, `approval`, `escalate`, `block`). Nothing is ever sent. Only a `FakeLLM` exists (no real model yet) |
| **Approval queue** | ✅ Done | Append-only `agent_actions`; the agent cannot approve its own action |
| **Controls** | ✅ Done | Per-tenant kill switch (**off by default**); append-only invoice holds for disputes and stop-contact requests |
| **API** | 🟡 Minimal | `GET /health`, `GET /aging`. Bearer tokens (SHA-256 hashed); the tenant comes from the token only, never from the body or URL |
| **CLI** | ✅ Done | `create_tenant`, `import`, `aging` |
| **CI** | ✅ Done | GitHub Actions with Postgres 16: migrations, tests, end-to-end demo |

**Tests:** 60+ tests, including tenant-isolation tests (read, write, no context) and privilege tests (append-only tables cannot be updated or deleted by `app_user`).

## Payment proof levels (design)

> ⚠️ Specified in the product blueprint. The `payments` and `allocations` tables are **not implemented yet**.

| Level | Source | Displayed status |
|---|---|---|
| P0 | Client says they paid | Declared |
| P1 | Screenshot or receipt | Proof received, verification needed |
| P2 | Authenticated provider notice | Confirmed by provider |
| P3 | Imported bank statement line | Cash detected |
| P4 | Validated match with invoice | Reconciled |

A payment claim from a client is already routed to human approval by the policy engine; it is never treated as paid.

## Roadmap

- [x] Repository, Python environment, CI
- [x] Tenants and invoices data model (with RLS)
- [x] Tenant isolation tests
- [x] CSV import and aging engine
- [x] Promise state machine and agent-created promises
- [x] Policy engine, approval queue, kill switch, holds
- [x] Token authentication, minimal API
- [ ] API endpoints: import, approvals, promises, holds
- [ ] Payments and allocations (P0–P4)
- [ ] Real LLM adapter (FR / AR / EN / Darija) with evaluation set
- [ ] Outbound channels (email first), only behind policy + approval
- [ ] Bank statement import and matching
- [ ] Super Admin console (audited access, tenant suspension)
- [ ] Voice (after quality and compliance validation)

## Project structure

```
app/
  core/        config, DB session, tenant context
  tenants/     tenant model
  customers/   customer model
  invoices/    model, CSV parser, importer, aging
  promises/    promise state machine
  agent/       schemas, LLM interface, policy, approval queue, orchestrator
  api/         FastAPI app, token auth
migrations/    Alembic (0001 → 0005)
scripts/       init_db.sql, create_tenant, cli
samples/       synthetic CSV
tests/         unit, API and isolation tests
```

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
docker compose up -d db          # creates the app_user role (scripts/init_db.sql)
alembic upgrade head
python -m pytest
```

Demo:

```bash
python -m scripts.create_tenant "Demo SARL"          # prints TENANT_ID
python -m scripts.cli import <TENANT_ID> samples/demo.csv
python -m scripts.cli aging  <TENANT_ID>
uvicorn app.api.main:app --reload
```

## Project rules

- No real client data or secrets in this repository.
- Only synthetic data in `samples/`.
- Every query is scoped by `tenant_id`, enforced by RLS in the database.
- Amounts use `Decimal`, never `float`.
- The LLM understands; the policy engine decides.
- Audit tables are append-only.
- Outbound processing is disabled by default for every tenant.

---

**YUGERTEN TECHNOLOGY** · Built with method, shipped with proof.
