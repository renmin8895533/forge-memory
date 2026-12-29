"""Bounded parallel model requests. Validate and commit in source order."""

import hashlib
import json
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from psycopg.types.json import Jsonb

import archive_pg as pg
import atelier
import lore
import model_router as models
import roster
import story

BATCH = """以下 chapters 是互相隔离的原文。每个编号独立按上述格式处理，仅可从本编号取证，不可提前揭晓、补全、借用相邻章、合并同名人物或引用别章解释。引文必须逐字来自本编号某一个段落，不能跨行。每章分别给出一个完整对象，外层只交 {"chapters":[{"n":原编号,"result":本章对象}]}，不漏章不换号。"""


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fm_unit(
 job text references fm_job on delete cascade, chapter bigint references fm_chapter on delete cascade,
 part int, fingerprint text, data jsonb not null, primary key(job,chapter,part))""")


def settings(fact):
    x = (fact or {}).get("parallel", 1)
    b = (fact or {}).get("pack", 1)
    if type(x) != int or not 1 <= x <= 8:
        raise ValueError("并发数必须为 1 至 8")
    if type(b) != int or b not in (1, 2, 3):
        raise ValueError("合并章数须为 1 至 3")
    return dict(parallel=x, pack=b)


def todo(db, book, kind, p, job=''):
    if kind == "refine":
        return [
            (cid, n, True) for cid, n, _ in atelier.todo(db,book,p["start"],p["end"],p.get("reread",False),job)
        ]
    return db.execute(
        """select id,n,origin from fm_chapter where book=%s and origin=coalesce(%s::boolean,origin)
 and n between %s and %s and facts is null and not exists(select from fm_outline o where o.chapter=fm_chapter.id and o.preface) order by origin desc,n""",
        (book, p.get("origin"), p["start"], p.get("end") or 2147483647),
    ).fetchall()


def check(kind, unit, out, grouped=False):
    if not isinstance(out, dict):
        raise ValueError("模型未返回单章对象")
    if kind == "refine":
        data = atelier.detail(out, unit["payload"]["paragraphs"])
        if grouped and len(data["turns"]) != len(out["turns"]):
            raise ValueError("批次引文异常")
        return data
    values = out.get("facts")
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("缺少有效的记忆列表")
    if grouped:
        if not values:
            raise ValueError("空章需要单独核验")
        for raw in values:
            lore.validated(raw, unit["payload"]["text"])
    return out


def source(unit):
    d = unit["payload"]
    return d["text"] if "text" in d else "\n".join(d["paragraphs"].values())


def align(kind, group, answer):
    records = answer.get("chapters", [])
    if (
        not isinstance(records, list)
        or len(records) != len(group)
        or not all(isinstance(r, dict) and type(r.get("n")) == int for r in records)
    ):
        raise ValueError("未逐章对齐")
    lookup = {r["n"]: r.get("result") for r in records}
    if set(lookup) != {u["n"] for u in group}:
        raise ValueError("批次丢章或重复")
    return lookup


def independent(kind, group, lookup, u):
    d = check(kind, u, lookup[u["n"]], True)
    own = source(u)
    reported = json.dumps(d, ensure_ascii=False)
    # Cross-check unique identifiers, named objects, and verbatim leakage beyond citations.
    for v in group:
        if v is u:
            continue
        other = source(v)
        tags = [
            z.get(k)
            for z in lookup[v["n"]].get("facts", [])
            if isinstance(z, dict)
            for k in ("subject", "target")
        ]
        tags += [other[i : i + 8] for i in range(0, len(other) - 7, 2)]
        if any(
            isinstance(t, str)
            and len(t) >= 2
            and t in other
            and t not in own
            and t in reported
            for t in tags
        ):
            raise ValueError("检测到跨章借用")
    return d


def isolate(kind, group, answer):
    lookup = align(kind, group, answer)
    return [independent(kind, group, lookup, u) for u in group]


def save_units(job, group, checked, role="EXTRACT"):
    with pg.connect() as db:
        for u, data in zip(group, checked):
            db.execute(
                """insert into fm_unit values(%s,%s,%s,%s,%s) on conflict(job,chapter,part)
     do update set fingerprint=excluded.fingerprint,data=excluded.data""",
                (
                    job,
                    u["cid"],
                    u["part"],
                    u["sig"],
                    Jsonb(dict(model=models.selected().get(role) or models.selected()["EXTRACT"],data=data)),
                ),
            )


def issue(job, kind, group):
    role="REFINE" if kind=="refine" else "EXTRACT"
    ins = story.PROMPT if kind == "extract" else atelier.CLOSE
    roster.CHAPTER.set(group[0]["n"])
    if len(group) == 1:
        answer = models.chat(role, ins, group[0]["payload"])
        return save_units(job,group,[check(kind,group[0],answer)],role)
    retry = []
    try:
        answer = models.chat(
            role,
            ins + BATCH,
            {"chapters": [dict(n=u["n"], **u["payload"]) for u in group]},
        )
        lookup = align(kind, group, answer)
    except (ValueError, KeyError, TypeError, AttributeError, models.ModelError) as exc:
        from meter import Unresolved
        if isinstance(exc, Unresolved):
            raise
        if isinstance(exc, models.ModelError) and not re.search(
            "JSON|格式|上下文", str(exc)
        ):
            raise
        retry = [(u, "整批未对齐或输出截断") for u in group]
    else:
        ok, checked = [], []
        for u in group:
            try:
                result = independent(kind, group, lookup, u)
            except (ValueError, KeyError, TypeError, AttributeError):
                retry.append((u, "单章格式、引文或来源核验失败"))
            else:
                ok.append(u)
                checked.append(result)
        if ok:
            save_units(job,ok,checked,role)
    for u, reason in retry:
        with pg.connect() as db:
            updated = db.execute(
                """update fm_job set params=params||jsonb_build_object(
                'split_calls',coalesce((params->>'split_calls')::int,0)+1,
                'last_split',%s::text) where id=%s and status='running' returning id""",
                (f"序号 {u['n']} · {reason}", job),
            ).fetchone()
            if not updated:
                return
            db.execute(
                """insert into fm_step values(%s,%s,%s,%s) on conflict do nothing""",
                (
                    job,
                    u["n"],
                    "split-" + str(u["cid"]) + "-" + str(u["part"]),
                    Jsonb(dict(reason=reason)),
                ),
            )
        issue(job, kind, [u])


def units(db, book, job, kind, scope, *, window=None):
    out = []
    for cid, n, origin in scope:
        if kind == "refine":
            payloads = [dict(paragraphs=dict(atelier.excerpt(db, book, n)))]
        else:
            body = db.execute(
                "select body from fm_chapter where id=%s", (cid,)
            ).fetchone()[0]
            before = (window or story.ExtractionWindow(book)).before(db, origin, n)
            pending = [
                t["setup"]["subject"] for t in before["threads"] if not t["resolution"]
            ]
            chars = [
                {"name": p["name"], "aliases": p["aliases"][:5]}
                for p in before["people"].values()
                if any(x in body for x in [p["name"], *p["aliases"]])
            ]
            payloads = [
                dict(text=t, known=chars[-50:], open_threads=pending[-100:])
                for t in story.parts(body)
            ]
        for part, payload in enumerate(payloads):
            u = dict(
                cid=cid,
                n=n,
                origin=origin,
                part=part,
                payload=payload,
                parts=len(payloads),
            )
            u["sig"] = hashlib.sha256(source(u).encode()).hexdigest()
            u["ready"] = bool(
                db.execute(
                    "select 1 from fm_unit where job=%s and chapter=%s and part=%s and fingerprint=%s",
                    (job, cid, part, u["sig"]),
                ).fetchone()
            )
            out.append(u)
    return out


def commit(db, book, job, kind, items):
    cid, n, origin = (items[0][k] for k in ("cid", "n", "origin"))
    results = []
    for item in items:
        row = db.execute(
            "select data from fm_unit where job=%s and chapter=%s and part=%s and fingerprint=%s",
            (job, cid, item["part"], item["sig"]),
        ).fetchone()
        if not row:
            raise ValueError("前一章尚未完成")
        results.append(row[0])
    if kind == "refine":
        data = results[0]
        # Keep the old result until its replacement is validated and committed.
        prev=db.execute("select data,created from fm_close_read where chapter=%s for update",(cid,)).fetchone()
        if prev and not db.execute("select 1 from fm_job where id=%s and params->>'reread'='true'",(job,)).fetchone():
            return
        marker=db.execute("insert into fm_step values(%s,%s,'read-saved',%s) on conflict do nothing returning n",
            (job,n,Jsonb(dict(previous=prev[0] if prev else None,created=prev[1].isoformat() if prev else None)))).fetchone()
        if marker:
            db.execute("""insert into fm_close_read(chapter,data) values(%s,%s)
               on conflict(chapter) do update set data=excluded.data,created=now()""",(cid,Jsonb(dict(data["data"],model=data["model"]))))
    else:
        # Earlier members of this batch may have introduced or closed a thread.
        # Recheck only the ordered thread ledger, never rebuild the whole graph.
        if origin:
            import canon
            canon.sync(db, book, n - 1)
        needs_threads = any(isinstance(raw, dict) and raw.get("kind") in ("发展","回收")
                            for result in results for raw in result["data"]["facts"])
        pending = story.pending_threads(db, book, origin, n) if needs_threads else []
        accepted = []
        for item, data in zip(items, results):
            values = data["data"]["facts"]
            count = 0
            for raw in values:
                try:
                    fact = lore.validated(raw, source(item), pending)
                except ValueError as e:
                    story._candidate(db, cid, raw, str(e))
                    continue
                if fact["kind"] == "伏笔" and fact["subject"] not in pending:
                    pending.append(fact["subject"])
                if fact["kind"] == "回收":
                    pending.remove(fact["subject"])
                lore.add_fact(accepted, fact)
                count += 1
            if values and not count:
                db.execute(
                    "delete from fm_unit where job=%s and chapter=%s and part=%s",
                    (job, cid, item["part"]),
                )
                db.commit()
                raise ValueError(f"第 {n} 章引文不通过，请复核，恢复时重试本章")
        db.execute(
            "update fm_chapter set facts=%s,revision=revision+1 where id=%s and facts is null",
            (Jsonb(accepted), cid),
        )
        db.execute("delete from fm_chunk where chapter=%s", (cid,))
    db.execute("delete from fm_unit where job=%s and chapter=%s", (job, cid))


def packs(items, size):
    group = []
    for u in items:
        if u["ready"]:
            continue
        if group and (
            len(group) >= size
            or u["parts"] > 1
            or group[-1]["parts"] > 1
            or u["origin"] != group[-1]["origin"]
            or u["n"] != group[-1]["n"] + 1
            or sum(len(source(v)) for v in group) + len(source(u)) > 12000
        ):
            yield group
            group = []
        group.append(u)
    if group:
        yield group


def run(db, book, job, kind, params, progress):
    width, pack = params["parallel"], params["pack"]
    if kind == "refine":
        pack = min(pack, 2)
    locked = db.execute(
        "SELECT pg_try_advisory_lock(2048,hashtext(%s))", (book,)
    ).fetchone()[0]
    if not locked:
        raise ValueError("本书有另一个任务正在提取")
    try:
        scope = todo(db,book,kind,params,job)
        window = story.ExtractionWindow(book) if kind == "extract" else None
        count = 0
        with ThreadPoolExecutor(max_workers=width) as pool:
            for i in range(0, len(scope), width * pack):
                progress(count)
                todo_items = units(db, book, job, kind, scope[i : i + width * pack], window=window)
                db.commit()
                groups = list(packs(todo_items, pack))
                for j in range(0, len(groups), width):
                    progress(count)
                    futures = [
                        pool.submit(copy_context().run, issue, job, kind, g)
                        for g in groups[j : j + width]
                    ]
                    for f in futures:
                        f.result()
                progress(count)
                by_chapter = defaultdict(list)
                for u in todo_items:
                    by_chapter[u["cid"]].append(u)
                for items in by_chapter.values():
                    commit(db, book, job, kind, items)
                    count += 1
                    progress(count)
    finally:
        if db.info.transaction_status.name == "INERROR":
            db.rollback()
        db.execute("SELECT pg_advisory_unlock(2048,hashtext(%s))", (book,))
