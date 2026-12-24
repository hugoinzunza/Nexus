"""Separate the public site from the private hub without a second service."""
import os
from pathlib import Path
from urllib.parse import urlencode, quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders

from core import auth, public_metrics

PUBLIC = {"nexux.cl", "www.nexux.cl"}
TRADING = "trading.nexux.cl"
ORIGIN = "https://" + TRADING
CALLBACK = "https://nexux.cl/auth/callback"
STATE_COOKIE = "__Host-nexux-login"
LOGIN_ASSETS = {"/login", "/auth/google", "/auth/callback", "/logout", "/legal",
                "/static/theme.js", "/static/theme.css", "/favicon.ico"}
SITE = StaticFiles(directory=Path(__file__).resolve().parents[1] / "public_site", html=True)


class DomainBoundary:
    def __init__(self, app, token_posts):
        self.app = app
        self.ingest = {f"/m/{slug}/api/{path}" for slug, path in token_posts}
        self.ingest.update({"/api/push/test", "/m/trading/api/manual_setup"})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        host = req.url.hostname
        path = scope["path"]
        read = req.method in ("GET", "HEAD")
        if host not in PUBLIC and host != TRADING:
            # Keep the desktop collector and local test suite independent of Railway.
            if host in {"localhost", "127.0.0.1", "::1", "testserver"} and not (
                os.getenv("RAILWAY_ENVIRONMENT_ID") or os.getenv("RAILWAY_SERVICE_ID")
            ):
                return await self.app(scope, receive, send)

        async def private_send(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "private, no-store"
                headers["X-Robots-Tag"] = "noindex, nofollow"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        async def respond(response):
            await response(scope, receive, private_send)

        if path == "/health" and read and host != TRADING:
            return await respond(JSONResponse({"ok": True}))
        if req.method == "POST" and path in self.ingest:
            # Existing collectors validate their own tokens inside the modules.
            return await self.app(scope, receive, private_send)
        if host in PUBLIC and req.method == "POST" and path in {"/request-review", "/activity"}:
            return await respond(await public_metrics.receive_post(Request(scope, receive)))
        if host in PUBLIC and read:
            if path == "/auth/callback":
                # Keep Google's registered redirect URI. Exchange the one-time
                # code only on the private host, with its host-only state cookie.
                params = {k: req.query_params[k] for k in ("code", "state", "error")
                          if k in req.query_params}
                return await respond(RedirectResponse(ORIGIN + path + "?" + urlencode(params), 303))
            if path in {"/login", "/inicio", "/account", "/admin", "/auth/google",
                        "/logout", "/legal"} or path.startswith("/m/"):
                if "/api/" in path:
                    return await respond(JSONResponse({"error": "private"}, 401))
                return await respond(RedirectResponse(ORIGIN + quote(path, safe="/") +
                    ("?" + req.url.query if req.url.query else ""), 307))
            if path == "/sw.js" or path.startswith("/static/icons/"):
                return await self.app(scope, receive, send)
            if path in {"/construye", "/construye/"}:
                return await respond(RedirectResponse("/", 308))
            if path == "/remodeling":
                return await respond(RedirectResponse("/remodeling/", 308))
            if path == "/favicon.ico":
                return await respond(RedirectResponse("/icon.svg", 302))
            try:
                return await SITE(scope, receive, send)
            except HTTPException as exc:
                return await respond(Response(status_code=exc.status_code))
        if host != TRADING:
            if path == "/" and read:
                return await respond(RedirectResponse("https://nexux.cl/", 302))
            return await respond(Response(status_code=404))
        if not auth.enabled():
            return await respond(Response("Private service unavailable", 503))
        if read and (path in LOGIN_ASSETS or path.startswith("/static/icons/")):
            return await self.app(scope, receive, private_send)
        user = await run_in_threadpool(auth.current_user, req)
        if not user or not user.get("uid"):
            if not read or "/api/" in path or path.startswith("/api/") or path == "/me":
                return await respond(JSONResponse({"error": "private"}, 401))
            dest = "/inicio" if path == "/" else path + ("?" + req.url.query if req.url.query else "")
            return await respond(RedirectResponse("/login?" + urlencode({"next": dest}), 303))
        if path == "/nexux-metrics":
            if not auth.is_admin(user) or req.method != 'GET':
                return await respond(Response(status_code=403))
            return await respond(await run_in_threadpool(public_metrics.dashboard))
        return await self.app(scope, receive, private_send)
