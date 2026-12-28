"""Forked manuscripts and hold-out exams. Never write to source chapters."""

import re, secrets
import holdout
import passages
from psycopg.types.json import Jsonb
import model_router as models
import roster, lens, lore

MODES = {
    "new":"原创新书",
    "continue": "原著续写",
    "rewrite": "全书重写",
    "parallel": "平行世界",
    "voice": "文风仿写",
    "polish": "精品精修",
    "rebuild": "剧情重构",
}
WEIGHTS = {
    "人物一致": 15,
    "剧情逻辑": 15,
    "文风": 15,
    "阅读爽感": 12,
    "人物鲜活": 10,
    "沉浸感": 10,
    "节奏": 8,
    "对白": 5,
    "创意": 5,
    "追读意愿": 5,
}
STEPS = {
    "eco": ["PLAN", "WRITE"],
    "fine": ["PLAN", "WRITE", "REVIEW", "REVISE", "CHIEF"],
    "max": ["PLAN", "SCENE", "WRITE", "REVIEW", "STYLE", "READER", "REVISE", "CHIEF"],
}
SKETCH = "提炼明确可执行的场景目标、人物动机和代价。返回 JSON {text:场景单}。"
PROMPTS = {
    "PLAN": "担任剧情策划，衔接前文并尊重分叉边界。" + SKETCH,
    "SCENE": "将剧情拆成有环境阻力和信息差的动作节点。" + SKETCH,
    "WRITE": "担任正文作家，按创作模式和计划写完整中文小说正文。以场景推进，用人物行动呈现代价和选择。仿写只借叙事技巧，避免复用人物与原句。返回 {text:正文,memory:人物状态、知情、物品、战力、伏笔和因果变化摘要}。",
    "REVIEW": "连续性编辑。核对上一次到场的环境变化、已交付的物品和队友去向。指出依靠新证词直接解谜、跳过试探和验证的段落。检查人物知情、动机、物品消耗、力量边界和因果。返回 {text:逐处引用和修改建议}。",
    "STYLE": "文学编辑。审读声音、节奏、过度解释、机械排比和重复结构。返回 {text:逐处修改建议}。",
    "READER": "资深读者。标出期待建立、情绪兑现、弃读点与追读悬念。返回 {text:阅读感受与依据}。",
    "REVISE": "精修作家。只修有证据的问题，保留叙事意外与作者声音。返回 {text:修改后完整正文,memory:人物、知情、物品、战力、伏笔和因果变化摘要}。",
    "CHIEF": "总编辑。复核定稿条件和审校意见，指出仍需作者决断的问题。返回 {text:通过或退修及理由}。",
}


def init(db):
    lens.init(db)
    db.execute("""
    CREATE TABLE IF NOT EXISTS fm_lane(id text primary key,book text not null,name text not null,
    mode text not null,cut int not null,created timestamptz default now(),unique(book,name));
    CREATE TABLE IF NOT EXISTS fm_leaf(lane text references fm_lane,n int not null,rev int not null,
    data jsonb not null,created timestamptz default now(),primary key(lane,n,rev));
    CREATE TABLE IF NOT EXISTS fm_step(job text,n int,stage text,data jsonb not null,primary key(job,n,stage));
    CREATE TABLE IF NOT EXISTS fm_exam(id text primary key,book text,n int,data jsonb,created timestamptz default now());
    CREATE TABLE IF NOT EXISTS fm_preference(id text primary key,scope text,label text,rule text,created timestamptz default now());
    CREATE TABLE IF NOT EXISTS fm_mark(book text,origin boolean,n int,pos int,note text,primary key(book,origin,n,pos));
    """)


def uid():
    return secrets.token_hex(12)


def clean(s, cap=30000, optional=False):
    if not isinstance(s, str) or len(s) > cap or not optional and not s.strip():
        raise ValueError(f"请填写内容，长度不超过 {cap} 字")
    return s.strip()


