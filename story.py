"""Chronological extraction with chapter and long-chapter checkpoints."""

import hashlib
import json

from psycopg.types.json import Jsonb

from lore import Fact, add_fact, state, validated  # noqa: F401 (v0.3 interface)
from model_router import chat

PROMPT = """你是校勘编辑。只根据 text 提取可复查的事实，主要人物、关系、状态变化、明确获知的信息、物资变化、事件、地点、势力、物品、世界规则和明确埋下的悬念。
输出 {"facts":[{"kind":"人物","subject":"本名","detail":"要点","aliases":["别称"],"quote":"连续原文"}]}。
kind 只可取 人物、状态、知情、物资、关系、别名、事件、地点、势力、物品、世界观、伏笔、发展、回收、规则、能力、债务。每条仅限同一自然段内的逐字引文，不能拼接不同段落。
每条必填 subject、detail、quote。quote 从 text 连续复制 2 到 120 字，禁止省略、改写或补标点，不要引章节标题。
关系加 target 表示另一人。别名必须加 entity_type 明确类型（人物、物品、地点或势力），subject 采用本名，target 是别称，两者须同见于引文。人物 aliases 同理。不能证实别称就不要合并。物品不能当人物，状态只描述人物。
知情要写明谁经什么渠道得知何事，不可把读者视角当成人物认知。物资写人物获得或消耗何物。两者 subject 均为人物。
状态可加 attribute、value 两个字符串，如 生死、死亡 或 所在地、成都。事件可加 time 原文时间。
对于确有悬念的线索用短名作 subject，发展和回收严格沿用 open_threads 或本章前面伏笔的 subject。普通未完事件不都是伏笔。
承诺和追查用债务，交代是否结清。能力、物品和伏笔用固定短名作 subject。可选字段 owner 持有人，quantity 数量整数，location 地点，condition 恢复条件，requires 前因，consequence 后果，facet 肉体或灵魂，via 信息渠道，scope 已知/未知/作者/误解，confidence 正文/传闻/猜测/谎言/对话，perspective 当前/回忆/预想，tick 只用于原文明确的可比时间序号。知情须写 target 具体消息、topic 稳定事件名、scope 已知/未知/公开/听说/存疑/误信/已纠正/作者、via 获知途径（不明填未说明）、audience 保密/线索/已揭露、belief 人物此刻相信的命题。不同事件绝不能相互覆盖。部分回收必须用发展，attribute 为进度，value 为部分回收。
同一人物异名需有叙述揭示并登记别名、原始称呼和类型，代词用在场者与对话上下文消歧，无法确认不补造。冒名、替身、分身及转世保留独立身份并记录关系，尽可能标出同名者的identity。不要用单次传闻合并。不推断人物内心，不把类比当事实。每条 detail 只写最关键的变化，不超过 40 个字。至多选 14 条，不要多余字段。若无可靠事实输出 {"facts":[]}。"""


