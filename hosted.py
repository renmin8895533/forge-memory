"""Run a pinned DSH plugin on the same host as the archive, without a desktop session."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import archive_pg as pg
import batch
import model_router as models

ROOT = Path(__file__).resolve().parent


def installed():
    return bool(
        shutil.which("node")
        and (Path(os.getenv("FORGE_PLUGIN", "/app/forge-plugin")) / "lib/forge-memory.js").is_file()
        and Path(os.getenv("FORGE_PROJECTS", "/work")).is_dir()
    )


def validate(book):
    if not book or len(book.encode("utf-16-le")) > 128 or re.search(r"^[.]|[/\\:\x00-\x1f]", book):
        raise ValueError("DSH 书目名限 64 字，不能以点开头或包含路径符号")


def native(op, book, **fields):
    validate(book)
    if not installed():
        raise ValueError("尚未安装服务器原生 DSH 运行环境")
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "SystemRoot", "TEMP", "TMP", "FORGE_PLUGIN", "FORGE_PROJECTS", "FORGE_MAX_SCORE")
    }
    env.update(HOME=os.getenv("TMP", "/tmp"), NODE_NO_WARNINGS="1")
    generation = op in ("batch", "resume_batch", "blind", "sync")
    if generation:
        env.update(FORGE_TOKEN=os.environ["FORGE_TOKEN"], FORGE_URL="http://127.0.0.1:8765/memory")
    try:
        proc = subprocess.run(
            [shutil.which("node"), str(ROOT / "dsh" / "runner.mjs")],
            env=env,
            input=json.dumps(dict(op=op, book=book, **fields), ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            timeout=86400 if generation else 35,
            check=True,
        )
        reply = json.loads(proc.stdout.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, OSError, IndexError, subprocess.SubprocessError) as exc:
        raise ValueError("服务器 DSH 未能返回有效回执，请检查插件或任务记录") from exc
    if "error" in reply:
        raise ValueError(str(reply["error"])[:520])
    return reply["value"]


def lock(db, book):
    if not db.execute("SELECT pg_try_advisory_xact_lock(7031, hashtext(%s))", (book,)).fetchone()[0]:
        raise ValueError("本书的服务器项目正在更新，请稍后再试")


def edit(db, book, op, chapter, text="", stamp="", query="", genre=""):
    if op not in ("init", "save_book", "save_chapter", "approve", "brief"):
        raise ValueError("不支持的项目操作")
    if len(text) > 80000 or len(genre) > 80:
        raise ValueError("大纲或类型过长")
    lock(db, book)
    if db.execute(
        """SELECT 1 FROM fm_job WHERE book=%s AND kind IN ('serial','audition','reconcile')
                     AND status IN ('queued','running','pausing')""",
        (book,),
    ).fetchone():
        raise ValueError("请先等待服务器写作任务结束")
    return native(op, book, chapter=chapter, text=text, query=query, stamp=stamp, genre=genre)


def prepare(db, book, kind, params):
    lock(db, book)
    start = params["chapter"]
    count = params["count"]
    state = native("desk", book, chapter=start)
    if not state["exists"]:
        raise ValueError("请先建立 N100 写作项目")
    if params["stamp"] != state["stamp"]:
        raise ValueError("项目已变化，请刷新后确认")
    if kind == "reconcile":
        if start not in state["saved"]:
            raise ValueError("服务器没有对应定稿")
        return 1
    if not params["query"].strip() or start != pg.latest(db, book) + 1:
        raise ValueError("请填写写作目标并从下一章开始")
    total = count if kind == "serial" else 1
    if start + total - 1 > 1000000:
        raise ValueError("超出章号上限")
    for n in range(start, start + total):
        if n in state["saved"]:
            raise ValueError(f"第 {n} 章已有定稿，请先同步")
        if n not in state["approved"]:
            raise ValueError(f"第 {n} 章细纲未批准，未调用生成模型")
    if kind == "audition" and len(models.choices(db, book)["CANDIDATES"]) < 2:
        raise ValueError("请先配置至少两个候选模型")
    if kind == "serial":
        # Issue a durable run ID before the subprocess starts. Each activation
        # takes a fresh epoch, including an explicit recovery after power loss.
        r = batch.begin(db, book, start, count, params["query"])
        params["run"] = r["run"]
        batch.checkpoint(db, book, r["run"], "halt", start)
    return total


def execute(db, job, book, kind, params, progress):
    op = {"serial": "resume_batch", "audition": "blind", "reconcile": "sync"}[kind]
    run = params.get("run", "")
    start = params["chapter"]
    if kind == "serial":
        row = db.execute(
            "SELECT next_n,status FROM fm_batch WHERE run=%s AND book=%s", (run, book)
        ).fetchone()
        if not row:
            raise ValueError("找不到关联批次")
        start = row[0]
        if row[1] == "complete":
            return
        if row[1] == "running":
            batch.checkpoint(db, book, run, "halt", row[0])
    db.commit()
    result = native(
        op,
        book,
        chapter=start,
        query=params["query"],
        run=run,
        count=1,
        renew=bool(params.get("renew")),
    )
    if kind == "audition":
        db.execute(
            "UPDATE fm_job SET params=params||jsonb_build_object('ticket',%s::text) WHERE id=%s",
            (result["ticket"], job),
        )
    elif result.get("status") != "complete":
        raise ValueError("服务器未收到完成回执，请核对定稿和批次记录")
    db.commit()


def report(db, book):
    from jobs import list_jobs
    from reading import summary
    from speed import info

    return dict(
        status=pg.status(db, book),
        performance=info(book),
        map=summary(db, book),
        jobs=list_jobs(db, book),
        runs=batch.rows(db, book)[:8],
        budget=models.budget(db),
        hosted=installed(),
        server=list(models.native_routes()),
        bridge=models.relay.online(),
    )
