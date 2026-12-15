import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.main import app

client = TestClient(app)


def test_ui_page_needs_no_session_and_has_strict_csp():
    r = client.get("/ui")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert "unsafe-inline" not in csp
    assert "default-src 'none'" in csp
    nonce = re.search(r"script-src 'nonce-([^']+)'", csp).group(1)
    assert f'<script nonce="{nonce}">' in r.text
    assert "__NONCE__" not in r.text


def test_nonce_changes_on_every_response():
    a = client.get("/ui").headers["content-security-policy"]
    b = client.get("/ui").headers["content-security-policy"]
    assert a != b


def test_page_never_injects_untrusted_text_as_html():
    page = Path(__file__).resolve().parents[1] / "app" / "api" / "ui.html"
    html = page.read_text(encoding="utf-8")
    # on ignore les lignes de commentaire: seul le code compte
    code = re.sub(r"^\s*//.*$", "", html, flags=re.M)
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert banned not in code
