from datetime import date
from uuid import UUID

from fastapi import Depends, FastAPI
from sqlalchemy import text

from app.api.approvals import router as approvals_router
from app.api.auth import require_tenant
from app.api.auth_routes import router as auth_router
from app.api.reminders import router as reminders_router
from app.api.ui import router as ui_router
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.invoices.aging import build_aging
from app.web.routes import router as web_router

app = FastAPI(title="YUGERTEN COLLECT")
app.include_router(auth_router)
app.include_router(approvals_router)
app.include_router(reminders_router)
app.include_router(web_router)
app.include_router(ui_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/aging")
def aging(tenant_id: UUID = Depends(require_tenant)):
    with tenant_scope(tenant_id), tenant_session() as s:
        rows = s.execute(
            text("SELECT due_date, open_balance, currency FROM invoices")
        ).all()
    report = build_aging(rows, date.today())
    return {
        "as_of": report.as_of.isoformat(),
        "totals": {
            cur: {b: str(v) for b, v in buckets.items()}
            for cur, buckets in report.totals.items()
        },
        "counts": report.counts,
    }
