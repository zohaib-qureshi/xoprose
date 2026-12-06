"""Post-Phase-10 follow-up: pairing scheme/port logic, HTTPS config, static-deploy readiness."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import pytest

from app import database
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND = REPO_ROOT / "frontend"


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "followup.db", raising=False)
    for name in ("XOPROSE_HTTPS", "XOPROSE_API_TLS", "XOPROSE_FRONTEND_PORT"):
        monkeypatch.delenv(name, raising=False)
    app.state.pairing_session = None
    with TestClient(app) as c:
        yield c


def test_default_contract_unchanged(client: TestClient):
    data = client.get("/api/pairing").json()
    assert data["scheme"] == "http"
    assert data["frontend_port"] == 5173
    assert data["companion_url"].startswith("http://")
    assert urlparse(data["companion_url"]).port == 5173
    for key in ("pair_url", "qr_payload", "qr_data_url", "api_url", "ws_url", "token", "api_port"):
        assert key in data
    assert parse_qs(urlparse(data["pair_url"]).query)["pair"] == [data["token"]]


def test_port_from_origin_and_referer(client: TestClient):
    data = client.get("/api/pairing", headers={"Origin": "http://192.168.1.5:4000"}).json()
    assert data["frontend_port"] == 4000 and data["scheme"] == "http"
    data = client.get("/api/pairing", headers={"Referer": "http://192.168.1.5:3999/mobile"}).json()
    assert data["frontend_port"] == 3999


def test_explicit_query_port_wins(client: TestClient):
    data = client.get("/api/pairing?frontend_port=6001", headers={"Origin": "http://x:4000"}).json()
    assert data["frontend_port"] == 6001


def test_env_port_beats_origin(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XOPROSE_FRONTEND_PORT", "7000")
    data = client.get("/api/pairing", headers={"Origin": "http://x:4000"}).json()
    assert data["frontend_port"] == 7000


def test_https_from_origin_uses_proxy(client: TestClient):
    data = client.get("/api/pairing", headers={"Origin": "https://192.168.1.5:5173"}).json()
    assert data["scheme"] == "https"
    assert data["companion_url"].startswith("https://")
    assert data["api_url"].startswith("https://") and f":{data['frontend_port']}" in data["api_url"]
    assert data["ws_url"].startswith("wss://") and data["ws_url"].endswith("/ws")


def test_https_forced_by_env(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XOPROSE_HTTPS", "1")
    data = client.post("/api/pairing/refresh").json()
    assert data["scheme"] == "https"
    assert data["pair_url"].startswith("https://")
    assert data["frontend_port"] == 5173


def test_https_with_api_tls_points_at_api_port(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("XOPROSE_HTTPS", "1")
    monkeypatch.setenv("XOPROSE_API_TLS", "1")
    data = client.get("/api/pairing").json()
    assert data["api_url"] == f"https://{data['lan_ip']}:{data['api_port']}"
    assert data["ws_url"].startswith("wss://")


def test_static_deploy_files():
    rewrites = json.loads((FRONTEND / "vercel.json").read_text(encoding="utf-8"))["rewrites"]
    assert rewrites and rewrites[0]["destination"] == "/index.html"
    assert "/index.html" in (FRONTEND / "public" / "_redirects").read_text(encoding="utf-8")


def test_service_worker_never_caches_api_or_cross_origin():
    sw = (FRONTEND / "public" / "sw.js").read_text(encoding="utf-8")
    assert "url.origin !== self.location.origin" in sw
    assert "/api/" in sw and "groq" in sw and "googleapis" in sw


def test_cert_script_and_gitignore():
    assert (REPO_ROOT / "scripts" / "generate_lan_cert.ps1").exists()
    assert "certs/" in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
