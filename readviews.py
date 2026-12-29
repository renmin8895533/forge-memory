"""Bounded projections for interactive reads. The writer always reads its own transaction."""

from collections import Counter, OrderedDict
from threading import Lock
from time import monotonic

import canon
import entity
import lore


# Do not hold a database lock while waiting for another request to build the
# same projection. At most two books, or roughly one large novel, per worker.
_LIMIT = 32000
_TTL = 300
_pool = OrderedDict()
_guard = Lock()
_stripes = [Lock() for _ in range(16)]


def clear():
    with _guard:
        _pool.clear()


def _stamp(db, book):
    # These are MVCC version tags, not a time window. Even an in-place
    # correction, undo, deletion or review changes the visible row set.
    # Only inspect tuple headers; never hash the book or its embeddings.
    return db.execute("""
        with changes as (
          select 'ch' t, c.ctid id, c.xmin x from fm_chapter c where book=%(b)s
          union all select 'p',p.ctid,p.xmin from fm_projection p where book=%(b)s and lane=''
          union all select 'f',f.ctid,f.xmin from fm_canon f where book=%(b)s and lane=''
          union all select 'r',r.ctid,r.xmin from fm_ruling r join fm_canon f on f.id=r.fact
             where f.book=%(b)s and f.lane=''
          union all select 'l',l.ctid,l.xmin from fm_identity_log l
             where book=%(b)s and lane='' and (manual or data->>'op'='review')
          union all select 'b',b.ctid,b.xmin from fm_review_basis b where book=%(b)s
        )
        select md5(string_agg(t||id::text||':'||x::text,',' order by t,id))
          from changes""", {"b": book}).fetchone()[0]


def _remember(key, signature, frame):
    graph = frame.get("graph") or {}
    weight = len(frame["items"]) + len(graph.get("threads", [])) + len(graph.get("nodes", []))
    if not signature or weight > _LIMIT:
        return
    with _guard:
        _pool[key] = (signature, monotonic(), weight, frame)
        _pool.move_to_end(key)
        while len(_pool) > 2 or sum(x[2] for x in _pool.values()) > _LIMIT:
            _pool.popitem(last=False)


def snapshot(db, book, graph=False):
    """Called only at the start of an authenticated, latest-original read."""
    key = (db.info.host, db.info.port, db.info.dbname, book)
    with _stripes[hash(key) % len(_stripes)]:
        stamp = _stamp(db, book)
        with _guard:
            cached = _pool.get(key)
            if cached and (cached[0] != stamp or monotonic()-cached[1] > _TTL):
                del _pool[key]
                cached = None
            if cached:
                _pool.move_to_end(key)
        if cached and (not graph or "graph" in cached[3]):
            return cached[3]
        if cached:
            frame = cached[3].copy()
        else:
            cut = db.execute("select coalesce(max(n),0) from fm_chapter where book=%s and origin",
                             (book,)).fetchone()[0]
            rows = canon.rows(db, book, cut, resolve=False)
            result = entity.resolve(db, book, cut, rows)
            items = canon.project(entity.apply(rows, result))
            frame = dict(cut=cut, solution=result, items=items)
        if graph:
            frame["graph"] = lore.state(db, book, frame=frame)
        # Reading can synchronize legacy projections and record evidence.
        # Never publish a failed transaction or a version racing a write.
        after = _stamp(db, book)
        db.commit()
        if stamp == after:
            _remember(key, stamp, frame)
        return frame


def _page(items, q):
    offset = min(q.offset, max(0, (len(items)-1)//q.limit) * q.limit)
    return dict(items=items[offset:offset+q.limit], total=len(items), offset=offset)


def _brief(fact):
    return {k: fact[k] for k in ("id","origin","chapter","revision","subject","detail","slot") if k in fact}


def present(g, q):
    """Return only the visible panel. The legacy graph contract stays intact."""
    if q.mode == "threads":
        counts = Counter(t["status"] for t in g["threads"])
        items = [t for t in g["threads"] if not q.query or t["status"] == q.query]
        return dict(_page(items, q), counts=dict(counts), all=len(g["threads"]))
    if q.mode == "review":
        return dict(_page(g["flags"], q), ambiguous=g["ambiguous"],
                    identity_pending=g.get("identity_pending", 0))
    if q.mode == "entities":
        return _page(g["entities"].get(q.query, []), q)
    if q.mode not in ("overview", "people"):
        return g
    scores = Counter()
    for x in g["edges"]:
        scores.update((x["subject"], x["target"]))
    names = sorted(g["nodes"], key=lambda n: -scores[n])
    name = q.query if q.query in g["people"] else next(iter(names), "")
    edges = [x for x in g["edges"] if name in (x["subject"], x["target"])]
    if q.mode == "overview":
        pending = sorted((t for t in g["threads"] if not t["resolution"]), key=lambda t: t["due"])
        return dict(
            ordered=True, nodes=names[:1], node_count=len(names),
            edges=[{k: v[k] for k in ("subject", "target", "detail")} for v in edges],
            pending=len(pending), threads=[dict(setup=_brief(t["setup"]), status=t["status"],
                overdue=t["overdue"], due=t["due"]) for t in pending[:4]],
            recent=[_brief(x) for x in g["recent"][-3:]],
        )
    who = g["people"].get(name)
    return dict(
        ordered=True, nodes=names, edge_count=len(g["edges"]),
        edges=[{k: x[k] for k in ("subject", "target", "detail")} for x in edges],
        relations=_page([r for x in edges for r in x["history"]], q),
        people={name: dict(who, history=who["history"][-12:])} if who else {},
        entity_counts={k: len(v) for k,v in g["entities"].items()},
    )
