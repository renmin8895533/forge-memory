"""Per-work craft diagnostics, evidence, trials, and guarded version promotion.
This module never writes chapters, canon, or the packaged skill library.
"""

import secrets, statistics, re
from collections import Counter, defaultdict
from hashlib import sha256
from psycopg.types.json import Jsonb
import canon, craft, model_router as models

DIM = "语言表现力 画面与感官 人物塑造 情绪感染力 对话质量 剧情推进 节奏控制 叙事技巧 文风一致性".split()
WEIGHTS = [15, 12, 15, 12, 10, 12, 10, 8, 6]
EDITORS = {
    "文学总编": [3],
    "文字编辑": [0, 1],
    "人物编辑": [2],
    "叙事编辑": [5, 6, 7],
    "对话编辑": [4],
    "文风编辑": [8],
    "连续性编辑": [],
}
RULES = [
    "标出同义解释、套话和句尾判断。若动作已传意，删去复述；保留有声音功能的复沓。",
    "用一个能改变人物行动的感官细节建立空间，随后用位置变化检验因果，避免为氛围堆叠意象。",
    "先给角色互斥的选择，让动机通过代价显露。配角也须按自己掌握的信息决定。",
    "在情绪变化前安放触发动作。只留一次有力反应，克制旁白替人解释，保留必要直述。",
    "先区分双方各自要得到什么，按关系、信息差选择打断、回避或让步。去掉互相讲解已知事实的台词。",
    "每个场景至少改变一个选择条件，删掉不影响下一步的重复试探。保留有实际后果的失败。",
    "高压动作后用短暂的具体后果恢复尺度，再以新阻力推动。避免每段都用同样的陡转。",
    "让视角停在可感知处，用前一幕的动作结果开启下一幕，回报已铺垫的悬念。",
    "观察该书句长与称谓变化，模仿叙事距离和信息密度，不拷贝原句或把人物口癖推广到全书。",
]
PRACTICE = [
    "旧站台只剩最后一张票。两名旧友都坚持让对方先走，其中一人知道车不会再来。",
    "夜班值守，门外传来已经停用的工号。值班员依照旧规先查交班簿，搭档却去关灯。",
    "街坊早市，两位熟人因摊位让路起争执，小贩替其中一人把菜送回家。",
    "城门久闭，守卒认出旧日恩师，却发现通行文书上的印泥还是湿的。",
]


def init(db):
    db.execute("""create table if not exists fm_style_profile(book text primary key,data jsonb not null);
 create table if not exists fm_quality(book text,job text,n int,revision int,volume text,scene text,data jsonb not null,created timestamptz default now(),primary key(book,job,n,revision));
 create index if not exists fm_quality_recent on fm_quality(book,created desc);
 create table if not exists fm_skill_version(book text,skill_id text,version int,status text,data jsonb not null,created timestamptz default now(),primary key(book,skill_id,version));
 create table if not exists fm_skill_audit(seq bigserial primary key,book text,skill_id text,version int,action text,reason text,created timestamptz default now());
 create unique index if not exists fm_skill_live on fm_skill_version(book,skill_id) where status='active'""")


def profile(db, book):
    row = db.execute(
        "select data from fm_style_profile where book=%s", (book,)
    ).fetchone()
    return row[0] if row else {}


