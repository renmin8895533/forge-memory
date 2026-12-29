"""Evidence, identities and chronological state derived from immutable chapter text."""

import hashlib
import re
import unicodedata
from collections import defaultdict
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal[
        "人物",
        "状态",
        "别名",
        "关系",
        "事件",
        "地点",
        "势力",
        "世界观",
        "物品",
        "伏笔",
        "发展",
        "回收",
        "知情",
        "物资", "债务","能力","规则",
    ]
    subject: str = Field(min_length=1, max_length=80)
    detail: str = Field(min_length=1, max_length=300)
    quote: str = Field(min_length=2, max_length=300)
    target: str = Field(default="", max_length=80)
    entity_type: Literal["", "人物", "物品", "地点", "势力", "世界观","事件","能力"] = ""
    aliases: list[str] = Field(default_factory=list, max_length=12)
    # Identifiers distinguish namesakes. Empty = normal name resolution.
    identity: str = Field(default="", max_length=80)
    target_identity: str = Field(default="", max_length=80)
    attribute: str = Field(default="", max_length=40)
    value: str = Field(default="", max_length=120)
    due: int | None = Field(default=None, ge=1, le=1000000)
    time: str = Field(default="", max_length=100)
    tick: int | None = None
    quantity: int | None = None
    pos: int | None = Field(default=None,ge=1)
    owner: str = Field(default="",max_length=80)
    location: str = Field(default="",max_length=120)
    scope: str = Field(default="",max_length=80)
    topic: str = Field(default="",max_length=120)
    audience: str = Field(default="",max_length=20)
    belief: str = Field(default="",max_length=120)
    perspective: str = Field(default="",max_length=80)
    confidence: str = Field(default="",max_length=40)
    via: str = Field(default="",max_length=120)
    condition: str = Field(default="",max_length=120)
    reason: str = Field(default="",max_length=120)
    consequence: str = Field(default="",max_length=120)
    requires: str = Field(default="",max_length=120)
    facet: str = Field(default="",max_length=60)


def init(db):
    db.execute("""
    ALTER TABLE fm_chapter ADD COLUMN IF NOT EXISTS manual jsonb NOT NULL DEFAULT '[]';
    ALTER TABLE fm_chapter ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
    CREATE TABLE IF NOT EXISTS fm_edits(
      id bigserial PRIMARY KEY,chapter bigint NOT NULL REFERENCES fm_chapter ON DELETE CASCADE,
      previous jsonb NOT NULL,revision integer NOT NULL,op text NOT NULL,proposal bigint,
      created timestamptz NOT NULL DEFAULT now(), UNIQUE(chapter,revision));
    CREATE TABLE IF NOT EXISTS fm_proposal(
      id bigserial PRIMARY KEY, chapter bigint NOT NULL REFERENCES fm_chapter ON DELETE CASCADE,
      detail jsonb NOT NULL, reason text NOT NULL, status text NOT NULL DEFAULT 'pending',
      UNIQUE(chapter,detail));
    CREATE TABLE IF NOT EXISTS fm_chunk(
      chapter bigint NOT NULL REFERENCES fm_chapter ON DELETE CASCADE,
      part integer NOT NULL, digest text NOT NULL, items jsonb NOT NULL, PRIMARY KEY(chapter,part));
    """)


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def recover_quote(quote, body):
    if len(quote.splitlines()) != 1:
        raise ValueError("引文必须来自同一段")
    if quote in body:return quote
    for line in body.splitlines():
        try:return _in_line(quote,line)
        except ValueError:pass
    raise ValueError("引文未在本章找到或跨段")

