"""Interface web minimale: connexion + file d'approbation.

Une page statique; toutes les données passent par l'API. Le CSP est strict:
seuls le script et le style portant le nonce de CETTE réponse s'exécutent."""
import secrets
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["ui"])

_HTML = (Path(__file__).parent / "ui.html").read_text(encoding="utf-8")


@router.get("/ui", response_class=HTMLResponse)
def ui():
    nonce = secrets.token_urlsafe(16)
    csp = (
        "default-src 'none'; "
        f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
    return HTMLResponse(
        _HTML.replace("__NONCE__", nonce),
        headers={"Content-Security-Policy": csp, "Cache-Control": "no-store"},
    )