def dispatch(db, book, signal, job="", before=0, library=None):
    scope = profile(db, book)
    scene = craft.scene(signal)
    label, tip = craft.SCENES[scene][1:]
    if library is None:
        import hub

        library = {x["name"]: x["body"] for x in hub.skills(db) if x["enabled"]}
    selected = []
    for name in dict.fromkeys(
        [
            label,
            "forge-humanize" if scene in ("日常生活", "情感关系") else "forge-scene",
        ]
    ):
        if name in library:
            body = library[name]
            selected.append(
                dict(
                    name=name,
                    version=sha256(body.encode()).hexdigest()[:10],
                    layer="L1",
                    reason=scene,
                    rule=body,
                )
            )
    selected.append(
        dict(name=scene, version=craft.VERSION, layer="L2", reason="当前场景", rule=tip)
    )
    if scope.get("style"):
        selected.append(
            dict(
                name="本书文风",
                version=scope["version"],
                layer="L3",
                reason="作品约束",
                rule=scope["style"],
            )
        )
    for name, ver, d in db.execute(
        """select skill_id,version,data from fm_skill_version where book=%s and status='active' order by created desc""",
        (book,),
    ):
        if d["scene"] == scene:
            selected.append(
                dict(
                    name=name,
                    version=ver,
                    layer="L4",
                    reason=d["purpose"],
                    rule=d["instructions"],
                    exceptions=d["exclusions"],
                )
            )
            break
    examples = []
    if scope.get("examples"):
        for ex in scope["examples"]:
            if scene == ex["scene"] and (
                not ex.get("person") or ex["person"] in signal
            ):
                examples.append({k: ex[k] for k in ("tag", "principle", "avoid")})
    if job and before:
        for (r,) in db.execute(
            """select data from fm_quality where book=%s and scene=%s and job=%s and n<%s and not (data ? 'superseded') order by n desc,revision desc limit 3""",
            (book, scene, job, before),
        ):
            for e in r.get("examples", []):
                if e["kind"] == "正例" and (
                    not e.get("person") or e["person"] in signal
                ):
                    examples.append(
                        dict(
                            tag=e["dimension"],
                            principle=RULES[DIM.index(e["dimension"])],
                            avoid=e["exclusion"],
                        )
                    )
    return dict(
        scene=scene,
        skills=selected,
        examples=examples[:2],
        priority="作者要求优先，其次本书、题材、通用。个人口吻只适用于本人。",
    )


def audit_prompt(indices):
    return (
        "按分工独立评阅。另给 diagnostics 数组，每项必须含 dimension（逐字为指定维度名）、score（0至10数字）、quote（所评正文单段唯一连续原句8至40字，不加外引号）、issue（具体问题或优点）、cause（成因）、advice（可执行建议及适用限制）。不可编造引文。维度为"
        + "、".join(DIM[i] for i in indices)
        + "。"
    )


def evidence(body, raw, allowed):
    lines = canon.paragraphs(body)
    out = {}
    for d in raw if isinstance(raw, list) else []:
        if not isinstance(d, dict) or d.get("dimension") not in allowed:
            continue
        q = d.get("quote")
        score = d.get("score")
        if (
            not isinstance(q, str)
            or not 4 <= len(q) <= 120
            or type(score) not in (int, float)
            or not 0 <= score <= 10
        ):
            continue
        for s in [q, q[1:-1]] if q[:1] + q[-1:] in ("“”", '""', "「」") else [q]:
            if len(s) < 4:
                continue
            hits = [
                (i, m.start())
                for i, x in enumerate(lines, 1)
                for m in re.finditer("(?=" + re.escape(s) + ")", x)
            ]
            if len(hits) == 1:
                if all(
                    isinstance(d.get(k), str) and d[k].strip()
                    for k in ("issue", "cause", "advice")
                ):
                    out[d["dimension"]] = dict(
                        dimension=d["dimension"],
                        score=score,
                        pos=hits[0][0],
                        start=hits[0][1],
                        quote=s,
                        **{k: d[k].strip()[:260] for k in ("issue", "cause", "advice")},
                    )
                break
            if hits:
                break
    return list(out.values())


def final_evidence(body, initial, reviewed, *, revised):
    """Only verified observations on the saved text may influence later chapters."""
    keep = {}
    paragraphs = canon.paragraphs(body)
    for item in reviewed if revised else [*initial, *reviewed]:
        n, at = item.get("pos"), item.get("start")
        q = item.get("quote")
        if (
            type(n) is int
            and 0 < n <= len(paragraphs)
            and type(at) is int
            and at >= 0
            and isinstance(q, str)
            and q
            and paragraphs[n - 1].startswith(q, at)
        ):
            keep[item["dimension"]] = item
    return list(keep.values())