def _in_line(quote, body):
    if quote in body:
        return quote
    # Allow the model to change spaces, line wrapping and punctuation width only.
    # Persist the exact source slice, never the model's paraphrase.
    mapping = []
    letters = []
    for i, char in enumerate(body):
        if not char.isspace():
            s = unicodedata.normalize("NFKC", char)
            letters.append(s)
            mapping.extend([i] * len(s))
    needle = re.sub(r"\s+", "", unicodedata.normalize("NFKC", quote))
    pos = "".join(letters).find(needle)
    if pos < 0 or len(needle) < 2:
        raise ValueError("引文未在本章找到")
    return body[mapping[pos] : mapping[pos + len(needle) - 1] + 1]


def validated(raw, body, pending=None):
    try:
        fact = Fact.model_validate(raw)
    except ValidationError as exc:
        raise ValueError("记忆字段不符合要求") from exc
    if any(not alias.strip() or len(alias) > 80 for alias in fact.aliases):
        raise ValueError("别名为空或过长")
    if any(
        "\x00" in f
        for f in [*fact.aliases, *(v for v in fact.model_dump().values() if isinstance(v, str))]
    ):
        raise ValueError("记忆含非法字符")
    quote = recover_quote(fact.quote, body)
    if len(quote) > 300:
        raise ValueError("引文过长")
    if fact.kind in ("关系", "别名") and (
        not fact.target
        or (
            normalize(fact.subject) == normalize(fact.target)
            and not (fact.identity and fact.target_identity and fact.identity != fact.target_identity)
        )
    ):
        raise ValueError("关系或别名需要两个不同的对象")
    if fact.kind == "别名" and not all(
        normalize(x) in normalize(quote) for x in (fact.subject, fact.target)
    ):
        raise ValueError("别名需要同时包含姓名和别称的证据")
    if fact.aliases and (
        fact.kind != "人物"
        or not all(normalize(x) in normalize(quote) for x in (fact.subject, *fact.aliases))
    ):
        raise ValueError("人物别名缺少共同引文")
    if bool(fact.attribute) != bool(fact.value):
        raise ValueError("状态的属性和值必须成对出现")
    if pending is not None and fact.kind in ("发展", "回收") and fact.subject not in pending:
        raise ValueError("找不到对应的未回收伏笔")
    out = fact.model_dump(exclude_defaults=True)
    out.update(quote=quote, target=fact.target)
    return out


def add_fact(items, fact):
    if not any(
        all(
            x.get(k, "") == fact.get(k, "")
            for k in (
                "kind",
                "subject",
                "target",
                "quote",
                "detail",
                "identity",
                "target_identity",
                "attribute",
                "value",
                "entity_type",
                "topic","scope","via","audience","belief","perspective","tick",
                "time",
                "aliases",
                "due",
            )
        )
        for x in items
    ):
        items.append(fact)


def tag(row):
    return hashlib.sha256(
        repr((row["origin"], row["chapter"], row["slot"], row["revision"])).encode()
    ).hexdigest()[:16]


def history(db, book, *, until=None, origin=None, after=0, continuations_only=False):
    """An original chapter cutoff never includes the continuation, even if it exists."""
    rows = db.execute(
        """SELECT origin,n,facts,manual,revision FROM fm_chapter
        WHERE book=%s AND (facts IS NOT NULL OR manual!='[]'::jsonb) AND n>%s AND (not %s OR NOT origin)
          AND (%s::int IS NULL OR %s::boolean IS NULL OR
               (origin AND (NOT %s OR n<=%s)) OR (NOT origin AND NOT %s AND n<=%s))
        ORDER BY origin DESC,n""",
        (book, after, continuations_only, until, origin, origin, until, origin, until),
    )
    for source, n, items, manual, revision in rows:
        for i, item in enumerate([*(items or []), *manual]):
            row = dict(item, origin=source, chapter=n, slot=i, revision=revision)
            row["id"] = tag(row)
            yield row


