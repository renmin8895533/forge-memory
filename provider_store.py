"""Server-only overrides for the operator's OpenAI-compatible provider catalogue."""

import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
from urllib.parse import urlsplit

import httpx

LOCK = threading.RLock()
PROTOCOLS = {"openai-completions": "/chat/completions", "openai-responses": "/responses"}
EFFORTS = ("off", "none", "minimal", "low", "medium", "high", "xhigh", "max")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}")
MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_:./-]{0,123}")


def location():
    folder = os.getenv("FORGE_PROVIDER_HOME")
    return Path(folder) / "providers.json" if folder else None


def saved():
    p = location()
    if not p or not p.exists():
        return {}
    try:
        if p.is_symlink() or (os.name == "posix" and p.stat().st_mode & 0o077):
            raise ValueError
        value = json.loads(p.read_bytes())
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, TypeError, OSError):
        raise ValueError("通道配置无法读取，请检查服务端权限和文件") from None


def revision(source, custom):
    # Keep the version independent of secret material returned to the client.
    path = location()
    version = path.stat().st_mtime_ns if path and path.is_file() else 0
    dsh = Path(os.environ.get("FORGE_NATIVE_ROUTES", "models.json")).with_name("dsh.json")
    return hashlib.sha256(
        str(
            (
                version,
                dsh.stat().st_mtime_ns if dsh.is_file() else 0,
                sorted(source.get("catalog", {})),
                sorted(custom),
            )
        ).encode()
    ).hexdigest()


def imported(source):
    providers = {}
    routes = source.get("routes", {})
    for alias, meta in source.get("catalog", {}).items():
        key = meta.get("provider", alias.partition("/")[0])
        ref = routes.get(alias)
        api = meta.get("protocol", "")
        endpoint = ref.get("url", "") if ref else ""
        suffix = PROTOCOLS.get(api)
        editable = bool(suffix and endpoint.endswith(suffix) and key != "openai-codex")
        base = endpoint[: -len(suffix)] if editable else ""
        p = providers.setdefault(
            key,
            dict(
                id=key,
                name=meta.get("display") or key,
                base=base,
                api=api,
                models=[],
                secret=ref["key"] if ref else "",
                locked=not editable,
            ),
        )
        if not editable or p["base"] != base or api != p["api"] or ref["key"] != p["secret"]:
            p["locked"] = True
        p["models"].append(
            dict(
                alias=alias,
                model=ref["model"] if ref else alias.partition("/")[2],
                label=meta.get("label") or alias,
                context=meta.get("context"),
                output=meta.get("output"),
                efforts=meta.get("efforts") or [],
            )
        )
    return providers


def visible(names):
    """A removed DSH alias must not fall back to an older env or models.json entry."""
    current = saved()
    if not current:
        return list(names)
    allowed = {k: {m["alias"] for m in v.get("models", ())} for k, v in current.items()}
    return [n for n in names if n.partition("/")[0] not in allowed or n in allowed[n.partition("/")[0]]]


def trusted_proxy(host, port):
    # Trust is set by the operator on disk, never by a provider edited in the panel.
    import roster

    for route in roster.original_bundle().get("routes", {}).values():
        u = urlsplit(route.get("url", ""))
        if u.scheme == "https" and (u.hostname, u.port or 443) == (host, port):
            return True
    extra = os.getenv("FORGE_PROXY_HTTPS_HOSTS", "")
    return port == 443 and host in {h.strip().lower() for h in extra.split(",") if h.strip()}


def proxy_v4(ips):
    net = ipaddress.ip_network("198.18.0.0/15")
    dual = ipaddress.ip_network("fc00::/64")
    addrs = [ipaddress.ip_address(ip) for ip in ips]
    if not all(a in net or a in dual for a in addrs):
        return []
    return [str(a) for a in addrs if a in net]


