"""Event-sourced story facts. Source and manuscript snapshots are disjoint."""

import hashlib
import json
import re
from collections import defaultdict
from time import perf_counter

from psycopg.types.json import Jsonb

import archive_pg as pg
import citations

KINDS = "人物 状态 别名 知情 关系 事件 地点 势力 物品 物资 世界观 伏笔 发展 回收 能力 债务 规则".split()
FIELDS = "topic audience belief entity_type subject identity target target_identity kind attribute value detail quote time owner location condition reason via scope confidence effect consequence requires perspective facet".split()
HIGH = {
    "死亡",
    "失踪",
    "被囚",
    "封印",
    "隐居",
    "失联",
    "退场",
    "假死",
    "疑似死亡",
    "复活",
    "灵魂残留",
    "夺舍",
    "转生",
    "已回收",
    "已废弃",
    "已否定",
    "已改写",
    "决裂",
    "和解",
    "已毁",
    "转交",
    "失去",
    "耗尽",
    "已完成",
    "取消",
}
CLOSED = {"已回收", "已废弃", "已否定", "已改写", "已完成", "取消"}
ABSENT = {
    "死亡",
    "失踪",
    "被囚",
    "封印",
    "退场",
    "隐居",
    "失联",
    "假死",
    "疑似死亡",
    "灵魂残留",
    "夺舍",
    "转生",
}
HEDGES = r"传闻|听说|据说|谣言|似乎|猜测|怀疑|可能|多半|自称|谎称|误以为|以为|疑似|声称|或许|未证实"
UNKNOWN = {"传闻", "猜测", "谎言", "误解", "推测", "未核实", "对话"}
PROMPT = """另附 changes 数组。人物异名必须提供同段身份揭示，kind=别名 时 subject 为主名称，target 为别称，entity_type 为类型。不要把同名、冒名等同于别名。限本章已兑现的事实变更，不把计划当事实。每条含 kind、subject、detail、quote（同一自然段逐字连续引文，6至70字，若有重复须带同段独有的上下文，不跨段拼接）。kind 限人物、状态、别名、关系、知情、伏笔、发展、回收、能力、物品、事件、地点、规则、债务。伏笔和债务用既有短名，部分回收须明确。status 请用 attribute 和 value 成对描述，如 生死/死亡、位置/东门、持有/转交。知情的 subject 是人物，target 是秘密内容，topic 采用稳定事件名，scope 为已知/未知/误信/听说/存疑/已纠正/作者/公开，via 记传播途径，不明写未说明，belief 仅写该角色实际相信的命题，audience 为保密/线索/已揭露。读者知道与角色知道分别记录。可选 time 故事时间、tick 明确可比的故事时间序号、perspective 当前/回忆/预想、condition 重新生效条件、owner 持有人、quantity 数量、location 地点、requires 前因、consequence 后果、facet 肉体或魂魄、confidence 正文/传闻/猜测/谎言/对话。新承诺必须登记债务。"""
RULES = """以校验资料为约束。历史、传闻、角色知识和计划分别处理，人物只知道其有证据获知的事。禁止凭空复活、重开已废弃或已完结线索、恢复物品或能力。久未露面要先建立因果和路程。回忆不能改变现状。冲突时核对原文，未证实不作为事实。不得为满足结局而编造例外。"""


def init(db):
    db.execute("""
 CREATE TABLE IF NOT EXISTS fm_canon(
 id text primary key,book text not null,lane text not null,n int not null,rev int not null,
 slot int not null,data jsonb not null,recorded timestamptz default now(),
 unique(book,lane,n,rev,slot));
 CREATE INDEX IF NOT EXISTS fm_canon_scope ON fm_canon(book,lane,n,rev);
 CREATE TABLE IF NOT EXISTS fm_projection(book text,lane text,n int,rev int,primary key(book,lane,n));
 CREATE TABLE IF NOT EXISTS fm_ruling(
 seq bigserial primary key, fact text references fm_canon, action text not null,
 correction jsonb not null,reason text not null,at_n int not null,recorded timestamptz default now());
 CREATE INDEX IF NOT EXISTS fm_ruling_ref ON fm_ruling(fact,seq);
 CREATE TABLE IF NOT EXISTS fm_risk(job text,n int,stage text,report jsonb,created timestamptz default now(),primary key(job,n,stage));
 """)


def ident(*keys):
    return hashlib.sha256(json.dumps(keys, ensure_ascii=False).encode()).hexdigest()[:24]


class SourceAnchors:
    """Read-only coordinates for legacy evidence. Never change a fact's validity."""

    def __init__(self, body, revision):
        self.body = body
        self.revision = revision
        self.digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        self.bounds = []
        cursor = 0
        for part in paragraphs(body):
            start = body.index(part, cursor)
            cursor = start + len(part)
            self.bounds.append((start, cursor))

    def locate(self, quote, revision):
        """Offsets are half-open Unicode code-point ranges, with original gaps intact."""
        result = dict(revision=self.revision, digest=self.digest, spans=[])
        if revision != self.revision:
            return dict(result, status="stale")
        if not isinstance(quote, str) or not quote.strip():
            return dict(result, status="missing")
        start = self.body.find(quote)
        if start < 0:
            return dict(result, status="missing")
        if self.body.find(quote, start + 1) >= 0:
            return dict(result, status="multiple")
        end = start + len(quote)
        spans = [
            dict(pos=i, start=max(0, start - a), end=min(end, b) - a)
            for i, (a, b) in enumerate(self.bounds, 1)
            if a < end and b > start
        ]
        if not spans:
            return dict(result, status="missing")
        return dict(result, status="unique", start=start, end=end, spans=spans)