def parts(text, size=7600):
    """Prefer natural boundaries, including for 100k-character single chapters."""
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            split = max(
                text.rfind(mark, start + size // 2, end) for mark in ("\n", "。", "！", "？", "；")
            )
            if split >= 0:
                end = split + 1
        yield text[start:end]
        start = end


def _snapshot(db, book, source, n):
    return state(db, book, origin=source, until=n - 1)


def pending_threads(db, book, origin, n):
    """Verify resolutions against committed earlier chapters, even in a parallel batch."""
    active = {}
    for kind, subject in db.execute(
        """select item->>'kind',item->>'subject'
        from fm_chapter c cross join lateral
          jsonb_array_elements(coalesce(c.facts,'[]'::jsonb) || c.manual)
          with ordinality as f(item,pos)
        where c.book=%s and ((c.origin=%s and c.n<%s) or (c.origin and not %s))
          and item->>'kind' in ('伏笔','回收')
          and not (item @> '{"identity_excluded":true}' or item @> '{"unresolved_identity":true}')
        order by c.origin desc,c.n,f.pos""", (book, origin, n, origin)
    ):
        if kind == "伏笔":
            active[subject] = None
        else:
            active.pop(subject, None)
    return list(active)


class ExtractionWindow:
    """Job-local history and canon, keyed by the exact original chapter versions.

    Only rows before the requested chapter are eligible. A changed or missing
    chapter invalidates its suffix. Author rulings can become visible later.
    Entity evidence and manual decisions are resolved again for each cutoff.
    """

    def __init__(self, book):
        import entity
        self.book = book
        self.scan = entity.PassageMatches()
        self.versions = {}
        self.history = []
        self.records = []
        self.addresses = {}

    def manifest(self, db, cut):
        versions = {n: (cid, ch, loc, proj, rev) for n, cid, ch, loc, proj, rev in db.execute(
            """select c.n,c.id,c.xmin::text,c.ctid::text,p.xmin::text,p.rev
            from fm_chapter c left join fm_projection p
              on p.book=c.book and p.lane='' and p.n=c.n
            where c.book=%s and c.origin and c.n<=%s""", (self.book,cut))}
        for n, ids in db.execute(
            """select f.n,array_agg(r.seq order by r.seq) from fm_ruling r
               join fm_canon f on f.id=r.fact where f.book=%s and f.lane=''
               and f.n<=%s and r.at_n<=%s group by f.n""", (self.book,cut,cut)
        ):
            if n in versions:
                versions[n] += (ids,)
        return versions

    def before(self, db, origin, n):
        import canon
        import entity
        import lore

        last = 0
        if origin:
            cut = n - 1
        else:
            cut, latest = db.execute("""select count(*) filter(where origin), count(*) filter(where not origin)
                from fm_chapter where book=%s""",(self.book,)).fetchone()
            last = min(n-1, latest)
        if not cut and not last:
            return lore.build([], 0, 0)
        canon.sync(db, self.book, cut)
        versions = self.manifest(db, cut)
        after = min((k for k in self.versions.keys() | versions.keys()
                     if self.versions.get(k) != versions.get(k)), default=cut+1) - 1
        if len(versions) != cut:
            return _snapshot(db, self.book, origin, n)
        hist = [x for x in self.history if x["chapter"] <= after]
        hist.extend(lore.history(db, self.book, until=cut, origin=True, after=after))
        extra = list(lore.history(db,self.book,until=last,origin=False,continuations_only=True)) if last else []
        if not hist and not extra:
            return lore.build([], cut, last)
        records = [x for x in self.records if x["n"] <= after]
        if after < cut:
            records.extend(canon.rows(db, self.book, cut, resolve=False, after=after, synced=True))
        addressed = {k:v for k,v in self.addresses.items() if v["n"] <= after}
        if after < cut:
            addressed.update(entity.source_addresses(db, self.book, cut, [x for x in records if x["n"] > after]))
        if versions != self.manifest(db, cut):
            return _snapshot(db, self.book, origin, n)
        if len(hist) + len(records) <= 64000:
            self.versions, self.history, self.records = versions, hist, records
            self.addresses = addressed
        data = records + [dict(x,n=x["chapter"],lane="",pos=x.get("pos")) for x in extra]
        result = entity.resolve(db, self.book, cut, data, scan=self.scan, addressed=addressed)
        # entity.apply decorates each row in place. Never retain these derived names.
        return lore.build(entity.apply([x.copy() for x in hist] + extra, result, graph=True), cut, last)


def _next(db, book, origin, start, end):
    return db.execute(
        """SELECT id,body,origin,n FROM fm_chapter
        WHERE book=%s AND facts IS NULL AND not exists(select from fm_outline o where o.chapter=fm_chapter.id and o.preface) AND origin=coalesce(%s::boolean,origin)
        AND n BETWEEN %s AND %s ORDER BY origin DESC,n LIMIT 1""",
        (book, origin, start, end or 2147483647),
    ).fetchone()


def _candidate(db, cid, raw, reason):
    if not isinstance(raw, dict):
        raw = {}
    keys = Fact.model_fields.keys()
    safe = {k: v[:300] for k, v in raw.items() if k in keys and isinstance(v, str) and "\0" not in v}
    # The raw provider response may be huge. Limit both storage and index size.
    if len(json.dumps(safe, ensure_ascii=False).encode()) > 1500:
        safe = {k: safe.get(k, "")[:85] for k in ("kind", "subject", "detail", "target", "quote")}
    db.execute(
        """INSERT INTO fm_proposal(chapter,detail,reason) VALUES(%s,%s,%s)
                  ON CONFLICT DO NOTHING""",
        (cid, Jsonb(safe), reason),
    )


def extract_pending(db, book, *, origin=None, start=1, end=None, progress=None):
    locked = db.execute("SELECT pg_try_advisory_lock(2048,hashtext(%s))", (book,)).fetchone()[0]
    if not locked:
        raise ValueError("本书已有提取任务，稍后重试")
    total = 0
    window = ExtractionWindow(book)
    try:
        while row := _next(db, book, origin, start, end):
            cid, body, source, n = row
            before = window.before(db, source, n)
            pending = [t["setup"]["subject"] for t in before["threads"] if not t["resolution"]]
            chars = [
                {"name": p["name"], "aliases": p["aliases"][:5]}
                for p in before["people"].values()
                if any(x in body for x in [p["name"], *p["aliases"]])
            ]
            items = []
            for i, part in enumerate(parts(body)):
                db.commit()
                if progress:
                    progress(total)
                digest = hashlib.sha256(part.encode()).hexdigest()
                saved = db.execute(
                    "SELECT items FROM fm_chunk WHERE chapter=%s AND part=%s AND digest=%s",
                    (cid, i, digest),
                ).fetchone()
                db.commit()
                if saved:
                    values = saved[0]
                else:
                    response = chat(
                        "EXTRACT", PROMPT, dict(text=part, open_threads=pending[-100:], known=chars[-50:])
                    )
                    values = response.get("facts")
                    if not isinstance(values, list) or len(values) > 100:
                        raise ValueError("模型缺少有效 facts 数组")
                accepted = []
                for raw in values:
                    try:
                        fact = validated(raw, part, pending)
                    except ValueError as error:
                        _candidate(db, cid, raw, str(error))
                        continue
                    if fact["kind"] == "伏笔" and fact["subject"] not in pending:
                        pending.append(fact["subject"])
                    if fact["kind"] == "回收":
                        pending.remove(fact["subject"])
                    add_fact(accepted, fact)
                    add_fact(items, fact)
                if values and not accepted:
                    db.commit()
                    raise ValueError(f"第 {n} 章本段没有通过证据验证的记忆，请复核")
                if not saved:
                    db.execute(
                        """INSERT INTO fm_chunk(chapter,part,digest,items) VALUES(%s,%s,%s,%s)
                         ON CONFLICT(chapter,part) DO UPDATE SET digest=excluded.digest,items=excluded.items""",
                        (cid, i, digest, Jsonb(accepted)),
                    )
                    db.commit()
            db.execute(
                "UPDATE fm_chapter SET facts=%s, revision=revision+1 WHERE id=%s AND facts IS NULL",
                (Jsonb(items), cid),
            )
            db.execute("DELETE FROM fm_chunk WHERE chapter=%s", (cid,))
            db.commit()
            total += 1
        return total
    finally:
        if db.info.transaction_status.name == "INERROR":
            db.rollback()
        db.execute("SELECT pg_advisory_unlock(2048,hashtext(%s))", (book,))


def draft(db, book, n, brief, query, blind=False, **options):
    from writing import compose

    return compose(db, book, n, brief, query, blind, chat=chat, **options)