def identities(rows):
    """Resolve only unambiguous aliases. Never join two explicit identities on a shared nickname."""
    from functools import lru_cache
    norm = lru_cache(maxsize=4096)(normalize)
    names = defaultdict(set)
    display = {}
    pinned = set()
    for item in rows:
        if item.get('unresolved_identity') or item.get('rejected') or item.get('context_identity'):
            continue
        if item.get('locked') and item.get('identity') == item['subject']:
            pinned.add(norm(item['subject']))
        if item["kind"] not in ("人物", "别名", "关系", "状态", "知情", "物资"):
            continue
        if item["kind"] == "别名" and item.get("entity_type") != "人物":
            continue
        name = item["subject"]
        if item["kind"] in ("人物", "别名") or item.get("identity"):
            canonical = item.get("identity") or name
            display.setdefault(norm(canonical), canonical)
            names[norm(name)].add(norm(canonical))
            aliases = (
                item.get("aliases", [])
                if item["kind"] == "人物"
                else ([item["target"]] if item["kind"] == "别名" else [])
            )
            for alias in aliases:
                names[norm(alias)].add(norm(canonical))
        if item.get("target_identity"):
            key = norm(item["target_identity"])
            names[norm(item["target"])].add(key)
            display.setdefault(key, item["target_identity"])
    # Some models introduce an alias in one chapter as a stand-alone person.
    # Follow explicit alias edges, but keep multi-owner names unresolved.
    linked = defaultdict(set)
    for item in rows:
        if item.get('rejected') or item.get('context_identity') or item.get("unresolved_identity") or (item.get("kind") == "别名" and item.get("entity_type") != "人物"):
            continue
        if item.get("kind") not in ("人物","别名","关系","状态","知情","物资"):continue
        aliases = [item["target"]] if item["kind"] == "别名" else item.get("aliases", [])
        for alias in aliases:
            linked[norm(alias)].add(norm(item.get("identity") or item["subject"]))
    for alias, owners in names.items():
        # A bare mention is not a second owner. Preserve explicit author locks.
        if alias not in pinned and len(owners) > 1 and alias in owners:
            owners.discard(alias)
    for alias, owners in linked.items():
        owners = owners - {alias}
        if alias not in pinned and len(owners) == 1 and not (names[alias] - {alias} - owners):
            names[alias] = owners

    def resolve(s, identity=""):
        key = norm(s)
        if identity and (norm(identity) != key or key in pinned):
            return identity
        seen = set()
        while len(names.get(key, ())) == 1:
            nxt = next(iter(names[key]))
            if nxt == key:
                break
            if key in seen:
                return s
            seen.add(key)
            key = nxt
        if len(names.get(key, ())) > 1:
            return None
        return display.get(key, s)

    clashes = [
        dict(name=key, candidates=sorted(display.get(x, x) for x in owners))
        for key, owners in names.items()
        if len(owners) > 1
    ]
    return resolve, clashes