def paragraphs(body):
    return [
        s[i : i + 480].strip()
        for s in body.splitlines()
        for i in range(0, len(s), 480)
        if s[i : i + 480].strip()
    ]


# A mention of a death, disappearance or return may describe somebody else,
# a place name, a quotation or a counterfactual. Bind the predicate to its actor.
LIFE = (
    (r"(?:以|借|佯装)?(?:假死|诈死)", "假死"),
    (r"疑似死亡|生死未卜", "疑似死亡"),
    (r"复活|死而复生|还阳", "复活"),
    (r"仅剩残魂|只剩残魂|灵魂残留|意识残留", "灵魂残留"),
    (r"(?:被)?夺舍", "夺舍"),
    (r"转生", "转生"),
    (r"失踪|去向不明|下落不明", "失踪"),
    (r"失联", "失联"),
    (r"被囚|被关押|入狱", "被囚"),
    (r"(?:被|遭)?封印", "封印"),
    (r"退场", "退场"),
    (r"隐居", "隐居"),
    (r"脱困|解封|生还|未死|没死|活着|归来|获释|重现", "活动"),
    (
        r"死亡(?=$|[了时后，。；！、…\s])|已死|身亡|死去|死于|死在|阵亡|被杀|去世|断气|死了|咽气|毙命|战死|遇难",
        "死亡",
    ),
)
LIFE_PREFIX = re.compile(
    r"^(?:[，,：:\s]|已(?:经)?|当场|早就|突然|终于|仍然|依然|依旧|还|早已|就此|彻底|不幸|被证实|确实|确认|最终|如今|曾经|多年前|昨日|昨天|昨夜|今晨|前日|当晚|当年|于[^，。；！？]{1,8}?(?=死于|去世|失踪|遇难|战死)){0,5}"
)


def lifecycle(x, text, *, implicit=True):
    clauses = [text] if implicit else []
    for name in [x["subject"], *x.get("aliases", [])]:
        if name:
            clauses.extend(text[m.end() :] for m in re.finditer(re.escape(name), text))
    for clause in clauses:
        line = clause.strip()[:48]
        # Preserve the 已 in 已死 when removing adverbs.
        predicate = line[LIFE_PREFIX.match(line).end() :]
        for pattern, value in LIFE:
            if re.match(pattern, predicate) or re.match(pattern, line):
                return value
    return None


def classify(x):
    k = x["kind"]
    a = x.get("attribute", "")
    detail = x["detail"]
    v = x.get("value", "")
    s = v or detail
    domain = {"发展": "伏笔", "回收": "伏笔", "物资": "物品", "世界观": "规则"}.get(k, k)
    if k == "状态":
        domain = (
            "位置"
            if a in ("位置", "所在地", "所在")
            else "能力"
            if a in ("能力", "境界", "修为")
            else a or "状态"
        )
    rules = {
        "伏笔": [
            ("部分回收|局部回收|未完全", "部分回收"),
            ("废弃|放弃|作废", "已废弃"),
            ("否定|证伪", "已否定"),
            ("改写|取代", "已改写"),
            ("待回收|未回收|尚未|待解", "待回收"),
            ("已回收|揭晓|揭开", "已回收"),
        ],
        "债务": [
            ("未履行|未完成|欠|待办", "待办"),
            ("取消|解除", "取消"),
            ("兑现|已完成|已履行|结清|偿清", "已完成"),
        ],
        "物品": [
            ("毁|销毁|烧掉|碎裂", "已毁"),
            ("耗尽|用尽|消耗完", "耗尽"),
            ("转交|交给|转赠|送给", "转交"),
            ("失去|丢失|遗失", "失去"),
            ("封印", "封印"),
        ],
        "能力": [
            ("失去|失效|尽废|废除|丧失|禁用", "失去"),
            ("封印", "封印"),
            ("冷却", "冷却"),
            ("恢复", "恢复"),
        ],
        "关系": [("决裂|反目|背叛|断绝|解除", "决裂"), ("和解", "和解"), ("结盟", "结盟")],
        "地点": [("毁灭|已毁|摧毁|坍塌", "已毁"), ("封锁|失守|封闭", "封锁")],
    }

    def match(pairs):
        return next((value for pattern, value in pairs if re.search(pattern, s)), None)

    if k in ("人物", "状态") and domain not in ("位置", "能力"):
        life = lifecycle(x, s)
        if life or a in ("生死", "生命", "存活"):
            return "生命", life or v or "待核"
    status = match(rules.get(domain, []))
    return domain, status or v or {
        "伏笔": "已埋设",
        "发展": "推进中",
        "回收": "已回收",
        "债务": "待办",
    }.get(k, "有效")


