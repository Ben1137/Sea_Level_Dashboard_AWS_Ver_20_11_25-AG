"""On-prem HTTPS listener: path restriction, settings validation, real HTTP + HTTPS listeners."""
import asyncio
import datetime as dt
import socket
import threading
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from shared import https_listener as hl


def _app():
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/sync/monitors_info2")
    def sync():
        return {"rows": 1}

    @app.get("/api/stations")
    def stations():
        return ["Acre"]

    @app.get("/{p:path}")
    def spa(p: str):
        return {"spa": p}

    return app


def _self_signed(tmp_path, password=None):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    enc = (serialization.BestAvailableEncryption(password.encode()) if password
           else serialization.NoEncryption())
    cert_f, key_f = tmp_path / "server.crt", tmp_path / "server.key"
    cert_f.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_f.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    return str(cert_f), str(key_f)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ── path restriction ───────────────────────────────────────────────────────

@pytest.mark.parametrize("path,code", [
    ("/api/health", 200), ("/api/sync/monitors_info2", 200),
    ("/api/stations", 404), ("/", 404), ("/docs", 404), ("/api/syncX", 404),
])
def test_restrict_paths(path, code):
    app = hl.restrict_paths(_app(), hl.DEFAULT_PATHS.split(","))
    with TestClient(app) as c:
        assert c.get(path).status_code == code


def test_restrict_paths_star_exposes_everything():
    app = _app()
    assert hl.restrict_paths(app, ["*"]) is app


# ── settings ───────────────────────────────────────────────────────────────

def test_settings_off_when_not_configured():
    assert hl.https_settings({}) is None


def test_settings_need_both_files(tmp_path):
    cert, _ = _self_signed(tmp_path)
    assert hl.https_settings({"SSL_CERTFILE": cert}) is None


def test_settings_missing_file_is_off_not_crash(tmp_path):
    assert hl.https_settings({"SSL_CERTFILE": str(tmp_path / "x.crt"),
                              "SSL_KEYFILE": str(tmp_path / "x.key")}) is None


def test_settings_wrong_key_password_is_off(tmp_path):
    cert, key = _self_signed(tmp_path, password="right")
    assert hl.https_settings({"SSL_CERTFILE": cert, "SSL_KEYFILE": key,
                              "SSL_KEYFILE_PASSWORD": "wrong"}) is None


def test_settings_ok(tmp_path):
    cert, key = _self_signed(tmp_path, password="pw")
    s = hl.https_settings({"SSL_CERTFILE": cert, "SSL_KEYFILE": key,
                           "SSL_KEYFILE_PASSWORD": "pw", "HTTPS_PORT": "8443"})
    assert s["port"] == 8443 and s["paths"] == ["/api/sync/", "/api/health"]
    assert hl.https_settings({"SSL_CERTFILE": cert, "SSL_KEYFILE": key, "SSL_KEYFILE_PASSWORD": "pw"})["port"] == 443


# ── real listeners ─────────────────────────────────────────────────────────

def _run(servers):
    t = threading.Thread(target=lambda: asyncio.run(hl.serve_all(servers)), daemon=True)
    t.start()
    for _ in range(100):
        if all(s.started or s.should_exit for s in servers):
            break
        time.sleep(0.05)
    return t


def _stop(servers, thread):
    for s in servers:
        s.should_exit = True
    thread.join(5)
    assert not thread.is_alive()


def test_http_and_https_together(tmp_path):
    pytest.importorskip("uvicorn")  # on-prem only; CI installs it explicitly
    cert, key = _self_signed(tmp_path)
    http_port, https_port = _free_port(), _free_port()
    https = hl.https_settings({"SSL_CERTFILE": cert, "SSL_KEYFILE": key, "HTTPS_PORT": str(https_port)})
    servers = hl.build_servers(_app(), "127.0.0.1", http_port, https, log_level="warning")
    t = _run(servers)
    try:
        # HTTP: the whole dashboard, as today
        assert httpx.get(f"http://127.0.0.1:{http_port}/api/stations").status_code == 200
        assert httpx.get(f"http://127.0.0.1:{http_port}/").status_code == 200
        # HTTPS: only what AWS needs
        with httpx.Client(verify=cert) as c:
            assert c.get(f"https://localhost:{https_port}/api/health").json() == {"status": "ok"}
            assert c.get(f"https://localhost:{https_port}/api/sync/monitors_info2").status_code == 200
            assert c.get(f"https://localhost:{https_port}/api/stations").status_code == 404
            assert c.get(f"https://localhost:{https_port}/").status_code == 404
    finally:
        _stop(servers, t)


def test_busy_https_port_keeps_http_running(tmp_path):
    pytest.importorskip("uvicorn")  # on-prem only; CI installs it explicitly
    cert, key = _self_signed(tmp_path)
    http_port = _free_port()
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    busy = blocker.getsockname()[1]
    try:
        https = hl.https_settings({"SSL_CERTFILE": cert, "SSL_KEYFILE": key, "HTTPS_PORT": str(busy)})
        servers = hl.build_servers(_app(), "127.0.0.1", http_port, https, log_level="critical")
        t = _run(servers)
        try:
            time.sleep(0.3)
            assert httpx.get(f"http://127.0.0.1:{http_port}/api/health").status_code == 200
        finally:
            _stop(servers, t)
    finally:
        blocker.close()