def metadata(dim, scene, book, previous, examples):
    i = DIM.index(dim)
    return dict(
        name=dim + " · " + scene,
        layer="L4",
        purpose="改善反复出现的" + dim + "问题",
        scene=scene,
        triggers=[scene, dim],
        instructions=RULES[i],
        positive_examples=[e for e in examples if e["kind"] == "正例"][:3],
        negative_examples=[e for e in examples if e["kind"] == "反例"][:3],
        scope=book,
        exclusions="不适用于其他作品、角色特有口吻、刻意重复或作者明确要求的例外。",
        dependencies=["L1", craft.SCENES[scene][1]],
        priority="低于作者与作品约束",
        evaluation_set=PRACTICE,
        change_log="同类短板在独立章节重复出现，按场景建立对照。",
        previous=previous,
        dimension=dim,
        tests=[],
    )


def log(db, b, k, v, action, reason):
    db.execute(
        "insert into fm_skill_audit(book,skill_id,version,action,reason) values(%s,%s,%s,%s,%s)",
        (b, k, v, action, reason),
    )


def current(db, b, k):
    return db.execute(
        "select version,data from fm_skill_version where book=%s and skill_id=%s and status='active'",
        (b, k),
    ).fetchone()


def record(db, book, job, n, rev, volume, selection, diagnostics, info):
    scene = selection["scene"]
    weak = set()
    examples = []
    for d in diagnostics:
        if d["score"] < 7.5:
            weak.add(d["dimension"])
        examples.append(
            dict(
                **d,
                kind="反例"
                if d["score"] < 7.5
                else "正例"
                if d["score"] >= 8.5
                else "观察",
                n=n,
                job=job,
                revision=rev,
                scene=scene,
                person=info.get("person", ""),
                view=info.get("pov", ""),
                exclusion="仅适用于同类场景和相同视角，保留人物个人语气",
                status="候选",
            )
        )
    scores = {d["dimension"]: d["score"] for d in diagnostics}
    weights = profile(db, book).get("weights", WEIGHTS)
    denominator = sum(w for k, w in zip(DIM, weights) if k in scores)
    total = (
        round(sum(w * scores.get(k, 0) for k, w in zip(DIM, weights)) / denominator, 2)
        if denominator
        else None
    )
    data = dict(
        **info,
        volume=volume,
        examples=examples,
        scores=scores,
        weights=weights,
        total=total,
        weak=sorted(weak),
        skills=[
            {k: v for k, v in x.items() if k != "rule"} for x in selection["skills"]
        ],
    )
    if not db.execute(
        "insert into fm_quality(book,job,n,revision,volume,scene,data) values(%s,%s,%s,%s,%s,%s,%s) on conflict do nothing returning n",
        (book, job, n, rev, volume, scene, Jsonb(data)),
    ).fetchone():
        return
    # A revision of the same chapter cannot constitute a second observation.
    recent = [
        x[0]
        for x in db.execute(
            """select data from (select distinct on(job,n) job,n,data,created from fm_quality where book=%s and scene=%s and not (data ? 'superseded') order by job,n,revision desc) q order by created desc limit 24""",
            (book, scene),
        )
    ]
    sample_count = db.execute(
        """select count(distinct(job,n)) from fm_quality where book=%s and scene=%s and not (data ? 'superseded')""",
        (book, scene),
    ).fetchone()[0]
    for dim in sorted(weak):
        if sum(dim in r["weak"] for r in recent) < 2:
            continue
        k = scene + "-" + dim
        active = current(db, book, k)
        if active:
            applied = [
                r
                for r in recent
                if any(
                    y["name"] == k and y["version"] == active[0] for y in r["skills"]
                )
            ]
            # Independent volumes, never count two revisions of the same chapter.
            other=next((r for r in applied if r.get("volume") and r["volume"]!=volume),None)
            if other and applied and dim in applied[0]["weak"] and dim in other["weak"]:
                revert(db, book, k, active[0], "跨卷同类场景重复退化，撤回")
                continue
            if len(applied) >= 2 and all(dim in r["weak"] for r in applied[:2]):
                revert(db, book, k, active[0], "发布后两章同项退化，撤回")
                continue
            # Wait for enough real observations of this active version before
            # proposing a successor against it. A rollback always wins.
            if sum(dim in r["weak"] for r in applied) < 2:
                continue
        rows = db.execute(
            "select version,status,data from fm_skill_version where book=%s and skill_id=%s order by version desc limit 1",
            (book, k),
        ).fetchone()
        if rows and (
            rows[1] in ("testing", "ready")
            or (rows[1] == "candidate" and not rows[2].get("trial"))
            or sample_count < rows[2].get("samples", 0) + 3
        ):
            continue
        v = rows[0] + 1 if rows else 1
        d = metadata(
            dim,
            scene,
            book,
            active[0] if active else 0,
            [
                x
                for r in (applied if active else recent)
                for x in r["examples"]
                if x["dimension"] == dim
            ],
        )
        if rows and rows[1] == "candidate":
            db.execute(
                "update fm_skill_version set status='superseded' where book=%s and skill_id=%s and version=%s",
                (book, k, rows[0]),
            )
        d["baseline"] = active[1]["instructions"] if active else ""
        d["samples"] = sample_count
        d["root_causes"] = dict(Counter(x["cause"] for x in d["negative_examples"]))
        d["exercise"] = (
            "用本书当前人物的不同目标设计独立练习，保留设定和信息边界。"
            + RULES[DIM.index(dim)]
        )
        db.execute(
            "insert into fm_skill_version values(%s,%s,%s,'candidate',%s) on conflict do nothing",
            (book, k, v, Jsonb(d)),
        )
        log(db, book, k, v, "candidate", d["change_log"])


