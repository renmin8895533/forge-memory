"""Forge Memory API for one trusted user. Keep behind SSH or TLS."""

import os
import secrets
import time
from contextlib import asynccontextmanager
from threading import Event, Thread
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StrictInt

import archive_pg as pg
import atelier
import batch
import continuity
import hosted
import hub, roster, vault
import jobs
import chapter_work
import lore
import manuscript
import model_router as models
import agy_link
import reading
import speed
import story
import writing

VERSION = "2.2.1"


@asynccontextmanager
async def lifespan(app):
    if len(os.environ.get("FORGE_TOKEN", "")) < 32:
        raise RuntimeError("FORGE_TOKEN requires at least 32 characters")
    import readviews
    readviews.clear()
    with pg.connect() as db:
        pg.init(db)
        speed.init(db)
        agy_link.set_catalog(hub.system(db, "agy_models", []))
        models.agy_relay = models.Relay(google=True)
    worker = jobs.Worker() if os.getenv("FORGE_WORKER", "1") == "1" else None
    stop = Event()
    reaper = Thread(target=speed.maintain, args=(stop,), daemon=True, name="forge-idle")
    reaper.start()
    snapshots = Thread(target=vault.maintain, args=(stop,), daemon=True)
    if worker:
        snapshots.start()
    if worker:
        worker.start()
    try:
        yield
    finally:
        stop.set()
        reaper.join(timeout=2)
        if worker:
            worker.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request, call_next):
    expected = "Bearer " + os.environ["FORGE_TOKEN"]
    if not secrets.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
        return JSONResponse({"detail": "身份认证失败"}, status_code=401)
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 9 or int(size) > 5_000_000:
            return JSONResponse({"detail": "请使用分片上传"}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(_, exc):
    fields = [".".join(map(str, e["loc"])) for e in exc.errors()[:4]]
    return JSONResponse({"detail": "请检查请求参数 " + ", ".join(fields)}, status_code=422)


@app.exception_handler(ValueError)
async def bad_request(_, exc):
    return JSONResponse({"detail": str(exc)[:600]}, status_code=422)


@app.exception_handler(LookupError)
async def missing(_, exc):
    return JSONResponse({"detail": str(exc)[:140]}, status_code=404)


class Audit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chapter: int = Field(ge=1)
    score: float = Field(ge=0, le=100)
    chars: int = Field(ge=1)
    reviewed: bool
    revision: int = Field(ge=0, le=3)
    style: list[str] = Field(default_factory=list, max_length=20)
    warnings: list[str] = Field(default_factory=list, max_length=20)
    suggestions: list[str] = Field(default_factory=list, max_length=20)
    observations: dict[str, str] = Field(default_factory=dict, max_length=8)
    metrics: dict[str, float] = Field(default_factory=dict, max_length=10)


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    action: Literal[
        "status",
        "books",
        "recall",
        "chapter",
        "graph",
        "timeline",
        "style",
        "review_queue",
        "edit",
        "upload",
        "preview",
        "import",
        "index",
        "outline",
        "library",
        "canvas",
        "notebook",
        "create_task",
        "performance",
        "desk",
        "project",
        "refine",
        "workshop",
        "versions",
        "manuscript",
        "inspect",
        "keep",
        "serial",
        "audition",
        "reconcile",
        "reading",
        "map",
        "extract",
        "jobs",
        "pause",
        "resume",
        "cancel",
        "sync",
        "record",
        "draft",
        "blind",
        "reveal",
        "score",
        "choose",
        "ballot",
        "models",
        "configure",
        "providers",
        "provider_edit",
        "provider_models",
        "probe",
        "card",
        "rule",
        "archive_rule",
        "propose",
        "withdraw",
        "accept",
        "begin",
        "runs",
        "progress",
        "halt",
        "done",
        "failed",
    ]
    book: str = Field(min_length=1, max_length=128)
    chapter: int = Field(default=1, ge=1, le=1000000)
    count: int = Field(default=1, ge=1, le=1000)
    start: int = Field(default=1, ge=1, le=1000000)
    end: int | None = Field(default=None, ge=1, le=1000000)
    origin: bool | None = None
    limit: int = Field(default=6, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=10000000)
    hybrid: bool = True
    query: str = Field(default="", max_length=2000)
    text: str = Field(default="", max_length=300000)
    brief: str = Field(default="", max_length=40000)
    basis: str = Field(default="", max_length=250)
    feedback: str = Field(default="", max_length=1600)
    revision: int | None = Field(default=None, ge=0)
    kind: str = Field(default="", max_length=20)
    fact: dict | None = None
    key: str = Field(default="", max_length=64)
    rule: continuity.Rule | None = None
    intent: continuity.Intent | None = None
    op: Literal["add", "remove", "replace", "dismiss", "restore", "undo"] = "add"
    slot: int | None = Field(default=None, ge=0)
    proposal: int | None = Field(default=None, ge=1)
    upload: str = Field(default="", max_length=64)
    digest: str = Field(default="", max_length=64)
    index: int = Field(default=0, ge=0, le=59)
    auto_index: bool = True
    auto_outline: bool = False
    mode: str = Field(default="", max_length=24)
    target: int = Field(default=0, ge=0, le=12000)
    revise: bool = False
    job: str = Field(default="", max_length=64)
    expected_changed: str = Field(default="", max_length=64)
    role: Literal["EXTRACT", "REFINE", "PLAN", "WRITE", "REVIEW", "STYLE", "READER", "REVISE", "CHIEF"] = "EXTRACT"
    model: str = Field(default="", max_length=256)
    routes: dict | None = None
    scores: list[StrictInt] | None = Field(default=None, max_length=5, strict=True)
    pick: int | None = Field(default=None, ge=1, le=5)
    run: str = Field(default="", max_length=64)
    epoch: int | None = Field(default=None, ge=1)
    renew: bool = False
    audit: Audit | None = None


class Bridge(BaseModel):
    worker: str = Field(min_length=12, max_length=100)
    models: list[str] = Field(default_factory=list, max_length=30)
    id: str = Field(default="", max_length=64)
    answer: str = Field(default="", max_length=1000000)
    error: str = Field(default="", max_length=32)


class GoogleBridge(Bridge):
    models: list[str] = Field(default_factory=list, max_length=agy_link.MAX_MODELS)
    can_sync: bool = False
    sync_id: str = Field(default="", max_length=32)
    catalog_report: Literal["", "fresh", "failed"] = ""
    usage: dict = Field(default_factory=dict, max_length=6)


@app.post("/antigravity/claim")
def agy_claim(req: GoogleBridge):
    names = list(agy_link.catalog(req.models))
    if names != list(agy_link.CATALOG):
        from psycopg.types.json import Jsonb
        with pg.connect() as db:
            db.execute("""insert into fm_system(name,value) values('agy_models',%s)
                          on conflict(name) do update set value=excluded.value""", (Jsonb(names),))
        agy_link.set_catalog(names)
    return models.agy_relay.claim(req.worker, names, can_sync=req.can_sync,
                                  sync_id=req.sync_id, catalog_report=req.catalog_report)


@app.post("/antigravity/reply")
def agy_reply(req: GoogleBridge):
    return {"accepted": models.agy_relay.finish(req.worker,req.id,req.answer,req.error,req.usage)}


@app.post("/antigravity/leave")
def agy_leave(req: GoogleBridge):
    with models.agy_relay.cv:
        models.agy_relay.agents.pop(req.worker,None)
    return {"ok":True}


@app.post("/bridge/claim")
def claim(req: Bridge):
    return models.relay.claim(req.worker, req.models)


@app.post("/bridge/reply")
def reply(req: Bridge):
    return {"accepted": models.relay.finish(req.worker, req.id, req.answer, req.error)}


@app.get("/health")
def health():
    with pg.connect() as db:
        row = db.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
    return dict(
        version=VERSION,
        pgvector=row[0] if row else None,
        encoding="BGE-M3 INT8" if os.getenv("BGE_DIR") else "external",
    )


@app.post("/memory")
def handle(req: Request):
    a = req.action
    book = req.book.strip()
    if "\\u0000" in req.model_dump_json() or not book or (req.end and req.end < req.start):
        raise ValueError("书名、章号或文本无效")
    if a == "models" and req.kind == "antigravity":
        # The desktop may take a few seconds to list models. Do not hold a
        # database connection or a writing slot during this metadata request.
        state = models.agy_relay.refresh_directory() if req.renew else ""
        return dict(**models.agy_relay.directory(), sync=state)
    if a == "canvas" and req.kind == "prepare_search":
        return {"started": speed.prepare_search(book)}
    with pg.connect() as db:
        if (a == "canvas" and req.kind in ("entity", "canon")
                and not (req.key or req.end or req.fact or req.text) and req.mode != "viewpoint"):
            import readviews
            frame = readviews.snapshot(db, book)
            module = readviews.entity if req.kind == "entity" else readviews.canon
            return module.dashboard(db, book, req, frame=frame)
        if a in ("canvas", "notebook", "create_task"):
            return hub.dispatch(db, book, req)
        if a == "books":
            rows=pg.catalogue(db)
            existing={v['book'] for v in rows}
            for name,title,chapters,chars in db.execute("""select b.book,b.name,count(t.n),coalesce(sum(t.chars),0) from
                (select distinct on(book) id,book,name from fm_lane where mode='new' order by book,created desc) b
                left join lateral (select distinct on(n) n,length(regexp_replace(data->>'text','[[:space:]]','','g')) as chars
                  from fm_leaf where lane=b.id order by n,rev desc) t on true group by b.book,b.name order by b.book"""):
                if name not in existing:rows.append(dict(book=name,title=title,source=0,latest=chapters,characters=chars))
            return {"books":rows}
        if a == "performance":
            speed.configure(db, req.mode)
            return speed.info(book)
        if a == "library":
            report = hosted.report(db, book)
            report["status"]["focus"]=hub.focus(db,book)
            report["lens"] = db.execute(
                "SELECT count(*) FROM fm_lens l JOIN fm_chapter c ON c.id=l.chapter WHERE book=%s AND origin",
                (book,),
            ).fetchone()[0]
            return report
        if a == "desk":
            return hosted.native("desk", book, chapter=req.chapter)
        if a == "project":
            return hosted.edit(db, book, req.mode, req.chapter, req.text, req.digest, req.query, req.kind)
        if a in ("serial", "reconcile", "audition"):
            return jobs.enqueue(
                db, book, a, dict(chapter=req.chapter, count=req.count, query=req.query, stamp=req.digest)
            )
        if a == "refine":
            return jobs.enqueue(db, book, a, dict(start=req.start,end=req.end,reread=req.renew,**chapter_work.settings(req.fact)))
        if a == "workshop":
            return jobs.enqueue(
                db,
                book,
                a,
                req.model_dump(
                    include={
                        "mode",
                        "chapter",
                        "query",
                        "text",
                        "feedback",
                        "target",
                        "revise",
                        "origin",
                        "start",
                    }
                ),
            )
        if a == "versions":
            return dict(items=atelier.versions(db, book, req.limit, req.offset))
        if a == "manuscript":
            return atelier.manuscript(db, book, req.key)
        if a in ("inspect", "keep"):
            value = atelier.string(req.text, 30000)
            if req.mode not in ("rewrite", "voice", "polish", "plan", ""):
                raise ValueError("请检查修订类型")
            source = atelier.manuscript(db, book, req.key)["data"]["text"] if req.key else ""
            if a == "inspect":
                reference = (
                    "\n".join(s for _, s in atelier.excerpt(db, book, req.start)) if req.origin else source
                )
                return atelier.diagnostics(value, reference, req.mode)
            key = atelier.put(
                db,
                book,
                None,
                "manual",
                req.mode or "polish",
                req.chapter,
                source,
                dict(
                    text=value,
                    note=req.query[:360],
                    parent=req.key,
                    checks=atelier.diagnostics(value, source, req.mode),
                ),
            )
            return dict(key=key)
        if a == "status":
            return dict(
                **pg.status(db, book),
                focus=hub.focus(db,book),
                performance=speed.info(book),
                version=VERSION,
                outline=reading.tally(db, book),
                jobs=jobs.list_jobs(db, book)[:5],
                budget=models.budget(db),
                bridge=models.relay.online(),
                server=models.server_models(),
            )
        if a == "chapter":
            data = pg.chapter(db, book, req.origin is not False, req.chapter)
            if data["origin"]:
                import citations
                data["anchors"] = citations.chapter(db, book, req.chapter, data["revision"], data["body"])
            return data
        if a == "graph":
            if req.end is not None and req.origin is None:
                raise ValueError("按章回溯需要指定原著或续作")
            import readviews
            if req.end is not None or req.origin is not None:
                data = lore.state(db, book, origin=req.origin, until=req.end)
            else:
                data = readviews.snapshot(db, book, graph=True)["graph"]
            return readviews.present(data, req)
        if a == "timeline":
            return lore.timeline(db, book, req.query, req.kind, req.origin, req.offset, req.limit)
        if a == "review_queue":
            return {"items": lore.proposals(db,book,req.kind=="dismissed",req.offset,req.limit if req.kind else 500),
                    "counts":dict(db.execute("select p.status,count(*) from fm_proposal p join fm_chapter c on c.id=p.chapter where c.book=%s group by p.status",(book,)).fetchall())}
        if a == "edit":
            if req.origin is None:
                raise ValueError("请选择原著或续作")
            return lore.edit(
                db, book, req.origin, req.chapter, req.op, req.fact, req.slot, req.revision, req.proposal
            )
        if a == "style":
            return writing.style(db, book)
        if a == "recall":
            warnings = []
            hits = pg.recall(
                db,
                book,
                req.query,
                min(req.limit, 20),
                req.hybrid,
                origin=req.origin,
                start=req.start,
                end=req.end,
                warnings=warnings,
            )
            return dict(hits=hits, warnings=warnings)
        if a == "upload":
            return jobs.piece(db, book, req.upload, req.index, req.count, req.text)
        if a == "preview":
            return manuscript.preview(jobs.uploaded(db, book, req.upload))
        if a == "import":
            return jobs.enqueue(
                db,
                book,
                a,
                dict(upload=req.upload, digest=req.digest, index=req.auto_index, outline=req.auto_outline),
            )
        if a == "jobs":
            return {"jobs": jobs.list_jobs(db, book)}
        if a in ("pause", "resume", "cancel"):
            if a=="resume" and req.fact is not None:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(book,))
                db.execute("""update fm_job set params=params||%s where book=%s and id=%s and kind in ('extract','refine') and status in ('failed','paused')""",(Jsonb(chapter_work.settings(req.fact)),book,req.job))
            return jobs.control(db, book, req.job, a, req.renew, expected_changed=req.expected_changed)
        if a == "reading":
            return reading.page(db, book, req.start, req.limit, req.query)
        if a == "map":
            return reading.summary(db, book)
        if a in ("index", "extract", "outline"):
            params = dict(origin=req.origin,start=req.start,end=req.end,**chapter_work.settings(req.fact)) if a == "extract" else {}
            return jobs.enqueue(db, book, a, params)
        if a == "card":
            return continuity.card(db, book)
        if a == "rule":
            return continuity.change(db, book, req.rule)
        if a == "archive_rule":
            return continuity.change(db, book, key=req.key)
        if a == "propose":
            return continuity.propose(db, book, req.intent)
        if a in ("withdraw", "accept"):
            return continuity.decide(db, book, req.key, a == "accept")
        if a == "runs":
            trials = [
                dict(ticket=ticket, chapter=n, scored=scored, revealed=revealed)
                for ticket, n, scored, revealed in db.execute(
                    """SELECT id,chapter,scores IS NOT NULL,revealed
                    FROM fm_blind WHERE book=%s AND entries IS NOT NULL ORDER BY chapter DESC,id LIMIT 30""",
                    (book,),
                )
            ]
            receipts = [
                r[0]
                for r in db.execute(
                    """SELECT audit FROM fm_chapter WHERE book=%s
                     AND NOT origin AND audit IS NOT NULL ORDER BY n DESC LIMIT 20""",
                    (book,),
                )
            ]
            return dict(
                runs=batch.rows(db, book),
                trials=trials,
                receipts=receipts,
                requests=continuity.requests(db, book),
            )
        if a == "begin":
            if req.run:
                linked = db.execute(
                    """SELECT status FROM fm_job WHERE book=%s AND kind='serial'
                AND params->>'run'=%s FOR UPDATE""",
                    (book, req.run),
                ).fetchone()
                if linked and linked[0] != "running":
                    raise ValueError("请从服务器任务列表恢复这个批次")
            value = batch.begin(db, book, req.chapter, req.count, req.query, req.run, req.renew)
            if req.run and req.renew:
                db.execute(
                    """UPDATE fm_job SET params=params-'renew'
                  WHERE book=%s AND kind='serial' AND params->>'run'=%s""",
                    (book, req.run),
                )
            return value
        if a in ("progress", "halt", "done", "failed"):
            if a == "done":
                db.execute(
                    """UPDATE fm_job SET done=greatest(done,least(total,%s-(params->>'chapter')::int+1)),
                changed=now() WHERE book=%s AND kind='serial' AND params->>'run'=%s AND status IN ('running','pausing')""",
                    (req.chapter, book, req.run),
                )
            return batch.checkpoint(db, book, req.run, a, req.chapter, req.feedback, epoch=req.epoch)
        if a in ("providers", "provider_edit", "provider_models"):
            import provider_store
            source = roster.original_bundle()
            if a == "providers":
                return provider_store.describe(source)
            if a == "provider_models":
                return provider_store.discover(source, req.key, req.fact)
            return provider_store.update(db, source, req.key, req.op, req.fact)
        if a == "models":
            return models.info(db, book)
        if a == "configure":
            models.configure(db, book, req.routes or {})
            if req.fact is not None:
                roster.save(db, book, req.fact, {n for r in models.ROLES for n in models.allowed(r)})
            return models.info(db, book)
        if a in ("score", "reveal", "choose", "ballot"):
            return writing.ballot(db, book, req.query, a, req.scores, req.pick)
        with models.routing(db, book):
            if a == "probe":
                start = time.monotonic()
                db.commit()
                google = req.model.startswith(agy_link.PREFIX)
                data = dict(probe=True)
                prompt = '连接测试，请返回 {"ok":true}'
                if google:
                    data["sample"] = "暮色里，摆渡人把铜铃挂在船头。"
                    prompt = '连接测试，提取 sample 中挂在船头的物品原名。返回 {"ok":true,"item":"物品原名"}'
                result = models.chat(req.role, prompt, data, req.model or None)
                if result.get("ok") is not True or (google and result.get("item") != "铜铃"):
                    raise ValueError("模型返回值未通过 JSON 连接测试")
                return dict(
                    ok=True, elapsed_ms=round(1000 * (time.monotonic() - start)), budget=models.budget(db)
                )
            if a in ("draft", "blind"):
                if not db.execute("SELECT pg_try_advisory_lock(2049,hashtext(%s))", (book,)).fetchone()[0]:
                    raise HTTPException(409, "本书已有生成任务")

                def progress(step):
                    if req.run:
                        value = batch.checkpoint(
                            db, book, req.run, "progress", req.chapter, epoch=req.epoch, phase=step
                        )
                        db.commit()
                        if value["status"] != "running" or value["next"] != req.chapter:
                            raise ValueError("批次已暂停或进度已更新")
                        return value["attempt"]
                    return 0

                attempt = progress("context")
                value = story.draft(
                    db,
                    book,
                    req.chapter,
                    req.brief,
                    req.query,
                    a == "blind",
                    basis=req.basis,
                    feedback=req.feedback,
                    revision=req.revision or 0,
                    progress=progress,
                    attempt=attempt,
                )
                if a == "blind":
                    return writing.start_blind(db, book, req.chapter, *value)
                return value
            if a == "record":
                cid = pg.save(db, book, req.chapter, req.text)
                if req.audit:
                    if req.audit.chapter != req.chapter or not req.audit.reviewed:
                        raise ValueError("定稿检查记录与章号不符")
                    db.execute(
                        "UPDATE fm_chapter SET audit=%s WHERE id=%s AND audit IS NULL",
                        (Jsonb(req.audit.model_dump()), cid),
                    )
                db.commit()  # Subsequent failures must never erase a saved chapter.
            vectors = pg.sync(db, book, continuation=req.chapter if a == "record" else None)
            memories = None
            if a == "record" and models.selected()["EXTRACT"]:
                memories = story.extract_pending(db, book, origin=False, start=req.chapter, end=req.chapter)
            return dict(latest=pg.latest(db, book), vectors=vectors, extracted=memories)