def source(db, book, n):
    row = db.execute("select body from fm_chapter where book=%s and origin and n=%s", (book, n)).fetchone()
    if not row:
        raise ValueError("该原著章节不存在")
    return row[0]


def lane(db, book, key):
    row = db.execute("SELECT name,mode,cut FROM fm_lane WHERE id=%s AND book=%s", (key, book)).fetchone()
    if not row:
        raise ValueError("分支不存在")
    return dict(key=key, name=row[0], mode=row[1], cut=row[2])


def leaf(db, key, n, rev=None):
    row = db.execute(
        """select rev,data from fm_leaf where lane=%s and n=%s AND (%s::int IS NULL OR rev=%s)
                    order by rev desc limit 1""",
        (key, n, rev, rev),
    ).fetchone()
    return (
        dict(rev=row[0], **row[1])
        if row
        else dict(rev=0, text="", plan="", memory="", reviews={}, approved=False)
    )


def save(db, key, n, expected, value):
    db.execute("select pg_advisory_xact_lock(hashtext(%s))", (key,))
    current = leaf(db, key, n)
    if expected != current["rev"]:
        raise ValueError("已有新版本，请复制本地改动再重新打开")
    if current["rev"] and value.get("text")!=current.get("text"):
        value={k:v for k,v in value.items() if k not in ("trail","endingStyle")}
    db.execute(
        "INSERT INTO fm_leaf(lane,n,rev,data) VALUES(%s,%s,%s,%s)", (key, n, expected + 1, Jsonb(value))
    )
    passages.index(db,key,n,expected+1,value)
    if current.get("job") and value.get("text")!=current.get("text"):
        db.execute("""update fm_quality set data=data||jsonb_build_object('superseded',%s::int)
          where job=%s and n=%s and not(data ? 'superseded')""",(expected+1,current["job"],n))
    return dict(rev=expected + 1)


def prefs(db, book):
    genre = roster.load(db, book).get("genre", "")
    return [
        dict(key=k, scope=s, rule=r)
        for k, s, r in db.execute(
            """select id,scope,rule from fm_preference
      where (scope='book' and label=%s) or (scope='genre' and label=%s) or scope='all'
      order by created desc limit 60""",
            (book, genre),
        )
    ]


def learn(old, new):
    if not old or old == new:
        return []
    out = []
    for k, p in [
        ("心理解释", "心想|心里|心中|感到|意识到"),
        ("交锋动作", lens.SCENES["交锋"]),
        ("对白", lens.SCENES["对白"]),
        ("转折", lens.SCENES["转折"]),
        ("场景感官", "声|味|温|冷|光|摸|看|闻|烫"),
    ]:
        d = len(re.findall(p, new)) - len(re.findall(p, old))
        if d:
            out.append(
                ("多用" if d > 0 else "精简")
                + k
                + ("，保留推动剧情的部分" if d < 0 else "，通过具体细节推动场景")
            )
    if len(new) < len(old) * 0.9:
        out.append("压缩铺垫，尽早进入决定性的行动")
    if len(new) > len(old) * 1.1:
        out.append("给关键选择补上过程和后果")
    return out[:6]


def branch_page(db, book, q):
    lanes = [
        dict(key=k, name=t, mode=m, cut=c)
        for k, t, m, c in db.execute(
            "SELECT id,name,mode,cut FROM fm_lane WHERE book=%s ORDER BY created DESC", (book,)
        )
    ]
    result = dict(
        lanes=lanes, modes=MODES, rules=prefs(db, book), genre=roster.load(db, book).get("genre", "")
    )
    if not q.key:
        return result
    b = lane(db, book, q.key)
    chapters = [
        dict(n=n, rev=r, approved=a)
        for n, r, a in db.execute(
            """select distinct on(n) n,rev,data->'approved'
        from fm_leaf where lane=%s order by n,rev desc""",
            (q.key,),
        )
    ]
    n = max(b["cut"] + 1, q.chapter)
    versions = [
        dict(rev=r, date=str(d)[:16])
        for r, d in db.execute(
            "select rev,created from fm_leaf where lane=%s and n=%s order by rev desc limit 50", (q.key, n)
        )
    ]
    return dict(
        **result, lane=b, chapters=chapters, n=n, versions=versions, leaf=leaf(db, q.key, n, q.revision)
    )