def revert(db, b, k, v, why):
    row = current(db, b, k)
    if not row or row[0] != v:
        raise ValueError("当前版本已变化")
    db.execute(
        "update fm_skill_version set status='rolled_back' where book=%s and skill_id=%s and version=%s",
        (b, k, v),
    )
    db.execute(
        "update fm_skill_version set status='active' where book=%s and skill_id=%s and version=%s and status='deprecated'",
        (b, k, row[1].get("previous", 0)),
    )
    log(db, b, k, v, "rolled_back", why)


def grade(tests):
    if len(tests) < 4:
        return "candidate", "回归样本不足"
    targets = [t for t in tests if t["target"]]
    if any(t["damage"] or t["gain"] < -0.5 for t in tests):
        return "rejected", "出现副作用或跨场景退化"
    if (
        len(targets) < 2
        or len(tests) - len(targets) < 2
        or not all(
            t["gain"] >= 0.5 and t["win"] and t.get("agreement") for t in targets
        )
    ):
        return "candidate", "结果不稳定或独立评审有分歧，保留旧版本"
    return "ready", "两个目标任务稳定改善，另两个场景未见显著回归"


def publish(db, b, k, v):
    row = db.execute(
        "select data from fm_skill_version where book=%s and skill_id=%s and version=%s and status='ready' for update",
        (b, k, v),
    ).fetchone()
    if (
        not row
        or grade(row[0]["tests"])[0] != "ready"
        or not row[0].get("trial")
        or len(set(row[0].get("reviewers", []))) < 2
    ):
        raise ValueError("须完成独立盲评与跨场景回归")
    old = current(db, b, k)
    if (old[0] if old else 0) != row[0]["previous"]:
        raise ValueError("旧版已变化，请重新对照")
    db.execute(
        "update fm_skill_version set status='deprecated' where book=%s and skill_id=%s and status='active'",
        (b, k),
    )
    db.execute(
        "update fm_skill_version set status='active' where book=%s and skill_id=%s and version=%s",
        (b, k, v),
    )
    log(db, b, k, v, "active", "独立验证通过，仅对本书同场景生效")


def validate_reviewers(routes):
    if not routes.get("WRITE") or not routes.get("REVIEW") or not routes.get("CHIEF"):
        raise ValueError("请先配置写作、逻辑审稿和主编终审")
    if routes["CHIEF"] == routes["REVIEW"]:
        raise ValueError("逻辑审稿和主编终审须使用两个独立通道")


