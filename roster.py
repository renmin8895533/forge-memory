"""Public model metadata, per-book overrides and accounting. No URL or secret in API results."""

import os, json, math
import studio_policy as policy
import agy_link
from pathlib import Path
from contextvars import ContextVar
from psycopg.types.json import Jsonb

SETTINGS = ContextVar("book_settings", default={})
CHAPTER = ContextVar("current_chapter", default=None)
EXTRA = {"REFINE":"EXTRACT", "STYLE": "REVIEW", "READER": "REVIEW", "REVISE": "WRITE", "CHIEF": "REVIEW"}
EFFORTS = ("off", "none", "minimal", "low", "medium", "high", "xhigh", "max")


def bundle():
    import provider_store
    return provider_store.merged(original_bundle())


def original_bundle():
    path = os.getenv("FORGE_NATIVE_ROUTES")
    if not path:
        return {}
    f = Path(path).with_name("dsh.json")
    if not f.exists():
        return {}
    try:
        if f.stat().st_mode & 0o077:
            raise ValueError
        data = json.loads(f.read_text("utf-8"))
        if not isinstance(data["catalog"], dict) or not isinstance(data["routes"], dict):
            raise ValueError
        return data
    except (ValueError, OSError, KeyError, TypeError):
        raise ValueError("DSH 目录或文件权限异常") from None