def build(rows, source_count, latest_n):
    # v0.3 and early model output can contain untyped nicknames of places or
    # weapons. Evidence for other named people is required before making a node.
    people = {r["subject"] for r in rows if r["kind"] in ("人物", "关系", "状态", "知情", "物资")}
    people.update(r["target"] for r in rows if r["kind"] == "关系")
    objects = {r["subject"]: r["kind"] for r in rows if r["kind"] in ("地点", "势力", "物品", "世界观")}
    rows = [
        dict(
            r,
            entity_type=(
                "人物"
                if r["subject"] in people and r["subject"] not in objects
                else objects.get(r["subject"], "")
            ),
        )
        if r["kind"] == "别名" and not r.get("entity_type") and not r.get("unresolved_identity")
        else r
        for r in rows
    ]
    resolve, clashes = identities(rows)
    profiles = {}
    graph = {}
    threads = []
    active = {}
    events = []
    entities = defaultdict(dict)
    flags = []

    def person(name):
        return profiles.setdefault(name, dict(name=name, aliases=[], states={}, history=[]))

    for item in rows:
        kind = item["kind"]
        key = item["subject"]
        if item.get("identity_excluded"):
            continue
        if item.get("unresolved_identity"):
            flags.append(dict(reason="称谓存在歧义，请在人物与实体消歧中核实",fact=item))
            continue
        if kind == "别名" and item.get("entity_type") != "人物":
            if not item.get("entity_type"):
                flags.append(dict(reason="别名尚未确认实体类型", fact=item))
            else:
                entities[item["entity_type"]][key] = item
            continue
        if kind in ("人物", "别名", "关系", "状态", "知情", "物资"):
            who = resolve(key, item.get("identity"))
            if not who:
                flags.append(dict(reason="同名人物待消歧", fact=item))
                continue
            p = person(who)
            for alias in [key, *item.get("aliases", []), *([item["target"]] if kind == "别名" and not item.get("context_identity") else [])]:
                if alias != who and alias not in p["aliases"]:
                    p["aliases"].append(alias)
            if kind == "关系":
                target = resolve(item["target"], item.get("target_identity"))
                if not target or target == who:
                    flags.append(dict(reason="关系对象待消歧", fact=item))
                    continue
                person(target)
                edge = graph.setdefault((who, target), dict(history=[]))
                edge.update(item)
                edge.update(subject=who, target=target)
                edge["history"].append(item)
                continue
            p["history"].append(item)
            if item.get("attribute"):
                p["states"][item["attribute"]] = item
        elif kind == "伏笔":
            ordinal = item["chapter"] + (0 if item["origin"] else source_count)
            if key in active:
                active[key]["developments"].append(item)
            else:
                t = dict(
                    setup=item,
                    developments=[],
                    resolution=None,
                    due=item.get("due") or ordinal + 30,
                    status="埋设",
                )
                threads.append(t)
                active[key] = t
        elif kind in ("发展", "回收"):
            t = active.get(key)
            if not t:
                flags.append(dict(reason="未匹配到伏笔", fact=item))
            elif kind == "发展":
                t["developments"].append(item)
                if item.get("due"):
                    t["due"] = item["due"]
            else:
                t["resolution"] = item
                del active[key]
        elif kind in ("地点", "势力", "物品", "世界观"):
            entities[kind][key] = item
        if kind not in ("伏笔", "回收", "发展"):
            events.append(item)
    for t in threads:
        t["overdue"] = not t["resolution"] and source_count + latest_n > t["due"]
        t["status"] = (
            "已回收"
            if t["resolution"]
            else ("已逾期" if t["overdue"] else ("发展中" if t["developments"] else "已埋设"))
        )
    return dict(
        nodes=sorted(profiles),
        people=profiles,
        edges=list(graph.values()),
        threads=threads,
        recent=events[-30:],
        entities={k: list(v.values()) for k, v in entities.items()},
        ambiguous=clashes,
        flags=flags,
    )


def state(db, book, *, until=None, origin=None, frame=None):
    source, last = db.execute(
        """SELECT count(*) FILTER(WHERE origin), count(*) FILTER(WHERE NOT origin)
                             FROM fm_chapter WHERE book=%s""",
        (book,),
    ).fetchone()
    if until is not None:
        if origin:
            source, last = min(source, until), 0
        else:
            last = min(last, until)
    import entity
    items=list(history(db,book,until=until,origin=origin))
    if not items:return build([],source,last)
    import canon
    if frame is not None and not last and frame["cut"] == source:
        result = frame["solution"]
    else:
        data=canon.rows(db,book,source,resolve=False)
        data.extend(dict(x,n=x["chapter"],lane="",pos=x.get("pos")) for x in items if not x["origin"])
        result=entity.resolve(db,book,source,data)
    state=build(entity.apply(items,result,graph=True),source,last)
    for name,person in state['people'].items():
        p=result['index'].get(('人物',name))
        if p:person['character_id']=p['character_id']
    state["identity_pending"]=sum(d["status"]=="待核" for d in result["decisions"])
    return state