def record(raw, ps, source):
    if not isinstance(raw, dict):
        return None
    # Models sometimes omit the redundant prose description for a typed update.
    x = {
        k: raw[k].strip()[: (300 if k in ("quote", "detail") else 120)]
        for k in FIELDS
        if isinstance(raw.get(k), str) and raw[k].strip() and "\0" not in raw[k]
    }
    if not x.get("detail"):
        if x.get("kind") == "状态" and x.get("attribute") and x.get("value"):
            x["detail"] = x["attribute"] + "为" + x["value"]
        elif x.get("kind") == "知情" and x.get("scope") and x.get("target"):
            x["detail"] = " · ".join(x[k] for k in ("scope", "target", "via") if x.get(k))[:300]
    if x.get("kind") not in KINDS or not x.get("subject") or not x.get("detail"):
        return None
    if type(raw.get("tick")) is int:
        x["tick"] = raw["tick"]
    if type(raw.get("quantity")) is int:
        x["quantity"] = raw["quantity"]
    if isinstance(raw.get("aliases"), list):
        x["aliases"] = [t for t in raw["aliases"] if isinstance(t, str) and 1 < len(t) <= 60]
    q = x.get("quote", "")
    if len(q) >= 2 and not any(q in p for p in ps) and len(q.splitlines()) == 1:
        import lore

        try:
            x["quote"] = q = lore.recover_quote(q, "\n".join(ps))
        except ValueError:
            pass
    hits = []
    if len(q) >= 2 and len(raw.get("quote", "").strip()) <= 300:
        for pos, paragraph in enumerate(ps, 1):
            if type(raw.get("pos")) is int and pos != raw["pos"]:
                continue
            at = paragraph.find(q)
            while at >= 0:
                hits.append(dict(pos=pos, start=at, end=at + len(q)))
                if len(hits) > 24:
                    break
                at = paragraph.find(q, at + 1)
            if len(hits) > 24:
                break
    if len(hits) == 1:
        x.update(hits[0])
    elif hits:
        x["candidates"] = [
            dict(h, excerpt=ps[h["pos"] - 1][max(0, h["start"] - 22) : h["end"] + 22]) for h in hits[:24]
        ]
    x["domain"], x["state"] = classify(x)
    uncertain = re.search(HEDGES, q + x["detail"]) or x.get("confidence") in UNKNOWN
    required = {
        "已废弃": "废弃|作废|放弃",
        "已毁": "毁|烧|碎|裂|损",
        "决裂": "决裂|断绝|背叛|反目",
    }
    unverifiable = source != "author" and x["state"] in required and not re.search(required[x["state"]], q)
    if x["domain"] == "生命" and source != "author":
        unverifiable = x["state"] != lifecycle(x, q, implicit=False)
    if not x.get("pos") or unverifiable:
        x["confidence"] = "未核实"
    elif uncertain:
        x["confidence"] = x.get("confidence") if x.get("confidence") in UNKNOWN else "推测"
    elif source == "author":
        x["confidence"] = "作者"
    elif re.search(r"[“「]|说[道：]|声称", q) and x["domain"] not in ("知情", "债务"):
        x["confidence"] = "对话"
    else:
        x["confidence"] = "正文"
    x["source"] = source
    x["pending"] = x["confidence"] in UNKNOWN or (
        source == "draft" and (x["state"] in HIGH or x["domain"] in ("规则", "关系", "别名"))
    )
    return x


def ingest(db, book, lane, n, rev, body, groups):
    ps = paragraphs(body)
    data = []
    for src, items in groups:
        for raw in items or []:
            r = record(raw, ps, src)
            if r:
                data.append(r)
    with db.cursor() as c:
        c.executemany(
            "insert into fm_canon(id,book,lane,n,rev,slot,data) values(%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
            [(ident(book, lane, n, rev, i), book, lane, n, rev, i, Jsonb(r)) for i, r in enumerate(data)],
        )
    db.execute(
        """insert into fm_projection values(%s,%s,%s,%s) on conflict(book,lane,n) do update set rev=excluded.rev where fm_projection.rev<excluded.rev""",
        (book, lane, n, rev),
    )
    if not lane:
        citations.updated(db, book, n, rev, body)
    return len(data)


def sync(db, book, cut):
    for n, rev, body, facts, manual in db.execute(
        """select c.n,c.revision,c.body,c.facts,c.manual from fm_chapter c
    left join fm_projection p on p.book=c.book and p.lane='' and p.n=c.n
    where c.book=%s and c.origin and c.n<=%s and (facts is not null or manual!='[]' or p.rev is not null)
    and p.rev is distinct from c.revision order by c.n""",
        (book, cut),
    ).fetchall():
        ingest(db, book, "", n, rev, body, [("original", facts), ("author", manual)])


def decide(db, book, doc):
    op = doc.get("op")
    if op not in ("lock", "confirm", "reject", "abandon", "correct", "undo","knowledge"):
        raise ValueError("请选择处理方式")
    why = doc.get("reason")
    if not isinstance(why, str) or not 1 <= len(why.strip()) <= 400:
        raise ValueError("请填写变更依据")
    row = db.execute(
        "select id,n,data,lane from fm_canon where book=%s and id=%s for update", (book, doc.get("id"))
    ).fetchone()
    if not row:
        raise ValueError("找不到对应记忆")
    ref, n, original, lane = row
    edits = db.execute(
        "select seq,correction from fm_ruling where fact=%s order by seq desc", (ref,)
    ).fetchall()
    if doc.get("seq", 0) != (edits[0][0] if edits else 0):
        raise ValueError("记忆已更新，请刷新")
    patch = dict(edits[0][1]) if edits else {}
    effective = doc.get("at", n)
    if type(effective) != int or not n <= effective <= 1000000:
        raise ValueError("生效章节不能早于来源")
    if op == "undo":
        if not edits:
            raise ValueError("没有可撤销的修改")
        patch = edits[1][1] if len(edits) > 1 else {}
    elif op == "reject":
        patch.update(rejected=True, locked=False)
    else:
        patch.update(
            pending=False, rejected=False, confidence="作者", locked=op in ("lock", "abandon", "correct")
        )
        if original.get("candidates") and not patch.get("pos"):
            i = doc.get("citation")
            if type(i) is not int or not 0 <= i < len(original["candidates"]):
                raise ValueError("引文有多处匹配，请先选择原文出处")
            hit = original["candidates"][i]
            patch.update({k: hit[k] for k in ("pos", "start", "end")})
        if op=="knowledge":
            if original["domain"]!="知情" or doc.get("scope") not in ("已知","公开","听说","存疑","未知","误信","已纠正","作者"):
                raise ValueError("请选择知情状态")
            if doc.get("audience") not in ("保密","线索","已揭露"):
                raise ValueError("请选择读者所知范围")
            for field in ("topic","target","via","scope","audience","belief"):
                value=doc.get(field,"")
                if not isinstance(value,str) or len(value)>120 or (not value.strip() and field not in ("belief","via")):
                    raise ValueError("请核实事件和消息内容，每项限120字")
                patch[field]=value.strip()
            patch["via"]=patch["via"] or "未说明"
        if op == "abandon":
            if original["domain"] != "伏笔":
                raise ValueError("请选择伏笔")
            patch["state"] = "已废弃"
        if op == "correct":
            s = doc.get("state")
            detail = doc.get("detail")
            if (
                not isinstance(s, str)
                or not 1 <= len(s.strip()) <= 80
                or not isinstance(detail, str)
                or not 1 <= len(detail.strip()) <= 300
            ):
                raise ValueError("请指定新状态及内容")
            patch.update(state=s.strip(), detail=detail.strip())
    seq = db.execute(
        "insert into fm_ruling(fact,action,correction,reason,at_n) values(%s,%s,%s,%s,%s) returning seq",
        (ref, op, Jsonb(patch), why.strip(), effective),
    ).fetchone()[0]
    affected = db.execute(
        "select count(*) from fm_canon where book=%s and (lane=%s or %s='') and n>=%s and (data->>'subject'=%s or data->>'target'=%s)",
        (book, lane, lane, effective, original["subject"], original["subject"]),
    ).fetchone()[0]
    return {"seq": seq, "affected": affected, "review_from": effective}