def propose(db, book, job, d, routes):
    # Candidate synthesis is isolated from the manuscript and production rules.
    import rolling

    old = rolling.read(db, job, "candidate-rule")
    if old:
        if old["routes"] != routes:
            raise ValueError(
                "对照期间通道已变更，请恢复原配置，或取消本次练习再重新验证"
            )
        return old["proposal"]
    samples = [
        {k: x.get(k) for k in ("kind", "issue", "cause", "advice", "quote", "score")}
        for x in d["negative_examples"] + d["positive_examples"]
    ]
    db.commit()
    result = models.chat(
        "WRITE",
        craft.LEARN
        + "你是写作训练编辑。仅归纳跨案例共性，不能把书中事实、称谓、具体人名、专属口癖或片段写入规则。判断技巧缺失、触发不当、上下文不足、指令冲突或执行波动。只输出一个对象，root_cause 说明原因，instructions 为仅适用于给定场景的二至四步精炼技巧，exclusions 写明例外与禁用条件，change_log 说明相对旧方法的改变。每项为字符串，各不超过220字。",
        dict(
            目标=d["dimension"],
            场景=d["scene"],
            旧方法=d.get("baseline", ""),
            基础建议=d["instructions"],
            案例=samples,
        ),
        model=routes["WRITE"],
    )
    proposal = {}
    for field in ("root_cause", "instructions", "exclusions", "change_log"):
        val = result.get(field)
        if not isinstance(val, str) or not 4 <= len(val.strip()) <= 450:
            raise ValueError("技能改进建议不完整，可恢复后重新提炼")
        proposal[field] = val.strip()
    rule = proposal["instructions"] + proposal["exclusions"]
    if any(
        x.get("person")
        and len(x["person"]) >= 2
        and x["person"] in rule
        or len(x["quote"]) >= 6
        and x["quote"] in rule
        for x in d["negative_examples"] + d["positive_examples"]
    ):
        raise ValueError("候选含本书人物或原句，已拦截，可恢复后重新提炼")
    if proposal["instructions"] == d.get("baseline"):
        raise ValueError("候选与原版没有区别")
    rolling.put(db, job, "candidate-rule", dict(routes=routes, proposal=proposal))
    db.commit()
    return proposal


