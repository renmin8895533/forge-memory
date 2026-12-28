"""Versioned read-only coordinates for legacy quotes. Not a fact approval path."""
import hashlib
from collections import Counter

from psycopg.types.json import Jsonb


def init(db):
    db.execute("""
    create table if not exists fm_anchor(
      fact text primary key references fm_canon on delete cascade,
      data jsonb not null, created timestamptz not null default now());
    create table if not exists fm_anchor_policy(
      book text primary key, enabled boolean not null, seq bigint not null,
      counts jsonb not null, changed timestamptz not null default now());
    """)


def policy(db, book):
    row = db.execute("select enabled,seq,counts from fm_anchor_policy where book=%s", (book,)).fetchone()
    return dict(enabled=row[0], seq=row[1], counts=row[2]) if row else dict(enabled=False, seq=0, counts={})


def locate(body, revision, facts):
    from canon import SourceAnchors

    locator = SourceAnchors(body, revision)
    for ref, value in facts:
        if not value.get("pos"):
            yield ref, locator.locate(value.get("quote"), revision)


def save(db, located):
    with db.cursor() as cur:
        cur.executemany(
            """insert into fm_anchor(fact,data) values(%s,%s)
            on conflict(fact) do update set data=excluded.data,created=now()
            where fm_anchor.data is distinct from excluded.data""",
            [(ref, Jsonb(anchor)) for ref, anchor in located],
        )


def updated(db, book, n, rev, body):
    if not policy(db, book)["enabled"]:
        return
    missing = db.execute(
        """select id,data from fm_canon where book=%s and lane='' and n=%s and rev=%s and not(data?'pos')""",
        (book, n, rev),
    ).fetchall()
    if missing:
        save(db, locate(body, rev, missing))


def scan(db, book, persist=False):
    """Check only projected original facts. Never rewrite prose, judgments or existing single spans."""
    counts = Counter()
    chapters = db.execute(
        """select c.n,c.revision,c.body from fm_chapter c join fm_projection p
           on p.book=c.book and p.n=c.n and p.lane='' and p.rev=c.revision
           where c.origin and c.book=%s order by c.n""" + (" for share of c" if persist else ""),
        (book,),
    ).fetchall()
    rows = {}
    for n, rev, ref, value in db.execute(
        """select n,rev,id,data from fm_canon join fm_projection using(book,lane,n,rev)
           where book=%s and lane=''""", (book,)
    ):
        rows.setdefault((n,rev), []).append((ref,value))
    for n, rev, body in chapters:
        values = rows.get((n,rev), [])
        batch = list(locate(body, rev, values))
        counts["original"] += len(values) - len(batch)
        counts.update(a["status"] for _, a in batch)
        if persist and batch:
            save(db, batch)
    return dict(counts)


def control(db, book, doc):
    op = doc.get("op")
    if op not in ("rebuild", "disable"):
        raise ValueError("请明确启用或关闭跨段定位")
    db.execute("select pg_advisory_xact_lock(hashtextextended(%s,41))", (book,))
    old = policy(db, book)
    if doc.get("seq") != old["seq"]:
        raise ValueError("定位设置已更新，请刷新页面")
    enabled = op == "rebuild"
    counts = scan(db, book, True) if enabled else old["counts"]
    db.execute("""insert into fm_anchor_policy values(%s,%s,%s,%s,now())
        on conflict(book) do update set enabled=excluded.enabled,seq=excluded.seq,
        counts=excluded.counts,changed=now()""", (book,enabled,old["seq"]+1,Jsonb(counts)))
    return policy(db, book)


def attach(db, book, items):
    state = policy(db, book)
    pending = {x["id"]: x for x in items if not x["lane"] and not x.get("pos")}
    if state["enabled"] and pending:
        for ref, anchor, valid in db.execute(
            """select a.fact,a.data,c.rev=s.revision and
               a.data->>'digest'=encode(sha256(convert_to(s.body,'UTF8')),'hex')
            from fm_anchor a join fm_canon c on a.fact=c.id
            join fm_chapter s on c.book=s.book and c.n=s.n and s.origin
            where c.book=%s and c.lane='' and a.fact=any(%s)""", (book,list(pending))
        ):
            pending[ref]["anchor"] = anchor if valid else dict(status="stale",spans=[])
    return state


def chapter(db, book, n, revision, body):
    if not policy(db, book)["enabled"]:
        return []
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return [dict(id=ref,quote=quote,**a) for ref,quote,a in db.execute(
        """select c.id,c.data->>'quote',a.data from fm_anchor a join fm_canon c on c.id=a.fact
           where c.book=%s and c.n=%s and c.rev=%s and c.lane='' and a.data->>'digest'=%s
           order by c.slot""", (book,n,revision,digest)
    )]