def rows(db, book, cut, lane="", upto=0,resolve=True, *, preview=False, after=0, synced=False):
    if not synced:
        sync(db, book, cut)
    out = []
    for ref, ln, n, rev, d, stamp, current, seq, patch, why, at in db.execute(
        """
 select c.id,c.lane,c.n,c.rev,c.data,c.recorded,c.rev=p.rev,v.seq,v.correction,v.reason,v.at_n
 from fm_canon c join fm_projection p using(book,lane,n)
 left join lateral (select * from fm_ruling where fact=c.id and at_n<=case when c.lane='' then %s else %s end order by seq desc limit 1) v on true
 where c.book=%s and ((c.lane='' and c.n<=%s and c.n>%s) or (%s!='' and c.lane=%s and c.n<=%s))
 and (c.rev=p.rev or v.correction->>'locked'='true') order by c.n,c.rev,c.slot""",
        (cut, upto, book, cut, after, lane, lane, upto),
    ):
        x = dict(
            d,
            id=ref,
            lane=ln,
            n=n,
            revision=rev,
            recorded_at=stamp.isoformat(),
            seq=seq or 0,
            valid_from=at or n,
        )
        if patch:
            x.update(patch, change_reason=why)
        if not current:
            x["source_changed"] = True
        out.append(x)
    if resolve and out:
        import entity
        entity.apply(out,entity.resolve(db,book,cut,out,lane,upto,preview=preview))
    return out


def project(items, now=None):
    """Compute an as-of view without committing a guess as an entity merge."""
    aliases = defaultdict(set)
    for x in items:
        if x.get("pending") or x.get("rejected"):
            continue
        if now is not None and x.get("tick", now) > now:
            continue
        name = x["subject"]
        key = x.get("identity") or name
        aliases[name].add(key)
        for alias in x.get("aliases", []):
            aliases[alias].add(key)
        if x["kind"] == "别名" and x.get("target") and not x.get("context_identity"):
            aliases[x["target"]].add(key)
    # Resolve unqualified occurrences of an alias as an independent identity.
    unique = {}
    qualified = {x["subject"] for x in items if x.get("locked") and x.get("identity")==x["subject"]}
    for alias, choices in aliases.items():
        true_ids = alias in qualified
        if not true_ids and len(choices) > 1:
            choices.discard(alias)
        if len(choices) == 1:
            unique[alias] = next(iter(choices))
    names = defaultdict(list)
    for alias, person in unique.items():
        names[person].append(alias)
    pairs = defaultdict(list)
    for x in items:
        name = x["subject"]
        k = x["domain"]
        target = x.get("target", "")
        key = x.get("identity") or unique.get(name, name)
        peer = x.get("target_identity") or unique.get(target, target)
        if not x.get("identity") and len(aliases[name]) > 1:
            x["pending"] = True
            x["ambiguity"] = True
        x["entity_id"] = x.get("character_id") or ident(key, k if k in ("伏笔", "债务", "物品", "地点", "规则") else "角色")
        x["names"] = list(dict.fromkeys([name, *names[key]]))
        if len(aliases[name])>1:
            x["ambiguous_name"]=name
        if x.get("rejected"):
            x["validity"] = "驳回"
            continue
        if (now is not None and x.get("tick", now) > now) or x.get("perspective") in (
            "预想",
            "未来",
            "回忆",
            "倒叙",
            "插叙",
        ):
            x["validity"] = "历史或非当前"
            continue
        if x.get("pending"):
            x["validity"] = "待核"
            continue
        if k == "关系":
            group = (k, *sorted((key, peer)))
        elif k == "知情":
            # A missing object is not evidence that two reports refer to the same secret.
            group = (k, key, x.get("topic") or x.get("target") or x["id"])
        elif k == "能力":
            group = (k, key, peer or x.get("attribute", ""))
        elif k in ("物品", "债务") and x.get("kind") == "物资":
            group = (k, peer or key)
        elif k in ("事件", "人物", "势力", "别名"):
            group = (k, x["id"])
        else:
            group = (k, key, x.get("facet", ""))
        pairs[group].append(x)
    for g, chain in pairs.items():
        # Story ticks override insertion order only when comparable.
        timed = all("tick" in x for x in chain)
        chain.sort(key=lambda x: (x["tick"] if timed else x["valid_from"], x.get("locked", False), x["n"]))
        last = None
        for x in chain:
            if last and last.get("locked") and (not x.get("locked") or x["seq"] < last["seq"]):
                x.update(validity="被锁定设定覆盖", superseded_by=last["id"])
                continue
            if (
                last
                and not x.get("locked")
                and (
                    last["state"] in CLOSED
                    or last["state"] == "死亡"
                    and x["state"] != "死亡"
                    and not (
                        x["state"] == "复活" and x.get("condition") and x["condition"] in x.get("quote", "")
                    )
                )
            ):
                x.update(validity="变更待核", conflict_with=last["id"])
                continue
            if last:
                last.update(
                    validity="历史", valid_until=x.get("tick", x["valid_from"]), superseded_by=x["id"]
                )
            x["validity"] = "当前"
            last = x
        # Ordered entries retain links to their successors.
    return items


