"""Authenticated same-origin dashboard. No arbitrary URLs, SQL or direct chapter writes."""

import hashlib
import json
import os
import re
import secrets
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.gzip import GZipMiddleware

ROOT = Path(__file__).resolve().parent
COOKIE = "__Secure-forge-session"
PREFIX = "/forge/"
STATIC = {
    "": "index.html",
    "app.js": "app.js",
    "workspace.js": "workspace.js",
    "antigravity.js": "antigravity.js",
    "workspace.css": "workspace.css",
    "production.js": "production.js",
    "rolling.js": "rolling.js",
    "insights.js": "insights.js",
    "providers.js":"providers.js",
    "studio.js": "studio.js",
    "studio.css": "studio.css",
    "style.css": "style.css",
    "river.svg": "river.svg",
    "mark.svg": "mark.svg",
}
READ = frozenset(
    "providers canvas status books chapter graph timeline review_queue card style recall jobs runs models ballot library reading map desk versions manuscript inspect".split()
)
WRITE = frozenset(
    "provider_models provider_edit notebook edit upload preview import index outline project keep pause cancel rule archive_rule propose withdraw score choose reveal halt configure performance".split()
)
BILLABLE = frozenset(
    ["create_task", "probe", "extract", "resume", "refine", "workshop", "serial", "audition", "reconcile"]
)
TTL = 8 * 3600
IDLE = 45 * 60


@dataclass
class Session:
    csrf: str
    created: float
    seen: float


class Access:
    def __init__(self, origin, verifier):
        u = urlsplit(origin)
        if u.scheme != "https" or not u.hostname or u.username or origin != "https://" + u.netloc:
            raise ValueError("Set PANEL_ORIGIN to an HTTPS origin without path or slash")
        if not re.fullmatch(r"[0-9a-f]{64}", verifier):
            raise ValueError("PANEL_LOGIN_SHA256 must verify a randomly generated 192-bit access key")
        self.origin = origin
        self.host = u.netloc.lower()
        self.verifier = verifier
        self.sessions = OrderedDict()
        self.failures = OrderedDict()
        self.global_failures = deque(maxlen=150)

    def authenticate(self, req):
        key = req.cookies.get(COOKIE, "")
        s = self.sessions.get(key)
        now = monotonic()
        if s and now < s.created + TTL and now < s.seen + IDLE:
            s.seen = now
            return s
        self.sessions.pop(key, None)
        return None

    def login(self, ip, code):
        now = monotonic()
        recent = self.failures.setdefault(ip, deque(maxlen=8))
        self.failures.move_to_end(ip)
        if len(self.failures) > 2048:
            self.failures.popitem(last=False)
        for q in (recent, self.global_failures):
            while q and q[0] < now - 300:
                q.popleft()
            if len(q) == q.maxlen:
                return error(429, "失败次数较多，请稍后再试")
        if not isinstance(code, str) or not secrets.compare_digest(
            hashlib.sha256(code.encode()).hexdigest(), self.verifier
        ):
            recent.append(now)
            self.global_failures.append(now)
            return error(401, "登录密钥不正确")
        self.failures.pop(ip, None)
        token = secrets.token_urlsafe(32)
        s = Session(secrets.token_urlsafe(24), now, now)
        self.sessions[token] = s
        if len(self.sessions) > 32:
            self.sessions.popitem(last=False)
        result = JSONResponse({"csrf": s.csrf})
        result.set_cookie(
            COOKIE, token, secure=True, httponly=True, samesite="strict", max_age=TTL, path=PREFIX
        )
        return result


def error(status, message):
    return JSONResponse({"detail": message}, status_code=status)


@asynccontextmanager
async def lifespan(app):
    app.state.access = Access(os.environ["PANEL_ORIGIN"], os.environ["PANEL_LOGIN_SHA256"])
    token = os.environ["FORGE_TOKEN"]
    if len(token) < 32:
        raise ValueError("invalid API credential")
    async with httpx.AsyncClient(
        base_url="http://api:8765",
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(290, connect=5),
        headers={"Authorization": "Bearer " + token},
    ) as client:
        app.state.api = client
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, openapi_url=None, redoc_url=None, redirect_slashes=False)


app.add_middleware(GZipMiddleware, minimum_size=1200, compresslevel=4)


@app.middleware("http")
async def guard(req: Request, call_next):
    access = app.state.access
    if req.headers.get("host", "").lower() != access.host:
        return error(403, "入口不受信任")
    if req.method == "POST":
        if req.headers.get("origin") != access.origin or req.headers.get("x-forge-panel") != "1":
            return error(403, "来源校验失败，请从面板重新发起")
        if req.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return error(415, "仅支持 JSON")
        size = req.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 8 or int(size) > 2_000_000:
            return error(413, "请分片上传")
    response = await call_next(req)
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            "Cache-Control": ("private, no-cache, must-revalidate"
                              if req.method == "GET" and req.url.path.removeprefix(PREFIX) in STATIC
                              and req.url.path != PREFIX and response.status_code in (200, 304)
                              else "private, no-store"),
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    return response


@app.get("/forge/")
async def home():
    return FileResponse(ROOT / "index.html")


@app.get("/forge/{name}")
async def asset(name: str, request: Request):
    if name == "session":
        s = app.state.access.authenticate(request)
        return {"csrf": s.csrf if s else ""}
    if name in STATIC:
        path = ROOT / STATIC[name]
        stat = path.stat()
        asset_response = FileResponse(path, stat_result=stat)
        tag = asset_response.headers["etag"]
        supplied = request.headers.get("if-none-match", "")
        if any(v.strip().removeprefix("W/") == tag for v in supplied.split(",")):
            return Response(status_code=304, headers={"ETag": tag, "Vary": "Accept-Encoding"})
        return asset_response
    return error(404, "页面不存在")


@app.post("/forge/{name}")
async def post(name: str, request: Request):
    access = app.state.access
    if name != "login":
        s = access.authenticate(request)
        if not s:
            return error(401, "登录已过期")
        if not secrets.compare_digest(s.csrf.encode(), request.headers.get("x-forge-csrf", "").encode()):
            return error(403, "页面已失效，请刷新")
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError
        json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
    except (ValueError, RecursionError, TypeError):
        return error(400, "请求格式无效")
    if name == "login":
        ip = request.headers.get("x-real-ip") or request.client.host
        return access.login(ip, data.get("code"))
    if name == "logout":
        access.sessions.pop(request.cookies[COOKIE], None)
        result = JSONResponse({"ok": True})
        result.delete_cookie(COOKIE, path=PREFIX, secure=True, httponly=True, samesite="strict")
        return result
    if name != "request":
        return error(404, "页面不存在")
    action = data.get("action")
    if not isinstance(action, str) or action not in READ | WRITE | BILLABLE:
        return error(403, "面板未开放此操作")
    if action in BILLABLE:
        if data.pop("confirm", False) is not True:
            return error(409, "请先确认模型费用")
        if action == "extract" and not all(k in data for k in ("start", "end", "origin")):
            return error(422, "请先限定提取章节")
    try:
        response = await app.state.api.post("/memory", json=data)
        if response.status_code in (404, 409, 422):
            return error(response.status_code, str(response.json().get("detail", "操作未完成"))[:620])
        if response.is_success:
            if response.headers.get("content-type", "").split(";")[0].strip() == "application/json":
                return Response(response.content, media_type="application/json")
            return JSONResponse(response.json())
    except (httpx.HTTPError, ValueError):
        pass
    return error(502, "无法连接记忆服务，请检查 N100")