def init(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS fm_system(name text primary key,value jsonb not null);
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS cache_hits int;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS tariff_band text;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS notice boolean DEFAULT false;
    CREATE TABLE IF NOT EXISTS fm_options(book text primary key,data jsonb NOT NULL);
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS chapter int;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS input_tokens int;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS output_tokens int;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS amount numeric;
    ALTER TABLE fm_calls ADD COLUMN IF NOT EXISTS allowance numeric;
    CREATE INDEX IF NOT EXISTS fm_usage ON fm_calls(book,started DESC);
    """)


def load(db, book):
    row = db.execute("SELECT data FROM fm_options WHERE book=%s", (book,)).fetchone()
    defaults=policy.setting(db).get("options", {})
    return {**defaults, **(row[0] if row else {})}


def public(db, book, names):
    meta = {**bundle().get("catalog", {}), **agy_link.CATALOG}
    catalog = {}
    for alias in names:
        item = meta.get(alias, {})
        catalog[alias] = {
            k: item[k]
            for k in ("provider", "display", "label", "protocol", "context", "output", "efforts")
            if k in item
        }
    return dict(catalog=catalog, settings=load(db, book))


def supported_efforts(alias, meta):
    levels = meta.get("efforts") or ()
    return levels if alias.startswith(agy_link.PREFIX) else levels or EFFORTS


def save(db, book, data, names):
    if not isinstance(data, dict) or set(data) - {"profiles", "daily", "fallback", "daily_cost", "genre", "role_efforts", "memory_mode", "cache_prefix"}:
        raise ValueError("设置字段无效")
    row=db.execute("select data from fm_options where book=%s",(book,)).fetchone()
    result = row[0] if row else {}
    catalog = {**bundle().get("catalog", {}), **agy_link.CATALOG}
    if "role_efforts" in data:
        roles=data["role_efforts"]
        if not isinstance(roles,dict) or set(roles)-{"EXTRACT","PLAN","WRITE","REVIEW",*EXTRA}:raise ValueError("未知角色")
        for v in roles.values():
            if not isinstance(v,dict) or set(v)!={"model","effort"} or not isinstance(v["model"],str) or v["model"] not in names or v["effort"] not in EFFORTS or v["effort"] not in supported_efforts(v["model"], catalog.get(v["model"], {})):raise ValueError("角色思考档位不受支持")
        # An unavailable desktop choice is read-only until the account offers
        # it again. Saving other roles must not silently delete its override.
        missing = {r: v for r, v in result.get("role_efforts", {}).items() if r not in roles
                   and v.get("model", "").startswith(agy_link.PREFIX) and v["model"] not in names}
        if missing:
            current = db.execute("select choices from fm_route where book=%s", (book,)).fetchone()
            if current:
                roles = {**roles, **{r:v for r,v in missing.items() if current[0].get(r) == v["model"]}}
        result["role_efforts"]=roles
    if "memory_mode" in data:
        if data["memory_mode"] not in ("auto","excerpt","memory","compact"):raise ValueError("未知记忆策略")
        result["memory_mode"]=data["memory_mode"]
    if "cache_prefix" in data:
        if type(data["cache_prefix"])!=bool:raise ValueError("缓存设置无效")
        result["cache_prefix"]=data["cache_prefix"]
    if not isinstance(data.get("profiles", {}), dict):
        raise ValueError("参数须为对象")
    for name, params in data.get("profiles", {}).items():
        if name not in names or not isinstance(params, dict):
            raise ValueError("未知模型")
        item = catalog.get(name, {})
        allowed = {
            "context": (1024, 4000000),
            "output": (128, 512000),
            "temperature": (0, 2),
            "input_price": (0, 1000000),
            "cache_price": (0, 1000000),
            "output_price": (0, 1000000),
        }
        clean = {}
        for k, v in params.items():
            if v is None or v == "":
                continue
            if name in agy_link.CATALOG and k in ("output","temperature"):
                raise ValueError("Antigravity 由官方客户端决定温度和输出长度")
            if k == "effort":
                if v not in EFFORTS or v not in supported_efforts(name, item):
                    raise ValueError("不支持的思考强度")
            elif k in allowed:
                low, high = allowed[k]
                if k in ("context", "output"):
                    high = min(high, item.get(k) or high)
                    if type(v) != int:
                        raise ValueError("Token 限额须为整数")
                if type(v) not in (int, float) or not low <= v <= high:
                    raise ValueError(f"{k} 超出范围 {low}–{high}")
            else:
                raise ValueError("不支持的模型参数")
            clean[k] = v
        if clean.get("output", 0) >= (clean.get("context") or item.get("context") or 4000000):
            raise ValueError("输出上限必须小于上下文")
        result.setdefault("profiles", {})[name] = clean
    if "fallback" in data:
        f = data["fallback"]
        if not isinstance(f, dict) or any(
            not isinstance(v, str) or k not in names or v not in names or v == k
            or k in agy_link.CATALOG or v in agy_link.CATALOG for k, v in f.items()
        ):
            raise ValueError("备用模型须不同")
        result["fallback"] = f
    for k in ("daily", "daily_cost"):
        if k in data:
            if (
                type(data[k]) not in (float, int)
                or not 0 <= data[k] <= 1e7
                or (k == "daily" and type(data[k]) != int)
            ):
                raise ValueError("请检查每日预算")
            result[k] = data[k]
    if "genre" in data:
        if not isinstance(data["genre"], str) or len(data["genre"]) > 36:
            raise ValueError("类型名过长")
        result["genre"] = data["genre"].strip()
    db.execute(
        "INSERT INTO fm_options VALUES(%s,%s) ON CONFLICT(book) DO UPDATE SET data=excluded.data",
        (book, Jsonb(result)),
    )


def tune(task, role=None):
    profile = SETTINGS.get().get("profiles", {}).get(task.model, {})
    meta = bundle().get("catalog", {}).get(task.model, {})
    specific=SETTINGS.get().get('role_efforts',{}).get(role,{})
    task.settings = {**profile,'effort':specific['effort']} if specific.get('model')==task.model else profile
    context = profile.get("context") or meta.get("context")
    output = profile.get("output") or task.max_tokens
    if meta.get("output"):
        output = min(output, meta["output"])
    # Explicit window is a conservative admission limit, never truncate the source silently.
    if context:
        room = context - math.ceil(len((task.system + task.prompt).encode()) / 2) - 128
        if room < 128:
            raise ValueError("输入超出模型上下文预算，请缩短素材或调高上下文")
        output = min(room, output)
    task.max_tokens = output


def cost(profile, a, b, hits=None):
    if a is not None and b is not None and all(k in profile for k in ("input_price", "output_price")):
        discount=(profile["input_price"]-profile.get("cache_price",profile["input_price"]))*(hits or 0)
        return (profile["input_price"] * a + profile["output_price"] * b - discount) / 1_000_000
    return None


def enforce(db, book, model, task=None):
    opts = load(db, book)
    if not (opts.get("daily") or opts.get("daily_cost")):
        return
    count, spent = db.execute(
        """SELECT count(*),coalesce(sum(coalesce(amount,allowance)),0) FROM fm_calls WHERE book=%s
          AND started>=date_trunc('day',now() AT TIME ZONE 'Asia/Shanghai') AT TIME ZONE 'Asia/Shanghai'""",
        (book,),
    ).fetchone()
    if opts.get("daily") and count >= opts["daily"]:
        raise ValueError("本书今日请求已达上限")
    if opts.get("daily_cost"):
        if cost(opts.get("profiles", {}).get(model, {}), 0, 0) is None:
            raise ValueError("已设置费用上限，需先设置模型单价")
        if task is None:
            raise ValueError("缺少模型费用估算参数")
        estimate = cost(
            opts["profiles"][model], len((task.system + task.prompt).encode()) + 128, task.max_tokens
        )
        if float(spent) + estimate > opts["daily_cost"]:
            raise ValueError("本书今日剩余预算不足，请调整输出上限或费用预算")
        return estimate