def exercise(db, book, job, p, progress):
    """Four fixed comparisons in a private sandbox. Never save practice as fiction."""
    import rolling

    k = p["skill_id"]
    v = p["version"]
    row = db.execute(
        "select data from fm_skill_version where book=%s and skill_id=%s and version=%s and status in ('candidate','testing')",
        (book, k, v),
    ).fetchone()
    if not row:
        raise ValueError("练习版本失效")
    d = row[0]
    db.execute(
        "update fm_skill_version set status='testing' where book=%s and skill_id=%s and version=%s",
        (book, k, v),
    )
    routes = {k: models.selected().get(k) for k in ("WRITE", "REVIEW", "CHIEF")}
    validate_reviewers(routes)
    progress(0)
    d.update(propose(db, book, job, d, routes))
    progress(0)

    def step(label, role, system, packet):
        old = rolling.read(db, job, label)
        if old:
            return old
        db.commit()
        out = models.chat(role, system, packet, model=routes[role])
        if role == "WRITE":
            if (
                not isinstance(out.get("text"), str)
                or not 80 <= len(out["text"]) <= 2500
            ):
                raise ValueError("独立练习长度不合适")
        else:
            for side in ("甲", "乙"):
                a = out.get(side, {})
                if (
                    not isinstance(a, dict)
                    or type(a.get("score")) not in (int, float)
                    or not 0 <= a["score"] <= 10
                    or type(a.get("damage")) is not bool
                    or not isinstance(a.get("quote"), str)
                    or len(a["quote"]) < 4
                    or packet[side].count(a["quote"]) != 1
                    or not isinstance(a.get("reason"), str)
                    or not a["reason"].strip()
                ):
                    raise ValueError("练习评审引文或评分无效，可恢复重评")
        rolling.put(db, job, label, out)
        db.commit()
        return out

    tests = []
    for i, task in enumerate(d["evaluation_set"]):
        target = i < 2
        tag = "trial-" + str(i)
        base = dict(
            指定情境=task,
            题材=d["scene"] if target else ("日常生活" if i == 2 else "历史悬疑"),
            本书要求=p.get("style", "") if target else "",
            人物练习=p.get("cast", []) if target else [],
        )
        outputs = []
        for j in (0, 1):
            outputs.append(
                step(
                    tag + "-write" + str(j),
                    "WRITE",
                    craft.LEARN
                    + "独立练习约300字，保持事实不变。仅返回含text字段的对象。",
                    dict(base, 技巧=d["instructions"] if j else d.get("baseline", "")),
                )["text"]
            )
        mask = rolling.read(db, job, tag + "-mask") or {"flip": secrets.randbelow(2)}
        rolling.put(db, job, tag + "-mask", mask)
        db.commit()
        gains = []
        damage = False
        for j, role in enumerate(("REVIEW", "CHIEF")):
            flip = mask["flip"] ^ j
            prompt = (
                (
                    "文字编辑，检查措辞和声口。"
                    if j == 0
                    else "总编，检查节奏、设定与人物。"
                )
                + "独立盲评，禁止猜测身份。输出甲乙两对象，各有 score 0至10、quote 同稿连续且唯一的逐字引文8至25字，勿加外引号、damage 布尔表示严重偏题、事实冲突或风格退化、reason 具体证据理由。"
            )
            out = step(
                tag + "-judge" + str(j),
                role,
                prompt,
                dict(
                    base,
                    维度=d["dimension"] if target else "场景风格和可信度",
                    甲=outputs[flip],
                    乙=outputs[1 - flip],
                ),
            )
            new, old = [out[x] for x in ("甲乙" if flip else "乙甲")]
            gains.append(new["score"] - old["score"])
            damage = damage or new["damage"] or gains[-1] < -1
        tests.append(
            dict(
                target=target,
                task=task,
                gain=statistics.mean(gains),
                damage=damage,
                win=min(gains) > 0,
                agreement=max(gains) - min(gains) <= 2,
                delta=gains,
            )
        )
        progress(i + 1)
    status, why = grade(tests)
    d.update(
        tests=tests,
        trial=job,
        reviewers=[routes.get("REVIEW"), routes.get("CHIEF") or routes.get("REVIEW")],
        why=why,
    )
    db.execute(
        "update fm_skill_version set status=%s,data=%s where book=%s and skill_id=%s and version=%s",
        (status, Jsonb(d), book, k, v),
    )
    log(db, book, k, v, status, why)
    if status == "ready" and profile(db, book).get("autoPublish"):
        publish(db, book, k, v)


def train_after_book(db, book, job):
    import jobs

    prefs = profile(db, book)
    if not prefs.get("autoTrain"):
        return
    row = db.execute(
        """select skill_id,version,data from fm_skill_version where book=%s and status='candidate'
    and not data ? 'trial' and exists (select 1 from jsonb_array_elements(data->'negative_examples') x where x->>'job'=%s)
    order by created,skill_id limit 1""",
        (book, job),
    ).fetchone()
    if not row:
        return
    k, v, data = row
    cast = list(
        dict.fromkeys(
            x.get("person") for x in data["negative_examples"] if x.get("person")
        )
    )[:2]
    try:
        with db.transaction():
            validate_reviewers(models.choices(db, book))
            jobs.enqueue(
                db,
                book,
                "create",
                dict(
                    task="exercise",
                    skill_id=k,
                    version=v,
                    style=prefs.get("style", ""),
                    cast=cast,
                ),
            )
    except ValueError as exc:
        log(db, book, k, v, "candidate", str(exc)[:100] + "，保留候选待手动验证")