def edit(db, book, q):
    d = q.fact or {}
    if q.kind == "fork":
        if q.mode not in MODES:
            raise ValueError("未知创作模式")
        cut = q.start - 1
        if cut:
            source(db, book, cut)
        key = uid()
        if not db.execute(
            "insert into fm_lane(id,book,name,mode,cut) values(%s,%s,%s,%s,%s) on conflict do nothing",
            (key, book, clean(q.query, 64), q.mode, cut),
        ).rowcount:
            raise ValueError("存在同名分支")
        return dict(key=key)
    if q.kind == "save":
        b = lane(db, book, q.key)
        if q.chapter <= b["cut"] or (q.chapter > b["cut"] + 1 and not leaf(db, q.key, q.chapter - 1)["rev"]):
            raise ValueError("请按章节顺序保存")
        prev = leaf(db, q.key, q.chapter)
        value = dict(
            text=clean(q.text, 60000, True),
            plan=clean(q.brief, 12000, True),
            memory=clean(q.query, 2000, True),
            approved=d.get("approved") is True,
            reviews=prev.get("reviews", {}),
        )
        if value["approved"] and not value["text"]:
            raise ValueError("正文为空")
        return dict(
            **save(db, q.key, q.chapter, q.revision, value), suggest=learn(prev["text"], value["text"])
        )
    if q.kind == "rule":
        if q.op == "remove":
            if q.key not in [p["key"] for p in prefs(db, book)]:
                raise ValueError("规则不存在")
            db.execute("delete from fm_preference where id=%s", (q.key,))
        else:
            label = {"all": "*", "book": book, "genre": roster.load(db, book).get("genre")}.get(q.mode)
            if not label:
                raise ValueError("请先在模型页设置作品类型")
            db.execute(
                "insert into fm_preference(id,scope,label,rule) values(%s,%s,%s,%s)",
                (uid(), q.mode, label, clean(q.text, 300)),
            )
        return dict(rules=prefs(db, book))
    if q.kind == "mark":
        values = (book, q.origin is not False, q.chapter, q.offset)
        if q.op == "remove":
            db.execute("DELETE FROM fm_mark WHERE book=%s AND origin=%s AND n=%s AND pos=%s", values)
        else:
            if not db.execute(
                """SELECT 1 FROM fm_chapter c WHERE book=%s and origin=%s and n=%s and
              (%s=0 OR EXISTS(SELECT 1 FROM fm_para WHERE chapter=c.id AND pos=%s))""",
                (*values, q.offset),
            ).fetchone():
                raise ValueError("章段不存在")
            db.execute(
                """INSERT INTO fm_mark VALUES(%s,%s,%s,%s,%s) ON CONFLICT(book,origin,n,pos)
                    DO UPDATE SET note=excluded.note""",
                (*values, clean(q.text, 900, True)),
            )
        return dict(ok=True)
    if q.kind == "score":
        exam = get_exam(db, book, q.key)
        scores = d.get("ratings")
        if not isinstance(scores, list) or len(scores) != len(exam["entries"]) or exam.get("ratings"):
            raise ValueError("请检查评分或刷新")
        exam["ratings"] = [rating(x) for x in scores]
        db.execute("update fm_exam set data=%s where id=%s", (Jsonb(exam), q.key))
        return public_exam(exam)
    raise ValueError("未知修改")


def rating(nums):
    if not isinstance(nums, list) or len(nums) != 10 or any(type(n) != int or not 1 <= n <= 10 for n in nums):
        raise ValueError("每项给出 1 至 10 的整数")
    return dict(values=nums, total=round(sum(a * b for a, b in zip(nums, WEIGHTS.values())) / 10, 1))


