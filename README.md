# yugerten-collect

AI-assisted B2B receivables platform by YUGERTEN TECHNOLOGY:
promise tracking, dispute handling, policy-governed messaging
with human approval, and P0–P4 payment proof levels.

## Status
Early development (MVP Core). Not production-ready.

## Stack
Python 3.12, FastAPI, SQLAlchemy.
SQLite in local development, PostgreSQL planned for production.

## Run locally
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest
```

## Rules
- No real client data or secrets in this repo (`.env` is git-ignored).
- Only synthetic data in `sample-data/`.
- Every query is scoped by `tenant_id`.