def view(db, book, q):
    profile_data = profile(db, book)
    if q.action == "notebook" or q.action == "create_task":
        db.execute("select pg_advisory_xact_lock(hashtext(%s))", (book,))
        doc = q.fact or {}
        op = doc.get("op")
        k, v = doc.get("skill_id"), doc.get("version")
        if q.action == "create_task" and op == "exercise":
            import jobs

            row = db.execute(
                "select data from fm_skill_version where book=%s and skill_id=%s and version=%s and status='candidate' for update",
                (book, k, v),
            ).fetchone()
            if not row or row[0].get("trial"):
                raise ValueError("该候选已验证或已变化，请等待新增案例")
            validate_reviewers(models.choices(db, book))
            cast = list(
                dict.fromkeys(
                    x.get("person")
                    for x in row[0]["negative_examples"]
                    if x.get("person")
                )
            )[:2]
            return jobs.enqueue(
                db,
                book,
                "create",
                dict(
                    task="exercise",
                    skill_id=k,
                    version=v,
                    style=profile_data.get("style", ""),
                    cast=cast,
                ),
            )
        if q.action != "notebook":
            raise ValueError("请核对动作")
        if op == "profile":
            style = doc.get("style", "")
            weights = doc.get("weights", WEIGHTS)
            if (
                not isinstance(style, str)
                or len(style) > 1600
                or not isinstance(weights, list)
                or len(weights) != 9
                or not all(type(x) is int and 0 < x < 101 for x in weights)
            ):
                raise ValueError("请核对风格和九项权重")
            profile_data.update(
                style=style,
                weights=weights,
                autoTrain=doc.get("autoTrain") is True,
                autoPublish=doc.get("autoPublish") is True,
                version=profile_data.get("version", 0) + 1,
            )
        elif op == "example":
            row = db.execute(
                "select data from fm_quality where book=%s and job=%s and n=%s and revision=%s",
                (book, doc["job"], doc["n"], doc["revision"]),
            ).fetchone()
            if not row:
                raise ValueError("案例已变化")
            ex = next(
                (
                    x
                    for x in row[0]["examples"]
                    if x["dimension"] == doc["dimension"] and x["kind"] == "正例"
                ),
                None,
            )
            if not ex:
                raise ValueError("只可选用已定位正例")
            item = dict(
                scene=ex["scene"],
                person=ex.get("person"),
                tag=ex["dimension"],
                principle=RULES[DIM.index(ex["dimension"])],
                avoid=ex["exclusion"],
                source=[ex["job"], ex["n"], ex["pos"]],
            )
            if item not in profile_data.setdefault("examples", []):
                profile_data["examples"].append(item)
        elif op == "publish":
            publish(db, book, k, v)
        elif op == "rollback":
            revert(db, book, k, v, "作者手动回滚")
        else:
            raise ValueError("不支持的操作")
        if op in ("profile", "example"):
            db.execute(
                "insert into fm_style_profile values(%s,%s) on conflict(book) do update set data=excluded.data",
                (book, Jsonb(profile_data)),
            )
        return dict(ok=True)
    versions = [
        dict(skill_id=k, version=v, status=s, **d)
        for k, v, s, d in db.execute(
            "select skill_id,version,status,data from fm_skill_version where book=%s order by created desc limit 100",
            (book,),
        )
    ]
    coverage={(name,v):(n,vols) for name,v,n,vols in db.execute("""
        select s->>'name',s->>'version',count(distinct (q.job,q.n)),count(distinct (q.job,q.volume))
        from fm_quality q cross join lateral jsonb_array_elements(q.data->'skills') s
        where q.book=%s and not (q.data?'superseded') group by 1,2""",(book,))}
    for v in versions:
        v["observed"],v["volumes"]=coverage.get((v["skill_id"],str(v["version"])),(0,0))
    history = db.execute(
        "select skill_id,version,action,reason,created::text from fm_skill_audit where book=%s order by seq desc limit 40",
        (book,),
    ).fetchall()
    rows = db.execute(
        """select job,n,revision,volume,scene,data from fm_quality where book=%s and not (data ? 'superseded') order by created desc""",
        (book,),
    ).fetchall()
    trends = defaultdict(list)
    weak = Counter()
    hits = Counter()
    applied = Counter()
    subset = []
    for j, n, v, vol, sc, d in rows:
        if q.query and q.query not in str(
            [j, n, vol, sc, d.get("person"), d["examples"]]
        ):
            continue
        weak.update(d["weak"])
        if d.get("total") is not None:
            trends[vol].append(d["total"])
        for x in d["skills"]:
            if x["layer"] == "L4":
                key = x["name"]
                applied[key] += 1
                if (
                    key.split("-")[-1] in d["scores"]
                    and key.split("-")[-1] not in d["weak"]
                ):
                    hits[key] += 1
        subset.append(dict(job=j, n=n, revision=v, volume=vol, scene=sc, **d))
    n = len(subset)
    tests = [x for v in versions for x in v["tests"]]

    def pct(a, b):
        return round(a * 100 / b, 1) if b else None

    styles = [x["scores"][DIM[-1]] for x in subset if DIM[-1] in x["scores"]]
    return dict(
        items=subset[q.offset : q.offset + q.limit],
        total=n,
        versions=versions,
        profile=profile_data,
        dimensions=DIM,
        weights=profile_data.get("weights", WEIGHTS),
        history=history,
        trends={v: round(statistics.mean(t), 2) for v, t in trends.items()},
        weak=weak,
        metrics=dict(
            有效证据覆盖率=pct(sum(len(x["scores"]) for x in subset), n * len(DIM)),
            问题率=pct(
                sum(bool(x["weak"]) for x in subset),
                sum(bool(x["scores"]) for x in subset),
            ),
            重复问题率=pct(sum(v > 1 for v in weak.values()), len(weak)),
            盲评胜率=pct(sum(t["win"] for t in tests), len(tests)),
            回归率=pct(sum(t["damage"] or t["gain"] < -0.5 for t in tests), len(tests)),
            版本回滚率=pct(
                sum(v["status"] == "rolled_back" for v in versions),
                sum(
                    v["status"] in ("rolled_back", "active", "deprecated")
                    for v in versions
                ),
            ),
            应用后达标率=pct(sum(hits.values()), sum(applied.values())),
            文风均分=round(statistics.mean(styles), 2) if styles else None,
        ),
    )