def evidence(x):
    return {
        k: x[k]
        for k in (
            "id",
            "n",
            "pos",
            "start",
            "end",
            "subject",
            "character_id",
            "names",
            "target",
            "domain",
            "state",
            "detail",
            "quote",
            "validity",
            "lane",
            "confidence",
            "time",
            "condition",
            "location",
            "owner",
            "quantity",
            "via",
            "topic","audience","belief",
            "scope",
            "requires",
            "consequence",
            "facet",
            "change_reason",
            "locked",
        )
        if k in x
    }


def rank(items, signal, until):
    matched = set()
    for x in items:
        if any(n and n in signal for n in x["names"]):
            matched.add(x["entity_id"])
    related = set()
    for x in items:
        if x["entity_id"] in matched and x.get("target"):
            related.add(x["target"])
        if x.get("target") and x["target"] in signal:
            related.add(x["subject"])

    def score(x):
        base = 80 if x["entity_id"] in matched else (43 if x["subject"] in related else 0)
        if x.get("target") and x["target"] in signal:
            base += 12
        if x.get("locked"):
            base += 15
        if x["state"] in HIGH:
            base += 10
        if x["domain"] in ("伏笔", "债务", "规则"):
            base += 6
        return (base + 9 / (1 + max(0, until - x["n"])), x["n"])

    return sorted((x for x in items if x["validity"] != "驳回"), key=score, reverse=True)


def risk(x):
    if x["validity"] not in ("当前", "待核", "变更待核"):
        return ""
    k, s = x["domain"], x["state"]
    if x.get("ambiguous_name"):
        return "同名对象，请先区分别名和身份，禁止将一人状态套给另一人"
    if x["validity"] != "当前":
        return "候选变更未经确认，保守处理，禁止据此恢复或重开" if s in HIGH else "待核实，不作为既定事实"
    if k == "伏笔" and s in CLOSED:
        return "禁止自动回收或再次揭示"
    if k=="生命" and s=="假死":
        return "并非真死，公开露面需交代伪装如何解除及在场者是否知情"
    if k == "生命" and s in ABSENT:
        return "不可无过渡出场，须核对身份、时间及重返条件"
    if k == "知情":
        return "核对视角、获知渠道与传播范围"
    if s in CLOSED:
        return "已闭环，不重复推进"
    if s in ("决裂", "失去", "冷却", "封印", "已毁", "转交", "耗尽", "封锁"):
        return "旧状态失效，恢复必须有证据"
    if x.get("locked"):
        return "作者已锁定，不允许模型改写"
    if x.get("condition"):
        return "必须满足已记录的条件"
    return ""


def needs(direct, signal):
    """Prefer current constraints and contrary evidence over a merely similar past scene."""
    focus=[x for x in direct if x.get("domain") in ("生命","关系","知情","能力","物品","债务","伏笔","规则")]
    current=[x for x in focus if x["validity"]=="当前"]
    uncertain=[x for x in focus if x["validity"] in ("待核","变更待核")]
    gaps=[]
    if any(x.get("domain")=="知情" and (not x.get("scope") or not x.get("target") or not x.get("via"))
           for x in focus[:12]) and re.search("秘密|泄露|知道|身世|真相|传闻|听说|揭秘|认出",signal):
        gaps.append("获知对象或传播途径不明")
    if any(x["validity"]=="变更待核" or x.get("ambiguity") for x in uncertain[:12]):
        gaps.append("有未排除的反证")
    if re.search("复活|重逢|重新启用|兑现|回收|遗物|代价|重返",signal) and not current:
        gaps.append("缺少当前有效前提")
    chain={}
    recent=lambda x: (bool(x.get("lane")),x["n"],x.get("pos") or 0)
    for title,options in (
        ("当前限制",sorted(current,key=lambda x:(bool(risk(x)),recent(x)),reverse=True)),
        ("最近反证",sorted((x for x in uncertain if x.get("conflict_with") or x.get("ambiguity")),
                        key=recent,reverse=True)),
        ("行动代价",[x for x in current if x.get("consequence") or x["domain"]=="债务"]),
        ("尚缺前因",[x for x in current if x.get("requires") or x.get("condition")
                   or (x["domain"]=="伏笔" and x["state"] not in CLOSED)]),
        ("最初依据",sorted((x for x in focus if x.get("pos") and not x.get("pending")),
                           key=lambda x:(bool(x["lane"]),x["n"])))):
        if options:
            chain[title]=evidence(options[0])
    return dict(gaps=gaps,chain=chain)