def timeline(db, book, query="", kind="", origin=None, offset=0, limit=50):
    query = normalize(query)
    rows = [
        r
        for r in history(db, book)
        if (not kind or kind == r["kind"])
        and (origin is None or origin == r["origin"])
        and (
            not query
            or query
            in normalize(
                " ".join(
                    str(r.get(k, ""))
                    for k in (
                        "subject",
                        "target",
                        "detail",
                        "quote",
                        "identity",
                        "target_identity",
                        "aliases",
                        "time",
                    )
                )
            )
        )
    ]
    return dict(total=len(rows), items=rows[offset : offset + limit])


def proposals(db,book,dismissed=False,offset=0,limit=500):
    return [
        dict(id=id, origin=source, chapter=n, fact=item, reason=reason)
        for id, source, n, item, reason in db.execute(
            """SELECT p.id,c.origin,c.n,p.detail,p.reason
             FROM fm_proposal p JOIN fm_chapter c ON c.id=p.chapter
             WHERE c.book=%s AND p.status=%s ORDER BY c.origin DESC,c.n,p.id LIMIT %s OFFSET %s""",
            (book,'dismissed' if dismissed else 'pending',limit,offset),
        )
    ]


def edit(db, book, origin, n, op, fact=None, slot=None, revision=None, proposal=None):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    row = db.execute(
        """SELECT id,body,facts,manual,revision FROM fm_chapter
                   WHERE book=%s AND origin=%s AND n=%s FOR UPDATE""",
        (book, origin, n),
    ).fetchone()
    if not row:
        raise LookupError("找不到要编辑的章节")
    cid, body, items, manual, version = row
    if op=="restore":
        if not db.execute("update fm_proposal set status='pending' where id=%s and chapter=%s and status='dismissed' returning id",(proposal,cid)).fetchone():
            raise ValueError("该项未被忽略或不属于本章")
        return dict(revision=version)
    if proposal is not None:
        ok = db.execute(
            """UPDATE fm_proposal SET status=%s WHERE id=%s AND chapter=%s
                         AND status='pending' RETURNING id""",
            ("dismissed" if op == "dismiss" else "accepted", proposal, cid),
        ).fetchone()
        if not ok:
            raise ValueError("该条记录已处理或不属于本书")
        if op == "dismiss":
            return dict(revision=version)
    if op == "undo":
        if revision != version or not version or proposal is not None:
            raise ValueError("请刷新后再撤销")
        prev = db.execute(
            "SELECT previous,proposal,op FROM fm_edits WHERE chapter=%s AND revision=%s", (cid, version)
        ).fetchone()
        if not prev or prev[2] == "undo":
            raise ValueError("此版本不是可撤销的人工修改")
        if prev[1]:
            db.execute(
                "UPDATE fm_proposal SET status='pending' WHERE id=%s AND chapter=%s", (prev[1], cid)
            )
    db.execute(
        """INSERT INTO fm_edits(chapter,previous,revision,op,proposal)
                  VALUES(%s,%s,%s,%s,%s)""",
        (cid, Jsonb(dict(items=items, manual=manual)), version + 1, op, proposal),
    )
    if op == "undo":
        items, manual = prev[0]["items"], prev[0]["manual"]
    elif op in ("replace", "remove"):
        if revision != version or slot is None or not 0 <= slot < len(items or []) + len(manual):
            raise ValueError("该章记忆已变更，请刷新后再编辑")
        seq, idx = (items, slot) if slot < len(items or []) else (manual, slot - len(items or []))
        if op == "remove":
            del seq[idx]
        else:
            seq[idx] = validated(fact, body)
    elif op == "add":
        value = validated(fact, body)
        if value not in (items or []):
            add_fact(manual, value)
    else:
        raise ValueError("未知的记忆编辑动作")
    db.execute(
        "UPDATE fm_chapter SET facts=%s,manual=%s,revision=revision+1 WHERE id=%s",
        (Jsonb(items) if items is not None else None, Jsonb(manual), cid),
    )
    return dict(revision=version + 1)
