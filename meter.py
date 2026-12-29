"""Minimal request receipts. The prompt and provider keys never enter the ledger."""
import hashlib
import json
import math
import secrets
from contextvars import ContextVar

from psycopg.types.json import Jsonb

CURRENT = ContextVar("request_job", default=("", "", ""))
VERSION = "2.1"
STEP = ContextVar("request_step", default="")


class Unresolved(ValueError):
    """Not a formatting error. Never split or retry a request to get around it."""


def at_step(label, fn, *args):
    token = STEP.set(label)
    try:
        return fn(*args)
    finally:
        STEP.reset(token)

UNCERTAIN = "(c.outcome='unknown' or (c.outcome='started' and c.started<now()-interval '1 hour'))"


def init(db):
    import usage_rollup
    db.execute("""create table if not exists fm_call_trace(
        id bigint primary key references fm_calls on delete cascade, job text not null default '',
        purpose text not null default '', signature text not null default '', attempt int default 1,
        version text not null default '', prefix_chars int, run text, retry_ok boolean default false,
        settlement text, paid numeric, checked timestamptz);
        create index if not exists fm_call_by_job on fm_call_trace(job,signature);
        create table if not exists fm_pending_answer(id bigint primary key references fm_calls on delete cascade,
          answer jsonb not null);
    """)
    usage_rollup.init(db)


def begin(job, kind):
    return CURRENT.set((job,kind,secrets.token_hex(10)))


def identity(book, role, task, chapter):
    job,kind,run = CURRENT.get()
    if STEP.get():
        kind = "/".join(filter(None,(kind,STEP.get())))
    if not task:
        return job,kind,run,"",0
    material=[book,job,chapter,role,task.model,task.system,task.prompt,task.max_tokens,
              task.settings.get("temperature"),task.settings.get("effort")]
    sig=hashlib.sha256(json.dumps(material,ensure_ascii=False).encode()).hexdigest()
    return job,kind,run,sig,len(task.system)


def previous(db, meta):
    job,_,run,sig,_=meta
    if not job or not sig:
        return
    db.execute("select pg_advisory_xact_lock(hashtextextended(%s,75))",(sig,))
    # Changing model, group size or the prompt must not bypass an unresolved receipt on resume.
    pending=db.execute("""select t.id from fm_call_trace t join fm_calls c using(id)
        where t.job=%s and not t.retry_ok and
        (c.outcome='unknown' or (c.outcome='started' and t.run is distinct from %s))
        order by t.id desc limit 1""",(job,run)).fetchone()
    if pending:
        raise Unresolved(f"请求 #{pending[0]} 结果未知，请先在任务中心对账")
    row=db.execute("""select c.id,c.outcome,t.run,p.answer,t.retry_ok from fm_call_trace t
        join fm_calls c using(id) left join fm_pending_answer p using(id)
        where t.job=%s and t.signature=%s order by t.id desc limit 1""",
        (job,sig)).fetchone()
    if row and row[4]:
        return
    if row and row[1] in ("unknown","started"):
        raise Unresolved(f"上次请求 #{row[0]} 结果未知，请先在任务中心核实，尚未重复计费")
    if row and row[2]!=run and row[1]=="ok" and row[3] is not None:
        return row[3]


def record(db, call, meta, attempt):
    job,kind,run,sig,prefix=meta
    db.execute("""insert into fm_call_trace(id,job,purpose,signature,run,attempt,version,prefix_chars)
        values(%s,%s,%s,%s,%s,%s,%s,%s)""",(call,job,kind,sig,run,attempt,VERSION,prefix))


def checkpoint(db, call, result):
    if CURRENT.get()[0] and isinstance(result,dict):
        # Only an interrupted job may need its parsed result again. Never log it in usage views.
        db.execute("insert into fm_pending_answer values(%s,%s) on conflict do nothing",(call,Jsonb(result)))


def clear(db, job):
    db.execute("delete from fm_pending_answer p using fm_call_trace t where t.job=%s and t.id=p.id",(job,))


def receipts(db,book,offset,limit):
    rows=db.execute(f"""select c.id,c.role,c.model,c.chapter,c.started::text,c.outcome,
        c.amount,c.input_tokens,c.cache_hits,t.job,t.purpose,t.attempt,t.version,t.prefix_chars,
        t.settlement,t.paid,t.checked::text, {UNCERTAIN} and not coalesce(t.retry_ok,false) unresolved,
        count(*) over() from fm_calls c left join fm_call_trace t using(id)
        where c.book=%s order by unresolved desc,c.id desc limit %s offset %s""",(book,limit,offset)).fetchall()
    keys="id role model chapter started outcome estimated input hits job purpose attempt version prefix settlement paid checked unresolved".split()
    return dict(items=[dict(zip(keys,r)) for r in rows], total=rows[0][-1] if rows else 0)


def settle(db,book,doc):
    call,kind,paid=doc.get("id"),doc.get("settlement"),doc.get("paid")
    if type(call)!=int or kind not in ("paid","subscription","unbilled","release"):
        raise ValueError("请选择核对方式")
    if kind=="paid" and (type(paid) not in (float,int) or not math.isfinite(paid) or not 0<=paid<1e9):
        raise ValueError("请按账单填写实付金额")
    row=db.execute(f"""select {UNCERTAIN},c.outcome from fm_calls c
        where c.book=%s and c.id=%s for update""",(book,call)).fetchone()
    if not row or (row[1]=="started" and not row[0]):
        raise ValueError("请求不存在或仍在执行")
    old=db.execute("select checked::text from fm_call_trace where id=%s for update",(call,)).fetchone()
    if (old[0] if old else None)!=doc.get("checked"):
        raise ValueError("对账记录已变化，请刷新")
    if kind=="release":
        if not row[0] or doc.get("confirm") is not True:
            raise ValueError("重新请求可能重复计费，请明确确认")
        db.execute("""insert into fm_call_trace(id,retry_ok,checked) values(%s,true,now())
            on conflict(id) do update set retry_ok=true,checked=now()""",(call,))
    else:
        db.execute("""insert into fm_call_trace(id,settlement,paid,checked) values(%s,%s,%s,now())
            on conflict(id) do update set settlement=excluded.settlement,paid=excluded.paid,checked=now()""",
            (call,kind,paid if kind=="paid" else None))
    return dict(ok=True)