def destination(url):
    u = urlsplit(url)
    ip = addresses(u.hostname, u.port or 443)[0]
    return httpx.URL(url).copy_with(host=ip), u.netloc, {"sni_hostname": u.hostname}


def remote_list(base, key):
    url, host, extensions = destination(base + "/models")
    headers = {
        "Host": host,
        "Authorization": "Bearer " + key,
        "Accept": "application/json",
        "Accept-Encoding": "identity",
    }
    try:
        with httpx.Client(
            timeout=httpx.Timeout(15, connect=6), follow_redirects=False, trust_env=False
        ) as client:
            with client.stream("GET", url, headers=headers, extensions=extensions) as r:
                if r.status_code in (401, 403):
                    raise ValueError("供应商拒绝访问，请检查密钥及模型列表权限")
                if r.status_code == 429:
                    raise ValueError("模型列表请求过于频繁，请稍后重试")
                if r.status_code in (404, 405):
                    raise ValueError("未提供 /models 接口，请检查根地址或手动录入")
                if not r.is_success:
                    raise ValueError(f"获取模型列表失败（HTTP {r.status_code}），可手动录入")
                body = bytearray()
                for chunk in r.iter_bytes(chunk_size=32768):
                    body.extend(chunk)
                    if len(body) > 4_000_000:
                        raise ValueError("返回的模型列表过大，可改为手动录入")
        try:
            return json.loads(body)
        except (ValueError, RecursionError, UnicodeError):
            raise ValueError("模型列表格式无法识别，请检查根地址或手动录入") from None
    except httpx.HTTPError:
        raise ValueError("无法连接模型列表，请检查域名、HTTPS 证书和网络") from None


def public_models(data, key):
    entries = data.get("data", data.get("models")) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ValueError("没有识别到模型列表，请检查根地址或手动录入")
    rows = {}
    for item in entries:
        if isinstance(item, str):
            item = {"id": item}
        if not isinstance(item, dict):
            continue
        mid = item.get("id") or item.get("model") or item.get("name")
        if not isinstance(mid, str) or not MODEL.fullmatch(mid) or key in mid or mid in rows:
            continue
        ctx = item.get("context_length") or item.get("context_window")
        if type(ctx) != int or not 1024 <= ctx <= 4000000:
            ctx = None
        out = item.get("max_output_tokens")
        if type(out) != int or not 128 <= out <= 512000 or (ctx and out >= ctx):
            out = None
        rows[mid] = {"model": mid, "context": ctx, "output": out}
    if not rows:
        raise ValueError("该密钥没有可识别的可用模型，可以手动录入 ID")
    return {"models": [rows[k] for k in sorted(rows, key=str.casefold)[:2500]], "total": len(rows)}


def check_revision(data, source, custom):
    if not isinstance(data.get("version"), str) or not hmac.compare_digest(
        data["version"].encode(), revision(source, custom).encode()
    ):
        raise ValueError("其他会话已修改通道，请刷新后重试")


def credential(data, old, default):
    if old and (old.get("removed") or old.get("locked")) or default and default.get("locked"):
        raise ValueError("已移除或由登录环境管理的供应商无法调用此接口")
    api = data.get("api")
    if not isinstance(api, str) or api not in PROTOCOLS:
        raise ValueError("不支持的接口协议")
    base = clean_base(data.get("base"), api)
    secret = data.get("secret") or ""
    same = bool(old and (base, api) == (old["base"], old["api"]))
    inherited = default and (base, api) == (default["base"], default["api"])
    if secret:
        if not isinstance(secret, str) or not re.fullmatch(r"[!-~]{4,4096}", secret):
            raise ValueError("密钥格式无效")
    elif not same or not (old.get("secret") or inherited and default.get("secret")):
        raise ValueError("新增通道或变更地址、协议时，必须重新输入密钥")
    stored = secret or ("" if old is default else old.get("secret", ""))
    return base, api, stored, same


