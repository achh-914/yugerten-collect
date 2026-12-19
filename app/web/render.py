"""Rendu Jinja2 (échappement HTML automatique) + en-têtes de sécurité.

Aucun JavaScript: la CSP interdit tout script. Seul le <style> portant le nonce
de CETTE réponse est appliqué."""
import secrets
from decimal import Decimal
from pathlib import Path

from starlette.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape


def money(value) -> str:
    if value is None:
        return ""
    v = Decimal(value).quantize(Decimal("0.01"))
    return f"{v:,.2f}".replace(",", " ").replace(".", ",")


def fr_date(value) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html"]),
)
env.filters["money"] = money
env.filters["fr_date"] = fr_date


def render(template: str, status_code: int = 200, **ctx) -> HTMLResponse:
    nonce = secrets.token_urlsafe(16)
    html = env.get_template(template).render(nonce=nonce, **ctx)
    csp = (
        "default-src 'none'; "
        f"style-src 'nonce-{nonce}'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return HTMLResponse(html, status_code=status_code, headers={
        "Content-Security-Policy": csp,
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "same-origin",
    })
