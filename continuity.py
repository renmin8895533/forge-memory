"""Author decisions, a continuation card, and requests awaiting a local DSH user."""

import secrets
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import archive_pg as pg
import lore

AXES = ("情节", "人物", "时间", "设定", "伏笔", "节奏", "文风", "规范")


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["长期约束", "作者真相", "角色知情", "剧情承诺", "物资限制", "禁用表达"]
    subject: str = Field(min_length=1, max_length=80)
    detail: str = Field(min_length=1, max_length=400)
    start: int = Field(default=1, ge=1, le=1000000)
    due: int | None = Field(default=None, ge=1, le=1000000)
    phrase: str = Field(default="", max_length=80)


def init(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS fm_rule(
      id text PRIMARY KEY,book text NOT NULL,body jsonb NOT NULL,closed boolean NOT NULL DEFAULT false,
      created timestamptz NOT NULL DEFAULT now());
    CREATE INDEX IF NOT EXISTS fm_open_rules ON fm_rule(book,created) WHERE NOT closed;
    CREATE TABLE IF NOT EXISTS fm_request(
      id text PRIMARY KEY,book text NOT NULL,payload jsonb NOT NULL,status text NOT NULL DEFAULT 'pending',
      created timestamptz NOT NULL DEFAULT now(), changed timestamptz NOT NULL DEFAULT now());
    CREATE UNIQUE INDEX IF NOT EXISTS fm_one_request ON fm_request(book) WHERE status='pending';
    """)


def rules(db, book, n):
    out = []
    for key, body in db.execute(
        "SELECT id,body FROM fm_rule WHERE book=%s AND NOT closed ORDER BY created,id", (book,)
    ):
        due = body.get("due")
        status = "生效中"
        if n < body["start"]:
            status = "未开始"
        elif body["kind"] == "作者真相":
            status = "可揭晓" if due and n >= due else "暂保密"
        elif due and n > due:
            status = "已逾期" if body["kind"] == "剧情承诺" else "已到期"
        elif due == n:
            status = "本章到期"
        out.append(dict(**body, id=key, status=status))
    return out


def change(db, book, value=None, key=""):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    if key:
        if not db.execute(
            "UPDATE fm_rule SET closed=true WHERE book=%s AND id=%s AND NOT closed", (book, key)
        ).rowcount:
            raise LookupError("约束不存在或已归档")
        return {"closed": key}
    if not isinstance(value, Rule) or value.due and value.due < value.start:
        raise ValueError("请检查本条约束及续作章号")
    if value.kind == "禁用表达" and not value.phrase:
        raise ValueError("请填写禁用的准确表达")
    if value.phrase and value.kind not in ("禁用表达", "作者真相"):
        raise ValueError("只有作者真相与禁用表达可以设置禁词")
    if value.phrase and len(lore.normalize(value.phrase)) < 2:
        raise ValueError("禁用短语至少两个字")
    if len(rules(db, book, 1)) >= 60:
        raise ValueError("请先归档失效的约束，保留至多 60 条")
    key = secrets.token_hex(16)
    db.execute(
        "INSERT INTO fm_rule(id,book,body) VALUES(%s,%s,%s)", (key, book, Jsonb(value.model_dump()))
    )
    return {"id": key}


def active(db, book, n):
    return [r for r in rules(db, book, n) if r["status"] not in ("未开始", "已到期")]


def card(db, book):
    status = pg.status(db, book)
    n = status["latest"] + 1
    graph = lore.state(db, book)
    latest = db.execute(
        """SELECT origin,n,right(body,440) FROM fm_chapter WHERE book=%s
                         ORDER BY origin,n DESC LIMIT 1""",
        (book,),
    ).fetchone()
    threads = sorted((t for t in graph["threads"] if not t["resolution"]), key=lambda r: r["due"])
    people = []
    for person in graph["people"].values():
        changes = [x for x in person["history"] if x["kind"] in ("知情", "物资")]
        if changes or person["states"]:
            people.append(dict(name=person["name"], states=person["states"], changes=changes[-6:]))
    return dict(
        next=n,
        last=dict(origin=latest[0], chapter=latest[1], tail=latest[2]) if latest else None,
        active=rules(db, book, n),
        people=people,
        threads=[
            dict(
                name=t["setup"]["subject"],
                due=t["due"],
                status=t["status"],
                latest=(t["developments"] or [t["setup"]])[-1],
            )
            for t in threads[:20]
        ],
        open=len(threads),
        recent=graph["recent"][-8:],
        unknown=status["source"] + status["latest"] - status["extracted"],
        conflicts=len(graph["flags"]),
        review_axes=AXES,
    )


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["batch", "blind", "sync", "resume_batch"]
    chapter: int = Field(default=1, ge=1, le=1000000)
    count: int = Field(default=1, ge=1, le=1000)
    query: str = Field(default="", max_length=2000)
    run: str = Field(default="", max_length=64)


def requests(db, book):
    return [
        dict(id=key, payload=p, status=s, created=ts.isoformat())
        for key, p, s, ts in db.execute(
            """
              SELECT id,payload,status,created FROM fm_request WHERE book=%s
              ORDER BY created DESC LIMIT 12""",
            (book,),
        )
    ]


def propose(db, book, intent):
    """No draft, model or file operation. Only a local DSH confirmation can consume it."""
    if not intent:
        raise ValueError("缺少锻炉操作")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    if intent.action in ("batch", "blind"):
        if not intent.query or intent.chapter != pg.latest(db, book) + 1:
            raise ValueError("请填写目标并从下一续作章开始")
        if intent.action == "blind" and intent.count != 1:
            raise ValueError("匿名试写仅限一章")
    if intent.action == "resume_batch":
        if not db.execute(
            """SELECT 1 FROM fm_batch WHERE book=%s AND run=%s
                           AND status IN ('failed','paused')""",
            (book, intent.run),
        ).fetchone():
            raise ValueError("批次不存在或不能恢复")
    if db.execute("SELECT 1 FROM fm_request WHERE book=%s AND status='pending'", (book,)).fetchone():
        raise ValueError("已有待确认请求，请先在 DSH 处理或撤回")
    key = secrets.token_hex(16)
    db.execute(
        "INSERT INTO fm_request(id,book,payload) VALUES(%s,%s,%s)",
        (key, book, Jsonb(intent.model_dump())),
    )
    return dict(id=key, status="pending")


def decide(db, book, key, accept):
    row = db.execute(
        """UPDATE fm_request SET status=%s,changed=now()
               WHERE id=%s AND book=%s AND status='pending' RETURNING payload""",
        ("accepted" if accept else "cancelled", key, book),
    ).fetchone()
    if not row:
        raise ValueError("请求已处理或不属于本书")
    return dict(id=key, payload=row[0])
