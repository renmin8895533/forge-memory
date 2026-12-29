"""Book-scoped dual reading. Model output is a proposal, never an author lock."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
import re

from psycopg.types.json import Jsonb

import agy_link
import entity
import model_router as models
import roster

SIZE = 3
RISK = re.compile(
    "冒充|替身|化身|分身|假扮|附身|冒名|夺舍|假冒|误认|认错|伪装成|转世|同名|并非|假装|误以为|易容|另一个|谎称|俯身于"
)
HINT = re.compile(
    "自我介绍|叫[我做作]|喊[他她]|名[为叫字]|称[为呼作]|就[是叫]|小名|[姓唤]|外号|绰号|答[应道]|应了|回头|应声|乃是|原来|[他她]叫|曾经|真身|代号|喊道|打招呼"
)
PROMPT = """独立考证小说称谓能否在全书范围合并。每项是独立案卷，严禁跨项借用证据。只依据该项标号的原文。
顺时间线核对改名、称呼后本人应答、指代链、动作连续性和叙事视角。反查后文推翻、假扮、同名、戏称、分身、转世、身份继承、共用称谓、谎言和两个角色同场。
same 仅指同一人且称谓全程唯一。不能因同场、相似名、称号、职业、同一容器、借名、亲属或能力相同合并。
different 须直接证明是两个独立主体，不因缺证或非人物判为不同。证据不够、物品地名误当人物、全局称谓不唯一或需要按时期分开时选 unsure。
先找原文中的明确身份证明或相邻问答指代链，再找独立佐证。找不到时 seek 可填最多三个短检索词以补查全书。
每项返回一项，id照抄。refs为本项中最有力的2到5个不同段的数字序号，包含两称谓，勿用章号。reason不超过85字，写出时间先后和能否排除反证。不要编写引文。
返回 {"items":[{"id":1,"verdict":"same|different|unsure","confidence":0.0,"risk":false,"refs":[1,2],"reason":"判断依据","seek":[]}]}。confidence取0到1，risk表示存在冲突、身份变化、非唯一或类型风险。"""


def stamp(db, book):
    cut, digest = db.execute(
        """select max(n),md5(string_agg(n::text||':'||md5(body),',' order by n))
        from fm_chapter where book=%s and origin""",
        (book,),
    ).fetchone()
    return cut, digest


def corpus(db, book):
    return {
        (n, p): s
        for n, p, s in db.execute(
            """select c.n,p.pos,p.body from fm_chapter c
        join fm_para p on p.chapter=c.id where c.book=%s and c.origin order by c.n,p.pos""",
            (book,),
        )
    }


def locate(text, name, other):
    return name in (text.replace(other, "") if name in other else text)


def index(source, pairs):
    names = sorted({name for d in pairs for name in (d["left"], d["right"])})
    hits = defaultdict(set)
    for name in names:
        hits[name] = {i for i, s in source.items() if name in s}
    return hits


def retrieve(source, hits, pair, seek=(), previous=()):
    a, b = pair["left"], pair["right"]
    aa, bb = (
        {i for i in hits[x] if locate(source[i], x, y)} for x, y in ((a, b), (b, a))
    )
    rare, common = sorted((aa, bb), key=len)
    points = set(previous)
    pool = rare | common
    if not pool:
        return []
    # Rank co-mentions and changes of address. Include counterexamples, not just similarity.
    anchors = {
        (x["n"], x["pos"]) for x in (pair["evidence"] + pair["against"]) if x.get("pos")
    }
    focus = rare or common
    ranked = []
    for n, p in sorted(focus):
        i = (n, p)
        s = source[i]
        near = next(
            (
                (n, p + j)
                for dist in range(0, 10)
                for j in (dist, -dist)
                if (n, p + j) in common
            ),
            None,
        )
        score = (14 if i in anchors else 0) + (16 - abs(p - near[1]) if near else 0)
        score += 7 * bool(entity.DIRECT.search(s) or HINT.search(s)) + 4 * bool(
            RISK.search(s)
        )
        score += 20 * any(q in s for q in seek)
        ranked.append((-score, i, near))
    ranked.sort()

    def add(i):
        if i in source and len(points) < limit:
            points.add(i)

    limit = 30 if previous else 19
    if previous:
        by_word = [
            i
            for i in sorted(pool)
            if any(q in source[i] for q in seek) and i not in points
        ]
        for i in by_word[:3]:
            add(i)
            add((i[0], i[1] + 1))
    for i in [min(focus), max(focus)]:
        add(i)
    danger = [i for _, i, _ in ranked if RISK.search(source[i])]
    for i in danger[:2]:
        add(i)
    seen = set()
    for _, i, near in ranked:
        n, p = i
        if i in previous or any((n, p + j) in seen for j in range(-2, 3)):
            continue
        seen.add(i)
        add(i)
        if near:
            add(near)
        for j in (-1, 1, -2, 2):
            add((n, p + j))
        if len(points) >= limit - 2:
            break
    for i in (min(aa or pool), min(bb or pool), max(aa or pool), max(bb or pool)):
        add(i)
    return sorted(points)


def packet(source, hits, d, i, prev=(), seek=()):
    a, b = d["left"], d["right"]
    refs = retrieve(source, hits, d, seek, prev)
    timeline = {}
    for name, other in ((a, b), (b, a)):
        ns = sorted(n for n, p in hits[name] if locate(source[n, p], name, other))
        timeline[name] = [ns[0], ns[-1], len(ns)] if ns else []
    return dict(
        id=i,
        left=a,
        right=b,
        type=d["type"],
        时间线首章末章出现段数=timeline,
        原文序号章段正文=[[j, n, p, source[n, p]] for j, (n, p) in enumerate(refs, 1)],
    )


def evidence(pkt, decision):
    raw = decision.get("refs")
    if not isinstance(raw, list) or len(raw) > 5:
        return []
    data = pkt["原文序号章段正文"]
    if any(type(i) != int or not 1 <= i <= len(data) for i in raw):
        return []
    return [dict(n=n, pos=p, quote=body, lane="") for i, n, p, body in data if i in raw]


def ask(model, packets):
    options = roster.SETTINGS.get()
    effort = agy_link.family(model)[1] if model.startswith(agy_link.PREFIX) else "high"
    token = roster.SETTINGS.set(
        {
            **options,
            "role_efforts": {
                **options.get("role_efforts", {}),
                "REVIEW": dict(model=model, effort=effort),
            },
        }
    )
    try:
        r = models.chat("REVIEW", PROMPT, dict(cases=packets), model=model)
        items = r.get("items") if isinstance(r, dict) else None
        if (
            not isinstance(items, list)
            or len(items) != len(packets)
            or any(not isinstance(x, dict) or type(x.get("id")) != int for x in items)
            or {x["id"] for x in items} != {p["id"] for p in packets}
        ):
            raise ValueError("复核编号错位，已停止应用，可续跑")
        return {str(x["id"]): x for x in items}
    finally:
        roster.SETTINGS.reset(token)


def dual(db, job, start, packets, routes, progress):
    sig = entity.key(PROMPT, packets, routes)
    results = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {}
        for j, m in enumerate(routes):
            stage = "identity-" + sig + "-" + str(j)
            old = db.execute(
                "select data from fm_step where job=%s and n=%s and stage=%s",
                (job, start, stage),
            ).fetchone()
            if old:
                results[j] = old[0]
            else:
                futures[
                    pool.submit(
                        copy_context().run, ask, m, packets if not j else packets[::-1]
                    )
                ] = (j, stage)
        errors = []
        for f in as_completed(futures):
            j, stage = futures[f]
            try:
                results[j] = f.result()
            except Exception as e:
                errors.append(e)
                continue
            db.execute(
                "insert into fm_step values(%s,%s,%s,%s) on conflict do nothing",
                (job, start, stage, Jsonb(results[j])),
            )
            db.commit()
        if errors:
            raise errors[0]
    progress(start)
    return [[results[j][str(pkt["id"])] for j in (0, 1)] for pkt in packets]


def decide(pkt, readings, *, primary=None):
    why = "模型判断不一致或证据不足"
    verdict = readings[0].get("verdict")
    if verdict not in ("same", "different") or readings[1].get("verdict") != verdict:
        return "unsure", why
    anchors = []
    for channel, reading in enumerate(readings):
        c = reading.get("confidence")
        if (
            type(c) not in (float, int)
            or not 0.93 <= c <= 1
            or reading.get("risk") is not False
            or not isinstance(reading.get("reason"), str)
            or not reading["reason"].strip()
        ):
            return "unsure", "置信不足或存在身份风险"
        refs = evidence(pkt, reading) if primary is None else primary[channel]
        anchors.append({(x["n"], x["pos"]) for x in refs})
        if len(set(x["quote"] for x in refs)) < 2:
            return "unsure", "缺少两处不同原段"
        a, b = pkt["left"], pkt["right"]
        left, right = (
            [x for x in refs if locate(x["quote"], u, v)] for u, v in ((a, b), (b, a))
        )
        if not any(
            x["n"] == y["n"] and abs(x["pos"] - y["pos"]) <= 8
            for x in left
            for y in right
        ):
            return "unsure", "缺少同时指向两个称谓的上下文"
        if primary is None and any(
            RISK.search(x["quote"])
            or entity.UNCERTAIN.search(x["quote"])
            or entity.SPECIAL.search(x["quote"])
            for x in refs
        ):
            return "unsure", "引文涉及不可靠陈述或身份变化"
        if verdict == "different" and not any(x in right for x in left):
            return "unsure", "分离需有独立主体同段证据"
    if not anchors[0] & anchors[1]:
        return "unsure", "两条通道没有共同定位的原段"
    return verdict, "两路独立核验通过，原段与时间线一致"


def expand(source, hits, pairs, packets, votes):
    extra = []
    for p, readings in zip(packets, votes):
        if decide(p, readings)[0] != "unsure":
            continue
        i = p["id"]
        prev = [(n, pos) for _, n, pos, _ in p["原文序号章段正文"]]
        seek = [
            w
            for r in readings
            if isinstance(r.get("seek"), list)
            for w in r["seek"][:3]
            if isinstance(w, str) and 2 <= len(w) <= 16
        ]
        if not seek or not prev:
            continue
        updated = packet(source, hits, pairs[i - 1], i, prev, seek)
        if len(updated["原文序号章段正文"]) > len(prev):
            extra.append(updated)
    return extra


# A tentative remark about a bystander must not invalidate a separate,
# documented exchange. Never discard direct counterevidence to make a match.
CONTRA = re.compile(
    "并非同一|并不是同一|不是同一|不是同一个|并非一人|同名|易主|继任|历代|冒用身份|实际是另|两个人|两位不同"
)


def self_correction(text, a, b):
    """Recognise explicit, first-person pronunciation/name corrections only."""
    for name, other in ((a, b), (b, a)):
        pattern = (
            r"(?:我(?:给自己(?:取|起)[的得]?名字[，,]?)?(?:叫做?|真名(?:是|叫)|本名(?:是|叫)))"
            + re.escape(name)
            + r"[^。！？“”]{0,48}(?:大家|别人|他们)都?以为我叫"
            + re.escape(other)
            + r"(?=[。，！？…“”]|$)"
        )
        hit = re.search(pattern, text)
        if hit:
            return (
                text[: hit.start()]
                + hit[0].replace("以为我叫", "误叫我")
                + text[hit.end() :]
            )
    return text


def screened(pkt, readings):
    """Separate cited background from corroboration. Preserve all source spans."""
    support = []
    context = {}
    hard = False
    for vote in readings:
        refs = []
        for ref in evidence(pkt, vote):
            s = self_correction(ref["quote"], pkt["left"], pkt["right"])
            # A surname correction is usable only with a following explicit
            # name reveal. Never strip a denial of identity.
            if re.search(r"并非姓[\u4e00-\u9fff]{1,2}[。！]?$", s) and any(
                r["n"] == ref["n"]
                and r["pos"] == ref["pos"] + 1
                and re.search(r"(?:真名|真实姓名|本名)(?:是|为)", r["quote"])
                and any(
                    name in r["quote"] and name not in s
                    for name in (pkt["left"], pkt["right"])
                )
                for r in evidence(pkt, vote)
            ):
                s = s.replace("并非姓", "姓氏更正")
            if (
                entity.SPECIAL.search(s)
                or RISK.search(s.replace("确认没认错", ""))
                or CONTRA.search(s)
            ):
                hard = True
            if entity.UNCERTAIN.search(s) or "确认没认错" in s:
                context[ref["n"], ref["pos"]] = ref
            else:
                refs.append(ref)
        support.append(refs)
    return support, list(context.values()), hard


def judge(pkt, readings):
    # Keep the first-pass retrieval policy independent of the final decision.
    # A changed decision rule can therefore replay the original model receipts.
    label, reason = decide(pkt, readings)
    if not all(r.get("verdict") == "same" for r in readings):
        return label, reason, []
    supporting, context, hard = screened(pkt, readings)
    if hard:
        return "unsure", "引文涉及身份变化或直接反证", []
    # Recheck the full gate, including confidence, overlap and proximity, using
    # only primary evidence. Do not change model votes or original quotations.
    if context or label == "unsure":
        label, reason = decide(pkt, readings, primary=supporting)
    if label == "same":
        for refs in supporting:
            if (
                len(
                    {
                        x["quote"]
                        for x in refs
                        if pkt["left"] in x["quote"] or pkt["right"] in x["quote"]
                    }
                )
                < 2
            ):
                return "unsure", "缺少独立的称谓佐证", context
    return label, reason, context


def collect(db, job, start, source, hits, pairs, routes, progress):
    ps = [
        packet(source, hits, d, i + 1)
        for i, d in enumerate(pairs[start : start + SIZE], start)
    ]
    first = dual(db, job, start, ps, routes, progress)
    more = expand(source, hits, pairs, ps, first)
    extended = {
        p["id"]: (p, readings)
        for p, readings in zip(
            more, dual(db, job, start, more, routes, progress) if more else []
        )
    }
    batch = []
    for p, votes in zip(ps, first):
        i = p["id"]
        before = votes
        p, votes = extended.get(i, (p, votes))
        outcome, why, context = judge(p, votes)
        if outcome != "unsure" and any(
            x.get("verdict") not in (outcome, "unsure") for x in before
        ):
            outcome, why = "unsure", "补查前后结论不同"
        d = pairs[i - 1]
        if outcome == "same" and d["against"]:
            outcome, why = "unsure", "已有反证，需人工排除"
        if outcome == "different" and any(
            len(
                {
                    x["quote"]
                    for x in evidence(p, v)
                    if p["left"] in x["quote"] or p["right"] in x["quote"]
                }
            )
            < 2
            for v in votes
        ):
            outcome, why = "unsure", "缺少独立的称谓佐证"
        if d.get("locked"):
            outcome, why = "unsure", "已有作者裁定"
        notes = [str(x.get("reason") or "无可靠依据")[:150] for x in votes]
        refs = {(x["n"], x["pos"]): x for v in votes for x in evidence(p, v)}
        for ref in context:
            refs.pop((ref["n"], ref["pos"]), None)
        batch.append(
            dict(
                op="review",
                context=context,
                confidence=min(x["confidence"] for x in votes)
                if outcome == "same"
                else None,
                left=p["left"],
                right=p["right"],
                type=p["type"],
                verdict=outcome,
                reason=why,
                notes=notes,
                reviews=[x.get("verdict") for x in votes],
                models=routes,
                expanded=i in extended,
                rounds=[[
                    dict(verdict=v.get("verdict"), reason=str(v.get("reason") or "")[:150],
                         refs=[dict(n=e["n"],pos=e["pos"]) for e in evidence(pk,v)])
                    for v in vs] for pk,vs in ([(ps[i-start-1],before),(p,votes)] if i in extended else [(p,votes)])],
                evidence=[refs[k] for k in sorted(refs)],
            )
        )
    return batch


# A batch keeps chapter fingerprints, not a second copy of manuscript text.
# Changing dependency rules invalidates prior batches conservatively.
BASIS_VERSION = 1


def snapshots(db, book, cut):
    return {str(n): digest for n, digest in db.execute(
        """select c.n,md5(c.body||':'||c.revision::text||':'||coalesce(p.rev::text,'')||
        ':'||coalesce(v.seq::text,'')) from fm_chapter c
        left join fm_projection p on p.book=c.book and p.n=c.n and p.lane=''
        left join (select f.n,max(r.seq) seq from fm_ruling r join fm_canon f on r.fact=f.id
          where f.book=%s and f.lane='' and r.at_n<=%s group by f.n) v on v.n=c.n
        where c.book=%s and c.origin and c.n<=%s""", (book,cut,book,cut)
    )}


def affected_text(db, book, chapters):
    return {str(n): text for n,text in db.execute(
        """select n,body||' '||coalesce(facts::text,'')||' '||coalesce(manual::text,'')
        from fm_chapter where book=%s and origin and n=any(%s)""",
        (book,[int(n) for n in chapters]),
    )}


def remember(db, book, job, results):
    if not results:
        return
    cut = results[0]["at"]
    version = snapshots(db,book,cut)
    text = affected_text(db,book,version)
    names = {r[k] for r in results for k in ("left","right")}
    related = {m:{m} for m in names}
    for (x,) in db.execute("""select data from fm_canon join fm_projection using(book,lane,n,rev)
        where book=%s and lane='' and n<=%s and (data->>'kind'='别名' or data?'aliases')""",(book,cut)):
        group = set(filter(None,[x.get("subject"),x.get("target"),*x.get("aliases",[])]))
        for name in group & names:
            related[name].update(group)
    seen = {name:[n for n,t in text.items() if any(a in t for a in aliases)]
            for name,aliases in related.items()}
    data = dict(version=BASIS_VERSION, chapters=version, seen=seen,
                names={n:sorted(v) for n,v in related.items()})
    db.execute("insert into fm_review_basis values(%s,%s,%s) on conflict do nothing",
               (book,job,Jsonb(data)))


def upgrade(db, book):
    """Adopt unchanged legacy reviews only when projections have not been superseded."""
    horizon = stamp(db,book)
    groups = {}
    for (r,) in db.execute("""select l.data from fm_identity_log l where l.book=%s
        and l.data->>'op'='review' and not exists(select from fm_review_basis b
          where b.book=l.book and b.job=l.data->>'job')
        and not exists(select from fm_canon f where f.book=l.book and f.lane='' and f.recorded>l.created)
        and not exists(select from fm_ruling j join fm_canon f on j.fact=f.id
          where f.book=l.book and f.lane='' and j.recorded>l.created)""",(book,)):
        if r.get("job") and (r["at"],r["digest"]) == horizon:
            groups.setdefault(r["job"],[]).append(r)
    for job,items in groups.items():
        remember(db,book,job,items)
    return sum(map(len,groups.values()))


def reusable(r, basis, changed, updated):
    if basis.get("version") != BASIS_VERSION:
        return False
    refs = {str(x["n"]) for k in ("evidence","context") for x in r.get(k,()) if x.get("n")}
    for name in (r["left"], r["right"]):
        if name not in basis["seen"] or name not in basis["names"]:
            return False
        refs.update(basis["seen"][name])
        if any(a in t for t in updated.values() for a in basis["names"][name]):
            return False
    return not refs.intersection(changed)


def applicable(db, book, cut, live):
    batches = {job:b for job,b in db.execute("select job,data from fm_review_basis where book=%s",(book,))}
    now = snapshots(db,book,cut)
    updates = {}
    result = {}
    for i,r in live.items():
        if r["op"]!="review":
            result[i]=r
            continue
        job = r.get("job")
        if job not in batches:
            # Pre-upgrade records must keep the original full-horizon restriction.
            if "legacy" not in updates:
                updates["legacy"] = stamp(db,book)
            if (r["at"],r["digest"]) == updates["legacy"]:
                result[i]=r
            continue
        b = batches[job]
        if job not in updates:
            old=b["chapters"]
            changed={n for n in old.keys() | now.keys() if old.get(n)!=now.get(n)}
            updates[job]=(changed,affected_text(db,book,changed) if changed else {})
        if reusable(r,b,*updates[job]):
            result[i]=r
    return result


def pending(db, book, force=False):
    import canon

    n, digest = stamp(db, book)
    if not n:
        raise ValueError("请先导入原著")
    rows = canon.rows(db, book, n, "", 0, resolve=False)
    res = entity.resolve(db, book, n, rows, preview=True)
    pairs = [d for d in res["decisions"] if d["status"] == "待核" and not d["locked"] and not d.get("deferred")]
    if not force:
        pairs = [d for d in pairs if not d.get("review")]
    pairs.sort(key=lambda d: (d["left"], d["right"], d["type"]))
    return pairs, dict(
        cut=n,
        digest=digest,
        seq=res["seq"],
        revisions=entity.key(snapshots(db,book,n)),
        pairs=entity.key([(d["type"], d["left"], d["right"]) for d in pairs]),
    )


def validate(routes):
    if (
        not isinstance(routes, list)
        or len(routes) != 2
        or any(
            not isinstance(m, str) or m not in models.allowed("REVIEW") for m in routes
        )
        or routes[0] == routes[1]
        or routes[0].split("/")[-1] == routes[1].split("/")[-1]
        or agy_link.family(routes[0])[0].split("/")[-1] == agy_link.family(routes[1])[0].split("/")[-1]
    ):
        raise ValueError("请选两种不同的可用审核模型")


def enqueue(db, book, q):
    import jobs

    doc = q.fact or {}
    if q.key or doc.get("op") != "review":
        raise ValueError("全书复核仅作用于原著")
    routes = doc.get("reviewers")
    validate(routes)
    db.execute("select pg_advisory_xact_lock(hashtext(%s))", (book,))
    force = doc.get("force") is True
    pairs, snap = pending(db, book, force)
    if not pairs and not force and snap["seq"] == doc.get("seq"):
        return dict(reused=True,count=0,requests=0)
    if not pairs or doc.get("count") != len(pairs) or snap["seq"] != doc.get("seq"):
        raise ValueError("待核列表已变更，请刷新")
    return jobs.enqueue(
        db,
        book,
        "create",
        dict(task="identity", force=force, reviewers=routes, snapshot=snap, count=len(pairs)),
    )


def execute(db, book, job, p, progress):
    routes = p["reviewers"]
    validate(routes)
    force=p.get("force",False)
    pairs, snap = pending(db, book, force)
    if snap != p["snapshot"]:
        raise ValueError("原著或裁定已更新，请重新提交复核")
    source = corpus(db, book)
    hits = index(source, pairs)
    results = []
    db.commit()
    for start in range(0, len(pairs), SIZE):
        results.extend(collect(db, job, start, source, hits, pairs, routes, progress))
        progress(min(start + SIZE, len(pairs) - 1))
    db.execute("select pg_advisory_xact_lock(hashtext(%s))", (book,))
    if pending(db, book, force)[1] != snap:
        raise ValueError("复核期间原著或裁定已更新，未应用本批")
    if (
        db.execute(
            "select status from fm_job where id=%s for update", (job,)
        ).fetchone()[0]
        == "pausing"
    ):
        import jobs

        raise jobs.Paused()
    for item in results:
        item.update(lane="", at=snap["cut"], digest=snap["digest"], job=job)
        db.execute(
            """insert into fm_identity_log(book,lane,stamp,n,manual,data)
            values(%s,'',%s,%s,false,%s) on conflict do nothing""",
            (book, entity.key(job, item), snap["cut"], Jsonb(item)),
        )
    remember(db,book,job,results)
    remaining, _ = pending(db, book,True)
    db.execute(
        "insert into fm_step values(%s,0,'identity-summary',%s) on conflict do nothing",
        (job, Jsonb(dict(total=len(pairs), pending=len(remaining)))),
    )