def discover(source, uid, data):
    """One non-generating, authenticated request. No secret, URL or raw gateway response leaves here."""
    if not location() or not isinstance(data, dict):
        raise ValueError("请检查供应商配置和可写密钥目录")
    with LOCK:
        custom = saved()
        check_revision(data, source, custom)
        default = imported(source).get(uid)
        old = custom.get(uid, default)
        base, _, local, _ = credential(data, old, default)
        key = local or default["secret"]
    return public_models(remote_list(base, key), key)


def merged(source):
    custom = saved()
    if not custom:
        return source
    cat = dict(source.get("catalog", {}))
    routes = dict(source.get("routes", {}))
    originals = imported(source)
    for uid, p in custom.items():
        old = originals.get(uid)
        if uid == "openai-codex" or (old and old["locked"]):
            raise ValueError("官方与桥接通道由登录环境管理")
        for alias, meta in list(cat.items()):
            if meta.get("provider", alias.partition("/")[0]) == uid:
                del cat[alias]
                routes.pop(alias, None)
        if p.get("removed"):
            continue
        same = old and (p["base"], p["api"]) == (old["base"], old["api"])
        secret = p.get("secret") or (old["secret"] if same else "")
        if not secret:
            raise ValueError("通道来源已变化，需在模型管理中重设密钥")
        for item in p["models"]:
            alias = item["alias"]
            cat[alias] = dict(
                provider=uid,
                display=p["name"],
                protocol=p["api"],
                **{k: item[k] for k in ("label", "context", "output", "efforts")},
            )
            routes[alias] = dict(
                model=item["model"], url=p["base"] + PROTOCOLS[p["api"]], key=secret, managed=not bool(same)
            )
    return dict(catalog=cat, routes=routes)


def describe(source):
    with LOCK:
        custom = saved()
        initial = imported(source)
        result = []
        removed = []
        for uid, p in {**initial, **custom}.items():
            if p.get("removed"):
                if uid in initial:
                    removed.append(dict(id=uid, name=initial[uid]["name"]))
                continue
            secret = p.get("secret")
            # No part of a key, fingerprint or connection credential is serialised.
            result.append(
                dict(
                    id=uid,
                    name=p["name"],
                    api=p["api"],
                    base=p["base"],
                    models=p["models"],
                    locked=p.get("locked", False),
                    imported=uid in initial,
                    modified=uid in custom,
                    local_key=bool(secret and uid in custom),
                )
            )
        return dict(
            items=result, removed=removed, revision=revision(source, custom), writable=bool(location())
        )


def clean_base(value, protocol):
    if not isinstance(value, str) or len(value) > 300 or not value.isascii():
        raise ValueError("请填写 HTTPS 接口根地址")
    if not re.fullmatch(r"https://[A-Za-z0-9.:\-]+(?:/[A-Za-z0-9._~/-]*)?", value):
        raise ValueError("仅允许 HTTPS 根地址，不能带凭据、参数或片段")
    try:
        u = urlsplit(value)
        port = u.port or 443
    except ValueError:
        raise ValueError("地址端口无效") from None
    host = (u.hostname or "").lower()
    if (
        not host
        or "." not in host
        or any(not re.fullmatch("[a-z0-9-]{1,63}", s) for s in host.split("."))
        or host.endswith((".localhost", ".internal", ".local", ".lan", ".home.arpa"))
        or u.port == 0
    ):
        raise ValueError("请使用公开域名")
    if any(x in (".", "..") for x in u.path.split("/")) or "//" in u.path:
        raise ValueError("无效接口路径")
    path = u.path.rstrip("/").removesuffix("/models")
    for api, suffix in PROTOCOLS.items():
        if path.endswith(suffix):
            if api != protocol:
                raise ValueError("协议与接口路径不符")
            path = path[: -len(suffix)]
    if host.replace(".", "").isdigit() and not public_ip(host):
        raise ValueError("不支持内网地址")
    return "https://" + host + (":" + str(port) if port != 443 else "") + path