def get_exam(db, book, key):
    row = db.execute("select data from fm_exam where id=%s and book=%s for update", (key, book)).fetchone()
    if not row:
        raise ValueError("测评不存在")
    return row[0]


def public_exam(data):
    if data.get("ratings"):
        return data
    result = dict(entries=[dict(text=e["text"]) for e in data["entries"]], judged=bool(data.get("judge")))
    # Aggregate comparisons never contain the order or authors of anonymous drafts.
    if data.get("comparison"):
        result["comparison"] = data["comparison"]
    return result


def exams(db, book, key):
    results = []
    totals = {}
    for k, n, d in db.execute(
        "select id,n,data-'entries'-'comparison' as base from fm_exam where book=%s order by created desc limit 100",
        (book,),
    ):
        results.append(dict(key=k, n=n, revealed=bool(d.get("ratings"))))
        if d.get("caption"):
            results[-1]["caption"] = d["caption"]
        if d.get("ratings"):
            for label, r in zip(d["labels"], d["ratings"]):
                totals.setdefault(label, []).append(r["total"])
    return dict(
        weights=WEIGHTS,
        items=results,
        ranking={k: round(sum(v) / len(v), 1) for k, v in totals.items()},
        exam=public_exam(get_exam(db, book, key)) if key else None,
    )


def prepare(db, book, p):
    kind = p["task"]
    if kind=="identity":return p["count"]
    if kind=="exercise":return 4
    n = p["n"]
    if kind == "auto":return p["count"]
    if kind == "exam":
        if (
            n < 2
            or not db.execute(
                "select 1 from fm_chapter where book=%s and origin and n=%s", (book, n)
            ).fetchone()
        ):
            raise ValueError("请选择有前文的原著章")
        p["candidates"] = models.choices(db, book)["CANDIDATES"]
        if not 2 <= len(p["candidates"]) <= 5:
            raise ValueError("请先在模型设置中选 2–5 名盲测候选")
        return len(p["candidates"])
    if kind == "judge":
        exam = get_exam(db, book, p["key"])
        target = db.execute("SELECT n FROM fm_exam WHERE book=%s AND id=%s", (book, p["key"])).fetchone()[0]
        if n != target:
            raise ValueError("轮次与目标章不符")
        if exam.get("judge"):
            raise ValueError("本轮已评")
        judge = models.choices(db, book).get("READER") or models.choices(db, book).get("REVIEW")
        if not judge or judge in {x.split(" · ")[0] for x in exam["labels"]}:
            raise ValueError("请另选不参加试写的读者评审模型")
        p["judge"] = judge
        return 1
    if kind == "paragraph":
        clean(p["text"], 5000)
        return 1
    b = lane(db, book, p["key"])
    if kind != "draft" or n <= b["cut"] or p["mode"] not in STEPS:
        raise ValueError("请检查分支和模式")
    if n > b["cut"] + 1 and not leaf(db, p["key"], n - 1)["rev"]:
        raise ValueError("请先完成上一章")
    if p["revision"] != leaf(db, p["key"], n)["rev"]:
        raise ValueError("请刷新版本")
    if b["mode"] in ("rewrite", "polish", "rebuild"):
        source(db, book, n + p["count"] - 1)
    if not 1 <= p["count"] <= 50:
        raise ValueError("一次最多生成 50 章草稿")
    if db.execute(
        "SELECT 1 FROM fm_leaf WHERE lane=%s AND n>%s AND n<%s LIMIT 1", (p["key"], n, n + p["count"])
    ).fetchone():
        raise ValueError("批量生成范围内已有后续稿件")
    return len(STEPS[p["mode"]]) * p["count"]


