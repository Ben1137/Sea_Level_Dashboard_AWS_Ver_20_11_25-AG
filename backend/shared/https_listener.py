"""Optional HTTPS listener for the on-prem server (reverse API on a standard port).

The on-prem launcher always serves the dashboard over HTTP on BACKEND_PORT (30886). When a
certificate is configured it also opens an HTTPS listener (default 443) on the same app, and that
listener answers only the paths AWS needs (/api/sync/*, /api/health) — the rest is 404 there.

backend/.env:
  SSL_CERTFILE=C:\\certs\\api.mapisealevel.gov.il.crt   PEM: server certificate + intermediates
  SSL_KEYFILE=C:\\certs\\api.mapisealevel.gov.il.key    PEM private key
  SSL_KEYFILE_PASSWORD=                                 only if the key is encrypted
  HTTPS_PORT=443
  HTTPS_PATHS=/api/sync/,/api/health                    "*" = whole app over HTTPS

A missing or broken certificate, or a busy port, never stops the HTTP dashboard: the HTTPS
listener is skipped and the reason is logged.
"""
from __future__ import annotations

import asyncio
import logging
import os
import ssl
from typing import Iterable, Mapping

logger = logging.getLogger("https_listener")

DEFAULT_PATHS = "/api/sync/,/api/health"


def restrict_paths(app, prefixes: Iterable[str]):
    """ASGI wrapper: HTTP requests whose path starts with none of `prefixes` get 404."""
    allowed = tuple(p for p in (x.strip() for x in prefixes) if p)
    if "*" in allowed:
        return app

    async def wrapper(scope, receive, send):
        if scope["type"] in ("http", "websocket") and not scope.get("path", "").startswith(allowed):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            body = b'{"detail":"Not Found"}'
            await send({"type": "http.response.start", "status": 404,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        await app(scope, receive, send)

    return wrapper


def https_settings(env: Mapping[str, str] | None = None) -> dict | None:
    """Validated HTTPS settings from the environment, or None (HTTPS off / unusable)."""
    env = os.environ if env is None else env
    cert = (env.get("SSL_CERTFILE") or "").strip()
    key = (env.get("SSL_KEYFILE") or "").strip()
    if not cert and not key:
        return None
    if not cert or not key:
        logger.error("HTTPS off: set both SSL_CERTFILE and SSL_KEYFILE")
        return None
    password = env.get("SSL_KEYFILE_PASSWORD") or None
    try:
        port = int(env.get("HTTPS_PORT") or 443)
    except ValueError:
        logger.error("HTTPS off: HTTPS_PORT is not a number")
        return None
    try:
        ssl.create_default_context(ssl.Purpose.CLIENT_AUTH).load_cert_chain(cert, key, password)
    except (OSError, ssl.SSLError, ValueError) as exc:
        logger.error("HTTPS off: cannot load certificate %s / key %s: %s", cert, key, exc)
        return None
    paths = [p.strip() for p in (env.get("HTTPS_PATHS") or DEFAULT_PATHS).split(",") if p.strip()]
    return {"certfile": cert, "keyfile": key, "password": password, "port": port, "paths": paths}


def build_servers(app, host: str, http_port: int, https: dict | None, **common):
    """uvicorn Server objects: HTTP always, HTTPS when `https` is given. Ctrl+C stops all."""
    import uvicorn

    group: list = []

    class _Server(uvicorn.Server):
        def handle_exit(self, sig, frame):  # one signal stops every listener
            for s in group:
                uvicorn.Server.handle_exit(s, sig, frame)

    group.append(_Server(uvicorn.Config(app, host=host, port=http_port, **common)))
    if https:
        group.append(_Server(uvicorn.Config(
            restrict_paths(app, https["paths"]), host=host, port=https["port"],
            ssl_certfile=https["certfile"], ssl_keyfile=https["keyfile"],
            ssl_keyfile_password=https["password"], lifespan="off", **common)))
    return group


async def _serve_optional(server, label: str):
    try:
        await server.serve()
    except SystemExit:  # uvicorn exits when it cannot bind (port in use / no permission)
        logger.error("%s listener failed to start (port %s busy?) - HTTP keeps running",
                     label, server.config.port)


async def serve_all(servers) -> None:
    """Run the HTTP server and the optional HTTPS server together."""
    tasks = [servers[0].serve()] + [_serve_optional(s, "HTTPS") for s in servers[1:]]
    await asyncio.gather(*tasks)