def public_ip(v):
    try:
        a = ipaddress.ip_address(v)
    except ValueError:
        return False
    if a.version == 6 and (
        a.ipv4_mapped or a.sixtofour or a.teredo or a in ipaddress.ip_network("64:ff9b::/96")
    ):
        return False
    return a.is_global and not (
        a.is_multicast or a.is_unspecified or a.is_reserved or a.is_loopback or a.is_link_local
    )


def addresses(host, port):
    try:
        ips = list(dict.fromkeys(x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except OSError:
        raise ValueError("无法解析该提供商的域名") from None
    if not ips or not all(public_ip(ip) for ip in ips):
        fake = proxy_v4(ips)
        if fake and trusted_proxy(host, port):
            return fake
        if fake:
            raise ValueError(
                "此域名被代理解析为虚拟 IP。请将域名加入服务器受信代理列表，或为该域名启用真实 DNS"
            )
        raise ValueError("仅允许公开网络的 HTTPS 服务")
    return sorted(ips, key=lambda x: ":" in x)


def response_stream(response):
    """A truncated stream must never be interpreted as a completed draft."""
    if not response.is_success or "text/event-stream" not in response.headers.get("content-type", ""):
        response.read()
        return response
    parts = []
    for line in response.iter_lines():
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        event = json.loads(raw)
        kind = event.get("type")
        if kind in ("response.failed", "response.incomplete", "error"):
            break
        if kind == "response.output_text.delta":
            parts.append(event.get("delta", ""))
        if kind == "response.completed":
            data = event["response"]
            if data.get("status", "completed") != "completed":
                break
            if parts and not any(
                p.get("type") == "output_text"
                for item in data.get("output") or []
                for p in item.get("content", [])
            ):
                data["output"] = [dict(content=[dict(type="output_text", text="".join(parts))])]
            return httpx.Response(200, json=data)
    return httpx.Response(502, text="Model stream did not complete")


def post(url, headers, payload):
    # Connect only to a previously checked address. Retain host and SNI for TLS validation.
    dst, host, extensions = destination(url)
    streamed = "input" in payload and (
        payload.get("model") in {"gemini-4-neon", "gemini-4-hydrogen"}
        or str(payload.get("model", "")).startswith("gpt-6.")
    )
    with httpx.Client(timeout=900 if streamed else 300, follow_redirects=False, trust_env=False) as client:
        if streamed:
            with client.stream(
                "POST",
                dst,
                headers={**headers, "Host": host, "Accept": "text/event-stream"},
                json=dict(payload, stream=True),
                extensions=extensions,
            ) as result:
                return response_stream(result)
        return client.post(dst, headers={**headers, "Host": host}, json=payload, extensions=extensions)


def label(v, limit=80):
    if not isinstance(v, str) or not 0 < len(v.strip()) <= limit or not v.isprintable():
        raise ValueError("名称为空、含控制字符或过长")
    return v.strip()


def normalize(uid, data, old, default=None):
    if (
        not isinstance(uid, str)
        or not ID.fullmatch(uid)
        or uid in ("openai-codex", "antigravity", "constructor", "prototype")
    ):
        raise ValueError("标识用英文、数字、短横线或点，开头须为字母或数字")
    base, api, stored, same = credential(data, old, default)
    models = data.get("models")
    if not isinstance(models, list) or not 1 <= len(models) <= 64:
        raise ValueError("提供商需要 1 至 64 个模型")
    result = []
    aliases = set()
    for model in models:
        if not isinstance(model, dict):
            raise ValueError("模型格式无效")
        mid = label(model.get("model"), 124)
        alias = model.get("alias") or uid + "/" + mid
        if (
            not MODEL.fullmatch(mid)
            or not isinstance(alias, str)
            or len(alias) > 160
            or not alias.startswith(uid + "/")
            or not MODEL.fullmatch(alias[len(uid) + 1 :])
            or alias in aliases
        ):
            raise ValueError("模型 ID 无效、过长或重复")
        aliases.add(alias)
        ctx = model.get("context") or None
        out = model.get("output") or None
        if ctx is not None and (type(ctx) != int or not 1024 <= ctx <= 4000000):
            raise ValueError("请检查上下文上限")
        if out is not None and (type(out) != int or not 128 <= out <= 512000 or ctx and out >= ctx):
            raise ValueError("请检查输出上限")
        efforts = model.get("efforts", [])
        if not isinstance(efforts, list) or any(v not in EFFORTS for v in efforts):
            raise ValueError("请检查推理档位")
        result.append(
            dict(
                alias=alias,
                model=mid,
                label=label(model.get("label") or mid, 124),
                context=ctx,
                output=out,
                efforts=list(dict.fromkeys(efforts)),
            )
        )
    if not same:
        addresses(urlsplit(base).hostname, urlsplit(base).port or 443)
    return dict(
        id=uid,
        name=label(data.get("name")),
        api=api,
        base=base,
        models=result,
        secret=stored,
    )


def persist(p, custom):
    p.parent.mkdir(mode=0o700, exist_ok=True)
    if p.parent.is_symlink() or p.is_symlink():
        raise ValueError("密钥目录无效")
    with tempfile.NamedTemporaryFile(mode="w", dir=p.parent, encoding="utf8", delete=False) as tmp:
        json.dump(custom, tmp, ensure_ascii=False)
        tmp.flush()
        os.fsync(tmp.fileno())
    path = Path(tmp.name)
    try:
        path.chmod(0o600)
        os.replace(path, p)
    finally:
        path.unlink(missing_ok=True)


def update(db, source, uid, op, data):
    p = location()
    if not p:
        raise ValueError("没有配置可写密钥目录")
    if not isinstance(data, dict):
        raise ValueError("请检查参数")
    with LOCK:
        all_saved = saved()
        check_revision(data, source, all_saved)
        default = imported(source).get(uid)
        current = all_saved.get(uid, default)
        if default and default["locked"]:
            raise ValueError("此通道由官方登录或桥接管理")
        if op == "remove":
            if not current or current.get("removed"):
                raise ValueError("提供商已经移除")
            if default:
                all_saved[uid] = {"id": uid, "removed": True}
            else:
                all_saved.pop(uid)
            result = None
        elif op == "undo":
            if uid not in all_saved or not default:
                raise ValueError("没有可还原的 DSH 配置")
            all_saved.pop(uid)
            result = default
        else:
            if op not in ("add", "replace") or (op == "add") == bool(current):
                raise ValueError("提供商已存在或已移除")
            result = normalize(uid, data, current, default)
            all_saved[uid] = result
        removed = {m["alias"] for m in (current or {}).get("models", [])} - {
            m["alias"] for m in (result or {}).get("models", [])
        }
        if removed:

            def uses(x):
                if isinstance(x, dict):
                    return any(k in removed or uses(v) for k, v in x.items())
                if isinstance(x, list):
                    return any(uses(v) for v in x)
                return isinstance(x, str) and x in removed

            if any(
                uses(r[0])
                for r in db.execute("""
                SELECT choices FROM fm_route UNION ALL SELECT data->'fallback' FROM fm_options
                UNION ALL SELECT value->'routes' FROM fm_system WHERE name='studio_defaults'
                UNION ALL SELECT params FROM fm_job WHERE status in ('running','queued','pausing','paused')""")
            ):
                raise ValueError(
                    "有书库或任务正在使用这些模型，请先更换角色分工、候选和备用路由，或结束相关任务"
                )
        if db.execute(
            "select 1 from fm_calls where outcome='started' and started>now()-interval '30 minutes' and split_part(model,'/',1)=%s limit 1",
            (uid,),
        ).fetchone():
            raise ValueError("该提供商有请求进行中，请在请求结束后保存")
        persist(p, all_saved)
    return dict(ok=True)