def report(db, book, cut, signal, lane="", upto=0, *, now=None, hybrid=True, items=None, timings=None):
    start=perf_counter()
    if lane:
        row = db.execute("select cut from fm_lane where book=%s and id=%s", (book, lane)).fetchone()
        if not row:
            raise ValueError("找不到手稿")
        cut = min(cut, row[0])
    if items is None:
        items = project(rows(db, book, cut, lane, upto), now)
    until = max(cut, upto)
    ranked = rank(items, signal, until)
    direct = [x for x in ranked if any(t in signal for t in x["names"] if t)]
    plan=needs(direct,signal)
    words = list(dict.fromkeys(x["subject"] for x in direct))[:6]
    warnings = []
    sources = []
    if timings is not None:
        timings["state_ms"]=round((perf_counter()-start)*1000,3)
    if cut and signal.strip():
        # Don't duplicate short questions. It changes the embedding and prevents exact matching.
        core = signal if len(signal) <= 170 else signal[:85] + " " + signal[-85:]
        query = " ".join([*(w for w in words if w not in core), core]).strip()[:360]
        indexed = hybrid and bool(
            db.execute(
                "select 1 from fm_para p join fm_chapter c on p.chapter=c.id where book=%s and origin and n<=%s and embedding is not null limit 1",
                (book, cut),
            ).fetchone()
        )
        hits = pg.recall(db, book, query, 6, indexed, origin=True, end=cut, warnings=warnings, timings=timings)
        sources = [
            dict(n=h["chapter"], pos=h["paragraph"], quote=h["text"][:240], channels=list(h["ranks"]))
            for h in hits
        ]
        for name in words:
            for n, pos, t in db.execute(
                """select n,pos,p.body from fm_para p join fm_chapter c on c.id=p.chapter where book=%s and origin and n<=%s and strpos(p.body,%s)>0 order by n,pos limit 1""",
                (book, cut, name),
            ):
                if not any(x["n"] == n and x["pos"] == pos for x in sources):
                    sources.append(dict(n=n, pos=pos, quote=t[:480], channels=["首次提及"]))
        if plan["gaps"] and words:
            # One bounded local second pass. No model request, no extension beyond cut.
            detail = " ".join(words[:3])+" "+signal[-160:]
            extra=pg.recall(db,book,detail,6,False,origin=True,end=cut,warnings=warnings,timings=timings)
            known={(r["n"],r["pos"]) for r in sources}
            novel=[dict(n=h["chapter"],pos=h["paragraph"],quote=h["text"][:240],channels=["补查"])
                   for h in extra if (h["chapter"],h["paragraph"]) not in known][:2]
            sources[2:2]=novel
            plan["extra"]=len(novel)
    if lane and upto:
        import passages
        draft=passages.recall(db,lane,upto,signal,words)
        # Reserve slots for both corpora. Never label draft evidence as original.
        sources=[v for pair in zip(sources[:3],draft[:3]) for v in pair]+sources[min(3,len(draft)):]+draft[min(3,len(sources)):5]
    reached = set(words)
    for r in sources:
        for x in items:
            if len(x["subject"]) > 1 and x["subject"] in r["quote"]:
                reached.add(x["subject"])
    if reached:
        ranked = rank(items, signal + " " + " ".join(sorted(reached)), until)
    current = [x for x in ranked if x["validity"] == "当前"]
    alerts = [dict(evidence(x), rule=risk(x)) for x in ranked if risk(x)]
    for x in direct:
        if x["domain"] in ("生命", "人物") and x["validity"] == "当前" and until - x["n"] > 60:
            alerts.append(dict(evidence(x), rule="久未出场，交代联络、动机与抵达路径"))
    due = [
        evidence(x)
        for x in current
        if x["domain"] in ("伏笔", "债务") and x["state"] not in CLOSED and until - x["n"] >= 30
    ]
    chapters = list(dict.fromkeys(x["n"] for x in current[:25] + sources if x["n"] <= cut))[:16]
    reading = []
    if chapters:
        for n, d in db.execute(
            "select c.n,d.data from fm_chapter c join fm_close_read d on c.id=d.chapter where c.book=%s and c.origin and c.n=any(%s) order by n",
            (book, chapters),
        ):
            reading.append([n, d.get("summary", "")[:165], d.get("stakes", "")[:90]])
    if timings is not None:
        timings["context_ms"]=round((perf_counter()-start)*1000,3)
    return dict(
        cut=cut,
        until=until,
        total=len(items),
        subjects=words,
        **plan,
        strategy=__import__("craft").choose("auto",dict(**plan,subjects=words,risks=alerts,due=due,current=current[:40],until=until),signal),
        current=list(map(evidence, current[:40])),
        history=[evidence(x) for x in ranked if x["validity"] not in ("当前", "待核")][:10],
        risks=alerts[:30],
        due=due[:10],
        sources=sources,
        reading=reading,
        warnings=warnings,
    )


def private(x):
    return x["domain"] == "知情" and (
        x.get("scope") not in ("已知", "公开","已纠正","核实","亲见") or x.get("confidence") in UNKNOWN
    )


