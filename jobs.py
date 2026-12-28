"""Durable work queue. A job only checkpoints after durable inserts/embeddings/facts."""

import secrets
from threading import Event, Thread

from psycopg.types.json import Jsonb

import archive_pg as pg
import novel, lens, roster, vault
import atelier
import batch
import hosted
import manuscript
import model_router
import reading
import story
import chapter_work


def init(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS fm_upload(
      id text PRIMARY KEY,book text NOT NULL,parts int NOT NULL,
      created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE IF NOT EXISTS fm_piece(
      upload text NOT NULL REFERENCES fm_upload ON DELETE CASCADE,
      idx int NOT NULL,data text NOT NULL,PRIMARY KEY(upload,idx));
    CREATE TABLE IF NOT EXISTS fm_job(
      id text PRIMARY KEY,book text NOT NULL,kind text NOT NULL,params jsonb NOT NULL,
      status text NOT NULL DEFAULT 'queued',done int NOT NULL DEFAULT 0,total int NOT NULL,
      error text NOT NULL DEFAULT '',created timestamptz NOT NULL DEFAULT now(),
      changed timestamptz NOT NULL DEFAULT now());
    CREATE INDEX IF NOT EXISTS fm_job_ready ON fm_job(created,id) WHERE status='queued';
    CREATE INDEX IF NOT EXISTS fm_job_history ON fm_job(book,changed DESC,created DESC);
    CREATE UNIQUE INDEX IF NOT EXISTS fm_job_book ON fm_job(book)
        WHERE status IN ('queued','running','pausing');
    """)


    chapter_work.init(db)

def piece(db, book, id, index, count, text):
    if not text or not (0 <= index < count <= 60) or len(text) > 300000:
        raise ValueError("上传分片大小或次序错误")
    if not id:
        if index != 0:
            raise ValueError("请先创建上传")
        id = secrets.token_hex(16)
        db.execute("""DELETE FROM fm_upload u WHERE created<now()-interval '1 day'
                   AND NOT EXISTS (SELECT 1 FROM fm_job j WHERE j.params->>'upload'=u.id
                   AND j.status NOT IN ('complete','cancelled'))""")
        db.execute("INSERT INTO fm_upload(id,book,parts) VALUES(%s,%s,%s)", (id, book, count))
    row = db.execute("SELECT parts FROM fm_upload WHERE id=%s AND book=%s FOR UPDATE", (id, book)).fetchone()
    if not row or row[0] != count:
        raise LookupError("无效的上传编号")
    if not db.execute(
        """INSERT INTO fm_piece(upload,idx,data) VALUES(%s,%s,%s)
                      ON CONFLICT(upload,idx) DO UPDATE SET data=excluded.data
                      WHERE fm_piece.data=excluded.data RETURNING idx""",
        (id, index, text),
    ).fetchone():
        raise ValueError("重传内容与已收到的分片不同")
    return dict(upload=id, index=index)


def uploaded(db, book, id):
    row = db.execute(
        """SELECT parts,count(idx),string_agg(data,'' ORDER BY idx) FROM fm_upload
        JOIN fm_piece ON upload=id WHERE book=%s AND id=%s GROUP BY parts""",
        (book, id),
    ).fetchone()
    if not row or row[0] != row[1]:
        raise ValueError("上传尚未完成")
    return row[2]


def list_jobs(db, book):
    return [
        dict(
            id=id,
            kind=kind,
            status=status,
            done=done,
            total=total,
            error=error,
            created=created.isoformat(),
            changed=changed.isoformat(),
            params={
                k: v
                for k, v in params.items()
                if k in ("origin", "start", "end", "chapter", "mode", "run", "ticket","task","parallel","pack","reread","flow","gate","split_calls","last_split")
            },
        )
        for id, kind, status, done, total, error, changed, params, created in db.execute(
            """
           SELECT id,kind,status,done,total,error,changed,params,created FROM fm_job WHERE book=%s
           ORDER BY changed DESC,created DESC LIMIT 30""",
            (book,),
        )
    ]


def enqueue(db, book, kind, params):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    active = db.execute(
        """SELECT id,kind,params FROM fm_job WHERE book=%s
                      AND status IN ('queued','running','pausing')""",
        (book,),
    ).fetchone()
    if active:
        if active[1:] == (kind, params):
            return dict(job=active[0])
        raise ValueError("本书已有运行中的任务")
    if kind in ("extract","refine"):
        params.update(chapter_work.settings(params))
    if kind == "import":
        report = manuscript.preview(uploaded(db, book, params["upload"]))
        if report["digest"] != params["digest"]:
            raise ValueError("导入稿与已预览的版本不同")
        total = report["chapters"]
    elif kind == "index":
        total = pg.status(db, book)["remaining"]
    elif kind == "lens":
        total = len(lens.pending(db, book))
    elif kind == "create":
        total = novel.prepare(db, book, params)
    elif kind == "outline":
        total = len(reading.pending(db, book))
    elif kind in ("serial", "audition", "reconcile"):
        total = hosted.prepare(db, book, kind, params)
    elif kind == "workshop":
        total = atelier.prepare(db, book, params)
    elif kind == "refine":
        if not params["end"] or params["end"]>db.execute("select coalesce(max(n),0) from fm_chapter where book=%s and origin",(book,)).fetchone()[0]:
            raise ValueError("请限定为已导入的本书章节")
        chapters = atelier.todo(db,book,params["start"],params["end"],params.get("reread",False))
        if any(c[2] > 25000 for c in chapters):
            raise ValueError("含超长章，请拆分后精读")
        routes=model_router.choices(db,book)
        if not (routes.get("REFINE") or routes["EXTRACT"]):
            raise ValueError("缺少精读模型")
        total = len(chapters)
    elif kind == "extract":
        if not model_router.choices(db, book)["EXTRACT"]:
            raise ValueError("请先配置记忆提取模型")
        total = db.execute(
            """SELECT count(*) FROM fm_chapter WHERE book=%s AND facts IS NULL
             AND not exists(select from fm_outline o where o.chapter=fm_chapter.id and o.preface) AND origin=coalesce(%s::boolean,origin) AND n BETWEEN %s AND %s""",
            (book, params["origin"], params["start"], params.get("end") or 2147483647),
        ).fetchone()[0]
    else:
        raise ValueError("未知任务类型")
    id = secrets.token_hex(16)
    db.execute(
        "INSERT INTO fm_job(id,book,kind,params,total,status) VALUES(%s,%s,%s,%s,%s,%s)",
        (id, book, kind, Jsonb(params), total, "queued" if total else "complete"),
    )
    if total:
        db.execute("NOTIFY forge_queue")
    return dict(job=id, total=total)


def control(db, book, id, action, renew=False, *, expected_changed=""):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    row = db.execute("SELECT status,changed FROM fm_job WHERE book=%s AND id=%s FOR UPDATE", (book, id)).fetchone()
    if not row:
        raise LookupError("找不到任务")
    status = row[0]
    if expected_changed and row[1].isoformat() != expected_changed:
        raise ValueError("任务已经变化，请刷新并核对最新进度")
    if action == "pause" and status in ("queued", "running", "pausing"):
        new = "paused" if status == "queued" else "pausing"
    elif action == "resume" and status in ("failed", "paused"):
        if db.execute("select 1 from fm_job where id=%s and coalesce(params->>'gate','')<>''",(id,)).fetchone():
            raise ValueError("请在自动创作中先确认当前规划")
        if db.execute("""select 1 from fm_job j join fm_step s on s.job=j.id and s.stage='ideas' where j.id=%s and j.params->>'flow' in ('choose','rolling') and coalesce(j.params->'controls'->>'opening','')<>'delegate' and not j.params ? 'choice'""",(id,)).fetchone():raise ValueError("请先在自动创作中选择一个方案")
        if db.execute(
            """SELECT 1 FROM fm_job WHERE book=%s AND status IN ('queued','running','pausing')""", (book,)
        ).fetchone():
            raise ValueError("请先等待本书的其他任务完成")
        new = "queued"
    elif action == "cancel" and status in ("paused", "failed", "queued"):
        new = "cancelled"
    else:
        raise ValueError("当前任务状态不允许此操作")
    if renew:
        if (
            action != "resume"
            or status != "failed"
            or not db.execute(
                """UPDATE fm_job
        SET params=params||'{"renew":true}'::jsonb WHERE book=%s AND id=%s AND kind='serial'
        RETURNING id""",
                (book, id),
            ).fetchone()
        ):
            raise ValueError("仅允许失败批次重新生成当前章")
    if action in ("pause", "cancel"):
        linked = db.execute(
            "SELECT params->>'run' FROM fm_job WHERE id=%s AND kind='serial'", (id,)
        ).fetchone()
        if linked and linked[0]:
            batch.checkpoint(db, book, linked[0], "halt", 1)
    if action=="cancel":
        import meter
        meter.clear(db,id)
        db.execute("""update fm_skill_version v set status='candidate' from fm_job j
          where j.id=%s and j.kind='create' and j.params->>'task'='exercise' and j.book=v.book
          and v.skill_id=j.params->>'skill_id' and v.version::text=j.params->>'version' and v.status='testing'""",(id,))
    db.execute("UPDATE fm_job SET status=%s,error='',changed=now() WHERE id=%s", (new, id))
    if new == "queued":
        db.execute("NOTIFY forge_queue")
    return dict(job=id, status=new)


class Paused(Exception):
    pass


def execute(db, job, stopping):
    id, book, kind, params, done, total = job

    import meter
    stamp = roster.CHAPTER.set(params.get("chapter"))
    receipt = meter.begin(id,params.get("task",kind))

    def progress(delta):
        row = db.execute(
            """UPDATE fm_job SET done=least(total,%s),changed=now() WHERE id=%s
                       RETURNING status""",
            (done + delta, id),
        ).fetchone()
        db.commit()
        if stopping.is_set() or row[0] == "pausing":
            raise Paused()

    try:
        # Preserve the checkpoint if the worker stops during resume. Creation
        # stages subsequently report absolute counts, other jobs report deltas.
        progress(0)
        if kind == "create":
            done = 0
        with model_router.routing(db, book):
            if kind == "import":
                text = uploaded(db, book, params["upload"])
                pg.ingest(db, book, text)
                db.execute("DELETE FROM fm_upload WHERE id=%s AND book=%s", (params["upload"], book))
                if params.get("index", True):
                    # The source, receipt and follow-up job must commit together.
                    db.execute(
                        "UPDATE fm_job SET done=total,status='complete',changed=now() WHERE id=%s", (id,)
                    )
                    follow = enqueue(db, book, "index", {"outline": True} if params.get("outline") else {})
                    if params.get("outline") and not follow.get("total"):
                        enqueue(db, book, "outline", {})
                elif params.get("outline"):
                    db.execute(
                        "UPDATE fm_job SET done=total,status='complete',changed=now() WHERE id=%s", (id,)
                    )
                    enqueue(db, book, "outline", {})
                db.commit()
            elif kind == "index":
                done = max(0, total - pg.status(db, book)["remaining"])
                pg.sync(db, book, progress)
                if params.get("outline"):
                    db.execute(
                        "UPDATE fm_job SET done=total,status='complete',changed=now() WHERE id=%s", (id,)
                    )
                    enqueue(db, book, "outline", {})
            elif kind == "outline":
                done = max(0, total - len(reading.pending(db, book)))
                reading.run(db, book, progress)
            elif kind in ("refine","extract"):
                params.update(chapter_work.settings(params))
                done=max(0,total-len(chapter_work.todo(db,book,kind,params,id)))
                if not params.get("reread") and params["parallel"]==1 and params["pack"]==1 and not db.execute("select 1 from fm_unit where job=%s limit 1",(id,)).fetchone():
                    if kind=="refine":
                        atelier.refine(db,book,params["start"],params["end"],progress)
                    else:
                        story.extract_pending(db,book,origin=params.get("origin"),start=params["start"],end=params["end"],progress=progress)
                else:
                    chapter_work.run(db,book,id,kind,params,progress)
            elif kind == "lens":
                done = max(0, total - len(lens.pending(db, book)))
                lens.run(db, book, progress)
            elif kind == "create":
                done = 0
                novel.execute(db, book, id, params, progress)
            elif kind == "workshop":
                atelier.execute(db, book, id, params, progress)
            elif kind in ("serial", "audition", "reconcile"):
                hosted.execute(db, id, book, kind, params, progress)
        meter.clear(db,id)
        db.execute("UPDATE fm_job SET status='complete',done=total,changed=now() WHERE id=%s", (id,))
        if kind=="create" and params.get("task")=="auto" and params.get("evolve","off")!="off":
            import evolution
            evolution.train_after_book(db,book,id)
    except Paused:
        db.rollback()
        db.execute("UPDATE fm_job SET status='paused',changed=now() WHERE id=%s", (id,))
    except Exception as exc:
        db.rollback()
        # Application-level validation rejected the response. Do not replay a
        # malformed result forever. Durable stage checkpoints remain intact.
        if isinstance(exc,ValueError) and not isinstance(exc,(model_router.ModelError,meter.Unresolved)):
            meter.clear(db,id)
        reason = str(exc)[:320] if isinstance(exc, (ValueError, LookupError)) else type(exc).__name__
        db.execute(
            """UPDATE fm_job SET status=CASE WHEN status='pausing' THEN 'paused' ELSE 'failed' END,
                   changed=now(),error=CASE WHEN status='pausing' THEN '' ELSE %s END WHERE id=%s""",
            (reason, id),
        )
    db.commit()
    roster.CHAPTER.reset(stamp)
    meter.CURRENT.reset(receipt)
    vault.notify(kind, db.execute("select status from fm_job where id=%s", (id,)).fetchone()[0])
    db.commit()


def claim(db, extract=False):
    db.execute("SELECT pg_advisory_xact_lock(874103,15)")
    row = db.execute(
        """UPDATE fm_job SET status='running',changed=now() WHERE id=(
        SELECT id FROM fm_job WHERE status='queued' AND (due IS NULL OR due<=now()) AND (SELECT count(*) FROM fm_job WHERE status in ('running','pausing'))<coalesce((select value::int from fm_system where name='limit'),2) AND (kind IN ('extract','refine','workshop','serial','audition','reconcile','create'))=%s
        ORDER BY priority DESC,created,id LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING id,book,kind,params,done,total""",
        (extract,),
    ).fetchone()
    db.commit()
    return row


class Worker:
    def __init__(self):
        self.stop = Event()
        self.threads = [
            Thread(target=self._run, args=(extract,), daemon=True, name=name)
            for extract, name in ((False, "forge-indexer"), (True, "forge-extractor"))
        ]

    def _run(self, extract):
        while not self.stop.is_set():
            try:
                with pg.connect() as db:
                    if not db.execute(
                        "SELECT pg_try_advisory_lock(874103,%s)", (7 if extract else 6,)
                    ).fetchone()[0]:
                        self.stop.wait(2)
                        continue
                    # PostgreSQL delivers NOTIFY only after the enqueuing
                    # transaction commits. Listen before the first queue check.
                    db.execute("LISTEN forge_queue")
                    # A crashed worker left its last transaction rolled back. Never
                    # reissue a paid request without an explicit resume.
                    db.execute(
                        """UPDATE fm_job SET status=CASE WHEN kind IN ('extract','refine','workshop','serial','audition','reconcile','create') OR status='pausing'
                               THEN 'paused' ELSE 'queued' END,changed=now() WHERE status IN ('running','pausing')
                               AND (kind IN ('extract','refine','workshop','serial','audition','reconcile','create'))=%s""",
                        (extract,),
                    )
                    db.commit()
                    while not self.stop.is_set():
                        job = claim(db, extract)
                        if job:
                            execute(db, job, self.stop)
                        else:
                            for _ in db.notifies(timeout=20, stop_after=1):
                                break
            except Exception as exc:
                print("Forge worker reconnect:", type(exc).__name__, flush=True)
                self.stop.wait(3)

    def start(self):
        for thread in self.threads:
            thread.start()

    def close(self):
        self.stop.set()
        try:
            with pg.connect() as db:
                db.execute("NOTIFY forge_queue")
        except Exception:
            pass
        for thread in self.threads:
            thread.join(timeout=3)