def panel(db, job, n, body, plan, style, progress):
    """Six independent editorial calls, then the continuity chief in autowrite."""
    audit = []
    for i, (editor, indices) in enumerate(EDITORS.items()):
        if not indices:
            continue
        key = "editor-" + str(i)
        row = db.execute(
            "select data from fm_step where job=%s and n=%s and stage=%s", (job, n, key)
        ).fetchone()
        if row:
            audit.extend(row[0]["items"])
            continue
        db.commit()
        answer = models.chat(
            "REVIEW",
            craft.LEARN
            + "你担任"
            + editor
            + "。只给出本职意见。"
            + audit_prompt(indices),
            dict(风格要求=style, plan=plan, text=body),
        )
        items = evidence(body, answer.get("diagnostics"), {DIM[k] for k in indices})
        for x in items:
            x.update(editor=editor, source="初稿")
        db.execute(
            "insert into fm_step values(%s,%s,%s,%s)",
            (job, n, key, Jsonb(dict(items=items))),
        )
        progress()
        audit.extend(items)
    return audit


def compare(db, job, n, a, b, plan, progress):
    row = db.execute(
        "select data from fm_step where job=%s and n=%s and stage='blind-choice'",
        (job, n),
    ).fetchone()
    if row:
        return row[0]
    flip = secrets.randbelow(1 << 16) % 2
    db.commit()
    answer = models.chat(
        "REVIEW",
        "比较两篇匿名稿与本章目标、人物和文风的相符程度。严禁奖励篇幅或华丽度。给出 winner（甲、乙或平）、reason（具体取舍）、quote（胜稿逐字短引文）。",
        dict(plan=plan, 甲=(a, b)[flip], 乙=(b, a)[flip]),
    )
    winner = answer.get("winner")
    side = "甲乙".find(winner) if winner in ("甲", "乙") else -1
    q = answer.get("quote")
    pick = (
        side ^ flip
        if side >= 0
        and isinstance(q, str)
        and len(q) >= 4
        and (a, b)[side ^ flip].count(q) == 1
        else None
    )
    result = dict(
        pick=pick,
        reason=str(answer.get("reason", ""))[:300],
        quote=q if pick is not None else "",
        flip=flip,
    )
    db.execute(
        "insert into fm_step values(%s,%s,'blind-choice',%s)", (job, n, Jsonb(result))
    )
    progress()
    return result