def packet(rep, mode, role, pov="", items=()):
    from craft import choose
    plan=(rep.get("strategy") if mode=="auto" else None) or choose(mode,rep)
    wide=plan["mode"]=="memory" or (plan["mode"]=="compact" and role in ("PLAN","CHIEF","REVIEW"))
    writing = role in ("WRITE", "REVISE")
    guards = [
        dict(对象=t["subject"], 限制=t["rule"], 状态=t["state"], 依据=[t["n"], t.get("pos")])
        for t in rep["risks"]
    ]
    out = {"硬性核对": guards}
    if rep.get("gaps"):
        out["不能写死的疑点"]=rep["gaps"]
    if mode == "excerpt":
        return out
    out["有效事实"] = [
        x
        for x in rep["current"]
        if not writing
        or x["domain"] != "知情"
        or disclosed(x,pov)
    ][: 35 if wide else 12]
    if writing and pov:
        out["仅为人物看法，不能写成事实"]=[
            dict(人物=x["subject"],看法=x["belief"],状态=x["scope"],途径=x.get("via","未说明"))
            for x in rep["current"] if x["domain"]=="知情" and perspective_of(x,pov)
            and x.get("scope") in ("听说","误解","误信","存疑") and x.get("belief")
            and x.get("audience")=="已揭露"][:6]
    sources = rep["sources"][: 8 if wide else 3]
    if (mode == "auto" and not wide and
            all(isinstance(h,dict) and isinstance(h.get("quote"),str) for h in rep["sources"][:6])):
        # Compact packets used to drop crucial short passages while leaving space unused.
        used = sum(len(h.get("quote", "")) for h in sources)
        for h in rep["sources"][3:6]:
            if used + len(h.get("quote", "")) > 720:
                break
            sources.append(h)
            used += len(h.get("quote", ""))
    out["核对原文"] = sources
    if wide:
        out["关联精读"] = rep["reading"]
        if not writing:
            out["依据链，仅供核对，不自动生效"]=rep.get("chain",{})
            out.update(历史不可沿用=rep["history"], 久未推进仅供检查=rep["due"])
    return redact(out,items,pov) if writing and items else out


def perspective_of(x, pov):
    return bool(pov) and pov in {x["subject"], x.get("identity"), x.get("character_id"), *x.get("names",[])}


def disclosed(x,pov):
    if x.get("validity","当前")!="当前" or x.get("pending") or x.get("audience") in ("保密","线索"):
        return False
    if x.get("confidence") in UNKNOWN:
        return False
    if x.get("scope")=="公开":
        return True
    if pov=="〔读者〕":
        return x.get("audience")=="已揭露" and x.get("scope") not in ("误信","误解","猜测")
    return perspective_of(x,pov) and x.get("scope") in ("已知","亲见","核实","已纠正")


def viewpoint(items, pov):
    seen=[]
    for x in reversed(items):
        if x["domain"]!="知情" or x["validity"] not in ("当前","待核"):
            continue
        if pov=="〔读者〕" and not disclosed(x,pov):
            continue
        if pov!="〔读者〕" and not (perspective_of(x,pov) or x.get("scope")=="公开"):
            continue
        visible=disclosed(x,pov)
        seen.append(dict(id=x["id"],n=x["n"],subject=x["subject"],
                         topic=(x.get("topic") or x.get("target")) if visible else "未公开事项",
                         scope=x.get("scope") or "未标注",via=(x.get("via") or "未说明") if visible else "未公开",
                         audience=x.get("audience") or "未标注",visible=visible,
                         content=(x.get("target") or x["detail"]) if visible else None))
    return seen


def redact(data, items, pov):
    # A secret learned by A may still be unknown to B. B's record cannot veto A's access.
    knowledge=[x for x in items if x["domain"]=="知情" and x["validity"]!="驳回"]
    permitted={x["target"] for x in knowledge if x.get("target") and disclosed(x,pov)}
    hidden=set()
    for x in knowledge:
        if disclosed(x,pov):
            continue
        for field in ("quote","detail","target"):
            phrase=x.get(field)
            if not phrase or len(phrase)<2 or phrase in permitted:
                continue
            hidden.add(phrase)
            if field=="quote":
                hidden.update(s.strip() for s in phrase.splitlines() if len(s.strip())>=4 and s.strip() not in permitted)
    if not hidden:
        return data
    terms=sorted(hidden,key=lambda s:(-len(s),s))

    def walk(x):
        if isinstance(x, str):
            for t in terms:
                if t in x:
                    x = x.replace(t, "〔视角外信息〕")
            return x
        if isinstance(x, dict):
            return {k: walk(v) for k,v in x.items()}
        if isinstance(x,(list,tuple)):
            return [walk(v) for v in x]
        return x
    return walk(data)