def prefix(db, book, n):
    # No summaries, route preferences, facts, branch state or suffix titles in held-out context.
    return [
        dict(n=k, tail=t)
        for k, t in reversed(
            db.execute(
                """select n,right(body,3600) from fm_chapter
        where book=%s and origin and n<%s order by n desc limit 3""",
                (book, n),
            ).fetchall()
        )
    ]


def execute(db, book, job, p, progress):
    if p.get("task")=="identity":
        import identity_review
        return identity_review.execute(db,book,job,p,progress)
    if p.get("task")=="exercise":
        import evolution
        return evolution.exercise(db,book,job,p,progress)
    key = p["key"]
    n = p["n"]
    kind = p["task"]
    if kind == "auto":
        import autowrite
        return autowrite.run(db,book,job,p,progress)
    old = {(i, k): v for i, k, v in db.execute("select n,stage,data from fm_step where job=%s", (job,))}

    def step(i, k, role, task, data, model=None):
        if (i, k) in old:
            return old[i, k]
        progress(len(old))
        roster.CHAPTER.set(i)
        response = models.chat(role, task, data, model)
        if not isinstance(response, dict):
            raise ValueError("无效输出")
        if k == "judge":
            scores = response.get("ratings")
            if not isinstance(scores, list) or len(scores) != len(data["entries"]):
                raise ValueError("评分数量不符")
            value = dict(scores=[rating(a) for a in scores], note=clean(response.get("note", ""), 2000, True))
        elif k == "paragraph":
            value = dict(a=clean(response.get("a"), 6000), b=clean(response.get("b"), 6000), source=p["text"])
        else:
            value = dict(
                text=clean(response.get("text")), memory=clean(response.get("memory", ""), 2000, True)
            )
        db.execute("insert into fm_step values(%s,%s,%s,%s)", (job, i, k, Jsonb(value)))
        old[i, k] = value
        progress(len(old))
        return value

    if kind == "paragraph":
        step(
            n,
            "paragraph",
            "REVISE",
            "针对问题提供两种有差异的段落修改，保持人物与事实，返回 {a:克制版,b:场景版}。",
            dict(text=p["text"], goal=p["goal"]),
        )
        return
    if kind == "exam":
        import json

        context = json.loads(holdout.packet(db, book, n, with_callbacks=True))
        if p.get("mode") == "memory":
            context = holdout.dossiers(db,book,n,context)
        context["共同要求"] = p["goal"]
        if p["target"]:
            context["目标字数"] = p["target"]
        def packet_for(model):
            if p.get("mode") not in ("", "auto"):return context
            import autowrite
            signal=context["衔接原文"][-1]+p["goal"]
            return {**context,**autowrite.memory(db,book,n-1,model,"WRITE",signal)}
        entries = [
            step(
                n,
                str(i),
                "WRITE",
                holdout.INSTRUCTIONS,
                packet_for(model),
                model,
            )["text"]
            for i, model in enumerate(p["candidates"])
        ]
        # Only after all writers have finished can the answer be read.
        items = list(zip(p["candidates"], entries)) + [("原著", source(db, book, n))]
        secrets.SystemRandom().shuffle(items)

        data = dict(entries=[dict(text=holdout.anonymous(t)) for _, t in items], labels=[a for a, _ in items])
        db.execute("insert into fm_exam(id,book,n,data) values(%s,%s,%s,%s)", (job, book, n, Jsonb(data)))
        return
    if kind == "judge":
        exam = get_exam(db, book, key)
        if p["judge"] in {x.split(" · ")[0] for x in exam["labels"]}:
            raise ValueError("评审须独立")
        value = step(
            n,
            "judge",
            "READER",
            "按维度顺序逐篇匿名给1至10整数分，允许不同发展。返回 {ratings:二维数组,note:差异依据}。",
            dict(prefix=prefix(db, book, n), weights=list(WEIGHTS), entries=exam["entries"]),
            p["judge"],
        )
        exam = get_exam(db, book, key)
        exam["judge"] = value
        db.execute("update fm_exam set data=%s where id=%s", (Jsonb(exam), key))
        return
    branch = lane(db, book, key)
    rules = [r["rule"] for r in prefs(db, book)][:20]
    stages = STEPS[p["mode"]]
    for i in range(n, n + p["count"]):
        current = leaf(db, key, i)
        if current.get("job") == job:
            continue
        expected = p["revision"] if i == n else 0
        if expected != current["rev"]:
            raise ValueError("已手动修改，请从最新版本重新创建任务")
        history = [
            dict(n=num, memory=d.get("memory"), tail=d["text"][-1200:])
            for num, d in db.execute(
                """SELECT DISTINCT ON(n) n,data FROM fm_leaf
            WHERE lane=%s AND n<%s ORDER BY n DESC,rev DESC LIMIT 8""",
                (key, i),
            )
        ]
        rewrite = branch["mode"] in ("rewrite", "polish", "rebuild")
        cut = branch["cut"]
        context = dict(
            mode=MODES[branch["mode"]],
            n=i,
            goal=p["goal"],
            target=p["target"] or 2000,
            plan=current["plan"],
            existing=current["text"],
            rules=rules,
            branch=history,
            original=prefix(db, book, cut + 1),
        )
        context["persistent"] = long_memory(db, key, i, p["goal"] + " " + current["plan"])
        if cut:
            context["craft"] = lens.craft(db, book, cut, p["goal"] + " " + current["plan"])
        if rewrite:
            context["material"] = source(db, book, i)
        if cut and branch["mode"] != "voice":
            context["facts"] = [
                {k: x.get(k) for k in ("kind", "subject", "detail", "chapter")}
                for x in lore.history(db, book, until=cut, origin=True)
            ][-45:]
        if branch["mode"] == "voice":
            context["style"] = reading_style(context.pop("original"))
        for stage in stages:
            role = "PLAN" if stage == "SCENE" else stage
            if stage in ("REVIEW", "READER", "STYLE"):
                # Reviewers see the same draft without the other reviewers' conclusions.
                packet = {k: v for k, v in context.items() if k not in ("REVIEW", "READER", "STYLE")}
            else:
                packet = context
            if branch["mode"]=="continue":
                import canon
                mode=roster.SETTINGS.get().get("memory_mode","auto")
                signal=(context["original"][-1]["tail"] if context["original"] else "")+p["goal"]+context.get("PLAN",{}).get("text","")
                packet={k:v for k,v in packet.items() if k!="facts"}
                if mode=="excerpt":
                    packet.pop("persistent",None)
                    packet.pop("craft",None)
                    packet["branch"]=[dict(n=x["n"],tail=x["tail"]) for x in history]
                state=canon.project(canon.rows(db,book,cut,key,i-1))
                rep=canon.report(db,book,cut,signal,key,i-1,items=state)
                viewpoint=context.get("PLAN",{}).get("pov","")
                packet.update(canon.packet(rep,mode,role,viewpoint))
                if role in ("WRITE","REVISE"):
                    packet=canon.redact(packet,state,viewpoint)
            context[stage] = step(i, stage, role, PROMPTS[stage], packet)
        result = context.get("REVISE", context["WRITE"])
        value = dict(
            **result,
            plan=context["PLAN"]["text"],
            reviews={s: context[s]["text"] for s in stages if s not in ("PLAN", "WRITE", "REVISE")},
            job=job,
            approved=False,
        )
        save(db, key, i, expected, value)
        db.commit()


def long_memory(db, key, n, goal):
    """Use only the newest prior revisions of this manuscript."""
    ranked=passages.recall(db,key,n-9,goal,ledger=True)
    return [dict(chapter=r["n"],changes=r["quote"]) for r in sorted(ranked,key=lambda r:r["n"])]


def reading_style(rows):
    return [lens.analyze(list(enumerate(r["tail"].splitlines(), 1)))["rhythm"] for r in rows]