def inspect(items, text, changes=()):
    """Return evidence on both sides. A blocked draft is never promoted."""
    lines = paragraphs(text)
    result = []

    def issue(x, kind, pos, q):
        if not any(i["reference"]["id"] == x["id"] and i["kind"] == kind for i in result):
            result.append(dict(kind=kind, reference=evidence(x), pos=pos, quote=q[:250]))

    for x in items:
        k = x["domain"]
        s = x["state"]
        if x["validity"] not in ("当前", "待核"):
            continue
        if x["validity"] == "待核" and (
            x.get("source") != "draft" or s not in HIGH or x.get("confidence") in UNKNOWN
        ):
            continue
        if not risk(x):
            continue
        for name in x.get("names", [x["subject"]]):
            if name not in text or name==x.get("ambiguous_name"):
                continue
            for i, line in enumerate(lines, 1):
                if name not in line:
                    continue
                for part in re.split("[。？！；]", line):
                    if name not in part or re.search(
                        "回忆|想起|梦见|画像|遗像|当年|假如|如果|生前|幻觉|没能|并未|不可能|不曾|未曾|不能|不会|没有|不知|从未|拒绝|怀疑|传闻|听说|据说",
                        part,
                    ):
                        continue
                    if s=="假死" and re.search(r"揭穿假死|已识破.{0,8}假死|解除伪装|摘下假面|撕下假面|坦白假死|假死真相.{0,4}公开",part):
                        continue
                    action = part.split(name, 1)[1][:23]
                    bad = ""
                    if (
                        k == "生命"
                        and s in ABSENT
                        and re.search(
                            r"^.{0,8}(走进|推开|推门|端起|说道|开口|赶到|来到|拔出|笑道|抬手|拔剑|抵达|站在|敲门|现身|复活|归来|踏进|冲进|递给|点头|坐下|回答)",
                            action,
                        )
                    ):
                        if not (x.get("condition") and x["condition"] in text):
                            bad = "人物状态冲突"
                    elif (
                        k in ("伏笔", "债务")
                        and s in CLOSED
                        and re.search(
                            "揭开|解开|揭晓|兑现|回收|尚待|再度开启|尚未完成|履行|还清|真相大白", part
                        )
                    ):
                        bad = "重复结清或废弃线索"
                    elif (
                        k == "关系"
                        and s == "决裂"
                        and x.get("target")
                        and x["target"] in part
                        and re.search("仍是挚友|依然信任|一如既往|像往常一样|从未决裂", part)
                    ):
                        bad = "关系沿用旧状态"
                    elif (
                        k == "知情"
                        and private(x)
                        and x.get("target")
                        and x["target"] in action
                        and re.search("知道|说出|道出|叫出|认出|明白|早知|说|喊|念", action)
                    ):
                        bad = "角色越界知情"
                    elif k in ("物品", "能力") and s in ("已毁", "耗尽", "失去", "转交", "封印", "冷却"):
                        if s == "转交" and x.get("owner") and x["owner"] in part:
                            continue
                        if k == "能力" and x.get("target") and x["target"] not in part:
                            continue
                        if re.search(
                            "拿起|取出|掏出|举起|挥动|拔出|使用|施展|发动|握住|催动|使出|点燃", part
                        ) and not (x.get("condition") and x["condition"] in text):
                            bad = "资源或能力不可用"
                    elif (
                        k == "地点"
                        and s in ("已毁", "封锁")
                        and re.search("安然无恙|畅通无阻|完好如初", part)
                    ):
                        bad = "地点状态冲突"
                    if bad:
                        issue(x, bad, i, line)
    for raw in changes:
        y = record(raw, lines, "draft")
        if (
            not y
            or not y.get("pos")
            or y.get("perspective") in ("回忆", "倒叙", "预想")
            or y["confidence"] in UNKNOWN
        ):
            continue
        for x in items:
            if x["validity"] != "当前" or y["subject"] not in x["names"]:
                continue
            if x.get("ambiguous_name")==y["subject"] and not y.get("identity"):
                continue
            if x.get("identity") and y.get("identity") and x["identity"] != y["identity"]:
                continue
            if x.get("facet") != y.get("facet"):
                continue
            k = x["domain"]
            s = x["state"]
            problem = ""
            if (
                y.get("time")
                and x.get("time") == y["time"]
                and x.get("location")
                and y.get("location")
                and x["location"] != y["location"]
            ):
                problem = "同一时间两地"
            if k == y["domain"]:
                if "tick" in y and "tick" in x and y["tick"] < x["tick"]:
                    problem = "事件时间倒置"
                if s != y["state"] and x.get("locked"):
                    problem = "违反锁定设定"
                elif k in ("债务", "伏笔") and s in CLOSED:
                    problem = "已闭环或废弃"
                elif (
                    k == "生命"
                    and s == "死亡"
                    and y["state"] not in ABSENT
                    and not (x.get("condition") and x["condition"] in text)
                ):
                    problem = "无依据复活"
                elif (
                    k == "关系"
                    and s == "决裂"
                    and x.get("target") == y.get("target")
                    and y["state"] != "决裂"
                    and not y.get("requires")
                ):
                    problem = "关系恢复缺少原因"
                elif (
                    k == "知情"
                    and private(x)
                    and x.get("target") == y.get("target")
                    and y.get("scope") == "已知"
                    and not y.get("via")
                ):
                    problem = "缺少获知途径"
            if problem:
                issue(x, problem, y["pos"], y["quote"])
    return result[:20]


def dashboard(db, book, q, *, frame=None):
    lane = q.key
    if lane:
        row = db.execute(
            "select cut,coalesce((select max(n) from fm_leaf where lane=l.id),0) from fm_lane l where id=%s and book=%s",
            (lane, book),
        ).fetchone()
        if not row:
            raise ValueError("无此作品")
        cut, limit = row
    else:
        cut = db.execute(
            "select coalesce(max(n),0) from fm_chapter where origin and book=%s", (book,)
        ).fetchone()[0]
        limit = 0
    if q.end:
        cut = min(cut, q.end)
        limit = min(limit, q.end)
    items = frame["items"] if frame is not None and frame["cut"] == cut else project(
        rows(db, book, cut, lane, limit, preview=q.mode=="viewpoint"),
        (q.fact or {}).get("tick") if type((q.fact or {}).get("tick")) is int else None,
    )
    if q.mode=="viewpoint":
        view=viewpoint(items,q.query.strip())
        return dict(items=view[q.offset:q.offset+q.limit],total=len(view),cut=cut,upto=limit)
    rep = report(db, book, cut, q.query, lane, limit, items=items, hybrid=q.hybrid)
    matches = [
        x
        for x in reversed(items)
        if not q.query
        or q.query
        in " ".join([*x["names"], x["detail"], x["domain"], x.get("target", ""), x["state"], x["validity"]])
    ]
    history = db.execute(
        """select r.fact,r.action,r.reason,r.at_n,r.recorded::text,c.data->>'subject',c.n,r.correction from fm_ruling r join fm_canon c on c.id=r.fact where c.book=%s and ((c.lane='' and c.n<=%s and r.at_n<=%s) or (c.lane=%s and c.n<=%s and r.at_n<=%s)) order by r.seq desc limit 25""",
        (book, cut, cut, lane, limit, limit),
    ).fetchall()
    # Citation policy is live. Never attach request-specific highlights to shared facts.
    page = [dict(x) for x in matches[q.offset : q.offset + q.limit]]
    return dict(
        total=len(matches),
        items=page,
        anchors=citations.attach(db, book, page),
        report=rep,
        conflicts=inspect(items, q.text) if q.text else [],
        audit=history,
    )
