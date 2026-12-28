"""Author-approved, rolling volume plans. Plans are never published as facts."""

from datetime import datetime, timezone
from difflib import SequenceMatcher
from copy import deepcopy
import json
import re
from psycopg.types.json import Jsonb

import canon
import craft
import model_router as models
import novel

MASTER = "核心创意 世界观与规则 主线剧情 人物命运 反派与势力 核心谜团 核心伏笔 全书阶段 最终结局".split()
VOLUME = (
    "name arc 核心冲突 人物重点 关键事件 伏笔计划 卷末钩子 前置条件 完成条件".split()
)
ARC = "目标 冲突 转折 人物变化 结束条件".split()
CHAPTER = "目的 事件 人物 场景 节奏 揭示 钩子".split()
REVIEW = "目标完成度 因果 人物状态 知识边界 伏笔状态 剧情债务 世界与资源 遗留问题 总纲偏离".split()
CHOICE = "卷名 主题 梗概 承接 目标 冲突 对手 人物弧线 关键阶段 伏笔与证据 新要素理由 卷末转折 后续影响 风险与待确认".split()
SCORES = "总纲契合 承接 人物 伏笔 新鲜度 因果 空间 风险控制".split()
CHECKS = "因果 时间线 人物动机 知识边界 伏笔 剧情债务 世界规则 总纲与结局".split()
CONTROLS = "卷长度 剧情自由度 伏笔密度 人物出场 主支线比例 卷末钩子".split()
LABELS = dict(
    master="全书总纲",
    frame="分卷框架",
    detail="当前卷规划",
    assess="完卷评估",
    options="下卷方案",
    sync="规划同步",
    chapter="章节审阅",
    revision="章节修订",
    next="下卷构思",
    writing="逐章创作",
    complete="全书完成",
)
LEVELS = ("锁定", "可调", "开放")
POLICY = """你是长篇小说总编。只输出一个 JSON 对象。规划不是事实。先遵守作者锁定项与结局，再查已发生正文。
早期伏笔、知识边界、生死、物品必须以证据与当前状态为准。证据不足写明待确认，不得补造。待核内容不能擅自兑现。
所有字段用中文简洁具体填写，除明确的对象、数组、整数、布尔字段外均用单段字符串，没有的写无或待确认。"""
PROMPTS = {
    "master": "只拟总纲，不拆卷。返回 title 书名和 sections 对象，键为"
    + "/".join(MASTER)
    + "，逐项阐明读者体验、动机代价、谜团知情与揭露顺序、伏笔兑现和结局约束。",
    "frame": "依据已确认总纲拆分本次篇幅。返回 volumes 数组，每项字段 "
    + "/".join(VOLUME)
    + "。name 是卷名，arc 是目标。另含 chapters 正整数预计章数、words 预计字数。每卷另给 needs 和 yields 字符串数组，分别列成立前提与卷末新约束。同一依赖使用一致短名。当前与下卷给章数，远卷可填0，远期只定方向和依赖，终局保留结局约束。每卷每字段不超60字。",
    "detail": "只深化指定当前卷。按已选方案精修，返回 卷大纲、人物弧线、伏笔计划、卷末转折、完成条件、风险、stages 数组（每项含"
    + "/".join(ARC)
    + "）、checks 对象（键为"
    + "/".join(CHECKS)
    + "）。另给 blocked 布尔值表示有未解决的硬冲突或缺乏关键依据。必须检查选案或合并后的合理性，不满足则说明。",
    "outlines": "只为指定的卷内章序区间逐章拟定细纲，不写正文。返回 chapters 数组，长度严格等于请求数量，逐章含"
    + "/".join(CHAPTER)
    + "/pov/time。每字段最多55字，pov是视角人物，time为剧情时间。上文已完成章不能重写。",
    "assess": "对照计划和实际正文评估。返回 report 对象，键为"
    + "/".join(REVIEW)
    + "。再给 differences 数组，逐项含 计划、实际、处置（完成/延期/取消/替代/保留/新增/待确认）、章序（材料中的内部整数序号）、引文（本卷该章同段逐字引文，不能确认时留空）、影响。检查每个完成条件，未完成不算实现。",
    "options": "根据完卷评估、全书状态和上卷原文生成指定数量的实质不同路线。可侧重主线、人物谜团、新局势或更适合本书的方向。不得改名复述。返回 options 数组，每项含"
    + "/".join(CHOICE)
    + "，另含 scores 对象，键为"
    + "/".join(SCORES)
    + "，值为1到10的整数，越高越好，并给 评价 说明取舍。以已核实章序及原段为依据，不得回收废弃线索。",
    "sync": "在新卷细纲拟好后同步更远分卷。返回 changes 数组，每项含 卷序（绝对整数，从1起）、原计划、建议、原因、依赖。请复核定稿后的阶段和细纲相互依赖、时间线、锁定项和终局可达性。只建议当前卷之后的方向，不锁死远期细节。另含 结局可达性、替代路径、受影响对象、重大变更（布尔）。禁止改变锁定项。",
}


def controls(raw):
    if not isinstance(raw, dict):
        raise ValueError("请核对创作参数")
    result = {k: novel.clean(raw.get(k, ""), 180, True) for k in CONTROLS}
    # Requests from older agents retain their original checkpoints.
    result["opening"]=raw.get("opening","direct")
    result["review"]=raw.get("review","detailed")
    if result["opening"] not in ("direct","pick","delegate") or result["review"] not in ("key","detailed"):
        raise ValueError("请选择开篇和审阅方式")
    result["horizon"] = raw.get("horizon", 3)
    if type(result["horizon"]) is not int or not 1 <= result["horizon"] <= 12:
        raise ValueError("规划范围为1至12卷")
    for k in ("each", "skipDetail", "manualNext"):
        if type(raw.get(k, False)) is not bool:
            raise ValueError("确认策略无效")
        result[k] = raw.get(k, False)
    return result


def text(x, limit=2800):
    if isinstance(x, (list, dict)):
        x = json.dumps(x, ensure_ascii=False)
    return novel.clean(x, limit)


def fields(raw, keys):
    if not isinstance(raw, dict):
        raise ValueError("规划内容缺少字段")
    return {k: text(raw.get(k)) for k in keys}


def listing(raw, key, lo=1, hi=500):
    x = raw.get(key)
    if (
        not isinstance(x, list)
        or not lo <= len(x) <= hi
        or any(not isinstance(r, dict) for r in x)
    ):
        raise ValueError(f"请检查 {key} 的条目和数量")
    return x


def validate(phase, raw, count=None):
    if not isinstance(raw, dict):
        raise ValueError("规划结果格式异常")
    if phase == "master":
        levels = raw.get("levels", {})
        if not isinstance(levels, dict) or any(
            x not in LEVELS for x in levels.values()
        ):
            raise ValueError("总纲分级无效")
        return dict(
            title=text(raw.get("title"), 120),
            sections=fields(raw.get("sections"), MASTER),
            levels={
                k: levels.get(
                    k, "锁定" if k in ("世界观与规则", "最终结局") else "可调"
                )
                for k in MASTER
            },
        )
    if phase == "frame":
        vs = []
        for i, v in enumerate(listing(raw, "volumes")):
            row = fields(v, ["name", "arc"])
            from narrative import labels
            for dependency in ("needs","yields"):
                if dependency in v:
                    row[dependency]=labels(v[dependency])
            for k in VOLUME[2:]:
                row[k] = text(v.get(k) or "待定", 500)
            for k, cap in (("chapters", 20000), ("words", 10000000)):
                n = v.get(k) or 0
                if type(n) is not int or not 0 <= n <= cap:
                    raise ValueError("请核对卷章数和字数")
                row[k] = n
            vs.append(row)
        return dict(volumes=vs)
    if phase == "outlines":
        return dict(
            chapters=[
                {
                    **fields(x, CHAPTER),
                    "pov": novel.clean(x.get("pov") or "", 100, True),
                    "time": novel.clean(x.get("time") or "", 150, True),
                }
                for x in listing(raw, "chapters", count, count)
            ]
        )
    if phase == "detail":
        r = fields(raw, "卷大纲 人物弧线 伏笔计划 卷末转折 完成条件 风险".split())
        if type(raw.get("blocked")) is not bool:
            raise ValueError("需明确是否存在阻断项")
        r.update(
            stages=[fields(x, ARC) for x in listing(raw, "stages", 1, 100)],
            checks=fields(raw.get("checks"), CHECKS),
            blocked=raw["blocked"],
        )
        if count:
            r.update(validate("outlines", raw, count))
        return r
    if phase == "assess":
        diff = []
        for x in listing(raw, "differences"):
            diff.append(
                {
                    **fields(x, ["计划", "实际", "处置", "影响"]),
                    "章序": x.get("章序") if type(x.get("章序")) is int else 0,
                    "引文": novel.clean(x.get("引文") or "", 300, True),
                }
            )
        return dict(report=fields(raw.get("report"), REVIEW), differences=diff)
    if phase == "options":
        out = []
        for x in listing(raw, "options", count, count):
            scores = x.get("scores")
            if not isinstance(scores, dict) or not all(
                type(scores.get(k)) is int and 1 <= scores[k] <= 10 for k in SCORES
            ):
                raise ValueError("请按八项指标评估下卷")
            out.append(
                {
                    **fields(x, CHOICE + ["评价"]),
                    "scores": {k: scores[k] for k in SCORES},
                }
            )
        distinct(out)
        return dict(options=out)
    if phase == "sync":
        r = fields(raw, ["结局可达性", "替代路径", "受影响对象"])
        if type(raw.get("重大变更")) is not bool:
            raise ValueError("缺少变更级别")
        r["重大变更"] = raw["重大变更"]
        r["changes"] = []
        for x in listing(raw, "changes", 0):
            if type(x.get("卷序")) is not int:
                raise ValueError("卷序异常")
            r["changes"].append(
                {"卷序": x["卷序"], **fields(x, ["原计划", "建议", "原因", "依赖"])}
            )
        return r
    raise ValueError("不支持的规划阶段")


def distinct(opts):
    signals = []
    for x in opts:
        seq = re.sub(
            r"[\W\d_]+",
            "",
            "".join(x[k] for k in ["目标", "冲突", "关键阶段", "卷末转折"]),
        )[:1800]
        if not seq or any(SequenceMatcher(None, seq, a).ratio() > 0.8 for a in signals):
            raise ValueError("方案过于相似，请重新构思冲突与结局")
        signals.append(seq)


def read(db, job, stage="rolling"):
    r = db.execute(
        "select data from fm_step where job=%s and n=0 and stage=%s", (job, stage)
    ).fetchone()
    return r[0] if r else {}


def put(db, job, key, data):
    db.execute(
        """insert into fm_step values(%s,0,%s,%s) on conflict(job,n,stage)
      do update set data=excluded.data""",
        (job, key, Jsonb(data)),
    )


def initial():
    return dict(
        phase="master",
        seq=0,
        vol=0,
        first=0,
        accepted={},
        draft={},
        note="",
        waiting=False,
    )


def record(db, job, s, action, reason, done):
    s["seq"] += 1
    key = "revision-%06d" % s["seq"]
    entry = dict(
        seq=s["seq"],
        action=action,
        reason=reason,
        phase=s["phase"],
        volume=s["vol"] + 1,
        at=datetime.now(timezone.utc).isoformat(),
        by="规划模型" if action in ("生成草案", "修订候选","预授权确认") else "作者",
        done=done,
        proposal=s.get("proposal"),
        affected=impact(s, done),
        accepted=s["accepted"],
        draft=s.get("draft", {}),
        selection=s.get("selection"),
    )
    db.execute("insert into fm_step values(%s,0,%s,%s)", (job, key, Jsonb(entry)))
    put(db, job, "rolling", s)


def impact(s, done):
    return dict(
        fromVolume=s["vol"] + 1,
        fromChapter=done + 1,
        through=len(s["accepted"].get("frame", {}).get("volumes", [])),
        locks=[
            k
            for k, v in s["accepted"].get("master", {}).get("levels", {}).items()
            if v == "锁定"
        ],
    )


def prompt_ledger(rows, signal, until):
    ranked = canon.rank(rows, signal, until)
    groups = {}
    for x in ranked:
        d = x["domain"]
        if (
            x["validity"] != "当前"
            and d not in ("伏笔", "债务", "生命", "规则")
            and not x.get("locked")
        ):
            continue
        groups.setdefault(d, []).append(
            [
                x["subject"],
                x.get("target", ""),
                x["state"],
                x["validity"],
                x["n"],
                x.get("pos"),
                x.get("scope", ""),
                x.get("change_reason", "")[:65],
                x.get("character_id",x.get("identity", "")),
                x.get("aliases", []),
                x.get("locked", False),
            ]
        )
    # Independently bound each domain so frequent events cannot crowd out the cast.
    out = {}
    for k, v in groups.items():
        limit = 180 if k in ("伏笔", "债务", "生命", "规则", "知情") else 40
        chosen = [row for i, row in enumerate(v) if i < limit or row[-1]]
        out[k] = dict(total=len(v), items=chosen, omitted=len(v) - len(chosen))
    return out


def plain(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def constraints(rows, data):
    tests = canon.inspect(rows, plain(data))
    return [
        dict(
            kind=x["kind"],
            subject=x["reference"]["subject"],
            chapter=x["reference"]["n"],
        )
        for x in tests
    ]


def volumes(s, p):
    vs = deepcopy(s["accepted"]["frame"]["volumes"])
    left = max(1, p["count"] - sum(x["chapters"] for x in vs))
    unknown = sum(not x["chapters"] for x in vs)
    for x in vs:
        if not x["chapters"]:
            x["chapters"] = max(
                1, round(x["words"] / 2300) if x["words"] else round(left / unknown)
            )
            left = max(0, left - x["chapters"])
            unknown -= 1
    return vs


def advance(s, phase):
    s.update(phase=phase, draft={}, waiting=False)
    for k in ("redo", "partial", "flags"):
        s.pop(k, None)


def cite(assessment, bodies):
    for x in assessment["differences"]:
        q = x["引文"]
        lines = canon.paragraphs(bodies.get(x["章序"], ""))

        def locate(quote):
            if len(quote) < 4:
                return []
            return [i for i, p in enumerate(lines, 1) for _ in re.finditer("(?=" + re.escape(quote) + ")", p)]

        hits = locate(q)
        if not hits and q[:1] + q[-1:] in ("“”", "「」", '""'):
            matches = locate(q[1:-1])
            if len(matches) == 1:
                x["引文"] = q[1:-1]
                hits = matches
        x["段号"] = hits[0] if len(hits) == 1 else None
        if not x["段号"] and x["处置"] not in ("延期", "取消", "保留", "待确认"):
            x["处置"] = "待确认"
    return assessment


class Runner:
    def __init__(self, db, job, book, p, done, progress, epoch):
        self.db, self.job, self.book, self.p, self.done = db, job, book, p, done
        self.progress, self.epoch = progress, epoch
        self.s = read(db, job) or initial()
        self.cut = p["n"] - 1
        self.key = p["key"]
        self.controls = p["controls"]
        self.rows = None

    def store(self, label):
        s = self.s
        put(self.db, self.job, "rolling", s)
        self.p["gate"] = s["phase"] if s["waiting"] else ""
        self.db.execute(
            "update fm_job set params=%s,total=%s where id=%s",
            (Jsonb(self.p), self.p["count"], self.job),
        )
        old = read(self.db, self.job, "state")
        put(
            self.db,
            self.job,
            "state",
            dict(
                phase=label,
                chapter=self.cut + max(1, self.done),
                written=old.get("written", 0),
            ),
        )
        self.progress(self.done)

    def body(self):
        return dict(
            self.db.execute(
                """select distinct on(n) n,data->>'text' from fm_leaf
            where lane=%s and n>%s and n<=%s order by n,rev desc""",
                (self.key, self.cut + self.s["first"], self.cut + self.done),
            ).fetchall()
        )

    def context(self, phase):
        import autowrite

        s = self.s
        a = s["accepted"]
        until = self.cut + self.done
        signal = (
            self.p["goal"] + " " + s["note"] + " " + plain(s.get("selection", {}))[:500]
        )
        if a.get("frame"):
            signal += " " + plain(a["frame"]["volumes"][s["vol"]])[:500]
        evidence = canon.report(
            self.db, self.book, self.cut, signal, self.key, until, items=self.rows
        )
        sections = dict(
            创作方向=self.p["goal"],
            已选创作方向=self.p.get("selectedIdea"),
            已确认的未来方向=[x for x in self.p.get("amendments",[])
                            if s["vol"]+(2 if phase=="options" else 1) in x["volumes"]
                            or (phase=="sync" and any(v>s["vol"]+1 for v in x["volumes"]))],
            转折约束="细纲中给出选中行动的动因、付出、失去的选项和对手回应。未写出的行动不算事实。",
            本次字数=self.p["remaining"],
            全本字数=self.p["words"],
            写作控制=self.controls,
            已完成章数=self.done,
            起写原文序号=self.cut + 1,
            本卷序号=s["vol"] + 1,
            已确认总纲=a.get("master"),
            已确认分卷=a.get("frame"),
            最新事实分类=prompt_ledger(self.rows, signal, until),
            原文核对=canon.packet(evidence, "memory", "PLAN"),
        )
        sections["事实列"] = (
            "对象、关联者、状态、时效、章、段、知情范围、作者依据、身份、别名、锁定。省略项不代表不存在。"
        )
        if phase in ("options", "detail", "sync", "assess"):
            sections["作者变更记录"] = self.db.execute(
                """select c.data->>'subject',r.action,r.reason,r.at_n,c.data->>'detail',r.correction->>'state'
                from fm_ruling r join fm_canon c on c.id=r.fact where c.book=%s and
                ((c.lane='' and c.n<=%s and r.at_n<=%s) or (c.lane=%s and c.n<=%s and r.at_n<=%s))
                order by r.seq desc limit 60""",
                (self.book, self.cut, self.cut, self.key, until, until),
            ).fetchall()
        if phase == "master":
            sections["原著衔接"] = autowrite.context(self.db, self.book, self.cut)
        if phase == "options" and a.get("detail"):
            sections["上一卷计划仅供对比"] = a["detail"]["完成条件"]
        if s.get("selection") and phase != "options":
            sections["作者选案与合并要求"] = s["selection"]
        if a.get("assess"):
            sections["上次完卷报告"] = a["assess"]
        if phase in ("assess", "sync"):
            sections["本卷计划"] = a.get("detail") or s.get("partial")
        if self.done:
            first = self.cut + s["first"]
            mem = self.db.execute(
                """select distinct on(n) n,left(data->>'memory',300),left(data->>'threads',200),
            right(data->>'text',500) from fm_leaf where lane=%s and n<=%s and n>=%s order by n,rev desc""",
                (self.key, until, max(1, first - 1)),
            ).fetchall()
            sections["逐章实际进展"] = [
                r[:3]
                if len(mem) <= 75
                else (r[0], (r[1] or "")[:100], (r[2] or "")[:70])
                for r in mem
            ]
            sections["正文衔接"] = [(r[0], r[3]) for r in mem[-4:]]
            if phase == "assess":
                bodies = self.body()
                cap = max(180, min(3500, 18000 // max(1, len(bodies))))
                sections["逐章正文证据"] = {
                    str(n): b
                    if len(b) <= cap
                    else b[: cap // 2] + "\n…\n" + b[-cap // 2 :]
                    for n, b in bodies.items()
                }
        sections["作者本次要求"] = s["note"]
        return sections

    def call(self, phase, packet, count=None):
        self.store("生成" + ("章节大纲" if phase == "outlines" else LABELS[phase]))
        self.db.commit()
        if self.epoch() != self.p["epoch"]:
            raise ValueError("设定变化，请恢复后重新校验")
        self.db.commit()
        from meter import at_step
        result = at_step(phase,models.chat,"PLAN", craft.ROLLING+craft.IDENTITY+POLICY+craft.STAGE[phase]+PROMPTS[phase], packet)
        if self.epoch() != self.p["epoch"]:
            raise ValueError("新设定已生效，旧规划不会覆盖，请恢复")
        return validate(phase, result, count)

    def generate(self):
        import jobs

        s = self.s
        phase = s["phase"]
        if s["waiting"]:
            raise jobs.Paused()
        if phase == "complete":
            return
        if self.rows is None:
            self.rows = canon.project(
                canon.rows(self.db, self.book, self.cut, self.key, self.cut + self.done)
            )
        data = self.context(phase)
        a = s["accepted"]
        if phase == "detail":
            v = volumes(s, self.p)[s["vol"]]
            n = v["chapters"]
            data["指定本卷"] = v
            data["本卷已写章数"] = self.done - s["first"]
            if "partial" not in s:
                s["partial"] = self.call("detail", data)
                previous = a.get("detail", {}).get("chapters", [])
                s["partial"]["chapters"] = deepcopy(previous[: self.done - s["first"]])
                self.store("拆分剧情阶段")
            d = s["partial"]
            if not d["blocked"]:
                while len(d["chapters"]) < n:
                    start = len(d["chapters"])
                    size = min(n - start, 10)
                    packet = {
                        **data,
                        "已拟卷大纲": {k: v for k, v in d.items() if k != "chapters"},
                        "上一组细纲": d["chapters"][-3:],
                        "卷内起止": [start + 1, start + size],
                        "请求数量": size,
                    }
                    chunk = self.call("outlines", packet, size)
                    d["chapters"].extend(chunk["chapters"])
                    self.store(f"细纲 {len(d['chapters'])}/{n}")
            s["draft"] = deepcopy(d)
            s.pop("partial")
            s["flags"] = constraints(self.rows, [d["卷大纲"], d["chapters"]])
            if (
                (self.controls["skipDetail"] or self.controls.get("review")=="key")
                and not s["flags"]
                and not d["blocked"]
                and (not s.get("selection") or self.controls.get("review")=="key")
                and not s.get("note") and self.done == s["first"]
            ):
                accept_detail(
                    self.db,
                    self.job,
                    s,
                    self.p,
                    d,
                    self.done,
                    "已授权自动确认无阻断的卷规划",
                )
                self.store("当前卷已确认")
                if s["phase"] == "sync":
                    return self.generate()
                return
        elif phase == "options":
            if s["vol"] + 1 >= len(a["frame"]["volumes"]):
                advance(s, "assess")
                return self.generate()
            single = s.get("redo")
            count = 1 if single is not None else 3
            data.update(请求数量=count, 不得重复=s.get("oldOptions", []))
            opts = self.call("options", data, count)["options"]
            if single is not None:
                refreshed = deepcopy(s["oldOptions"])
                refreshed[single] = opts[0]
                opts = refreshed
            distinct(opts)
            for x in opts:
                x["核验阻断"] = constraints(
                    self.rows, [x["梗概"], x["关键阶段"], x["卷末转折"]]
                )
            s["draft"] = dict(options=opts)
            s.pop("oldOptions", None)
        else:
            if phase == "sync":
                data["规划边界"] = (
                    "重点同步未来%d卷，并检查终局可达性。" % self.controls["horizon"]
                )
            d = self.call(phase, data)
            if phase == "assess":
                d = cite(d, self.body())
            if phase == "sync":
                d["changes"] = [
                    x
                    for x in d["changes"]
                    if s["vol"] + 1 < x["卷序"] <= len(a["frame"]["volumes"])
                ]
            s["draft"] = d
            if (phase=="sync" and self.controls.get("review")=="key" and
                    not d["重大变更"] and not d["changes"] and not s.get("note")
                    and not s.get("editedDetail")):
                a["sync"]=d
                record(self.db,self.job,s,"预授权确认","未来卷无调整，也无重大变更",self.done)
                advance(s,"writing")
                self.store("已核对未来方向")
                return
            # Only the first, unedited proposals may pass these gates automatically.
            if (self.controls.get("review")=="key" and phase in ("master","frame")
                    and not self.done and phase not in a and not s.get("note")
                    and not s.get("returnGate")):
                s["flags"]=constraints(self.rows,[d.get("sections",d.get("volumes"))])
                if not s["flags"]:
                    if phase=="master":
                        a["master"]=d
                        self.db.execute("update fm_lane set name=%s where id=%s",
                            (d["title"][:46]+" · "+self.p["key"][:8],self.p["key"]))
                    elif all(v["chapters"]>0 for v in d["volumes"]):
                        count=sum(v["chapters"] for v in d["volumes"])
                        if 500<=self.p["remaining"]/count<=5500:
                            a["frame"]=d
                            self.p["count"]=count
                    if phase in a:
                        record(self.db,self.job,s,"预授权确认","关键节点审阅，初稿未发现设定冲突",self.done)
                        advance(s,"frame" if phase=="master" else "detail")
                        self.store("已采用初稿，准备"+LABELS[s["phase"]])
                        return self.generate()
        s["waiting"] = True
        record(self.db, self.job, s, "生成草案", s["note"] or LABELS[phase], self.done)
        self.store("待确认 · " + LABELS[phase])
        raise jobs.Paused()

    def propose_revision(self):
        import autowrite, jobs, roster

        s = self.s
        last = self.cut + self.done
        before = novel.leaf(self.db, self.key, last)
        if before["rev"] != s["expected"]:
            raise ValueError("原稿已改变，请重新检查版本")
        old = canon.project(
            canon.rows(self.db, self.book, self.cut, self.key, last - 1)
        )
        outline = s["accepted"]["detail"]["chapters"][self.done - 1 - s["first"]]
        pov = outline.get("pov", "")
        skill = autowrite.guidance(self.db)
        roster.CHAPTER.set(last)
        report = canon.report(
            self.db, self.book, self.cut, plain(outline), self.key, last - 1, items=old
        )

        def consult(role, stage):
            info = dict(
                作者要求=s["note"],
                总纲=s["accepted"]["master"],
                plan=outline,
                draft=dict(
                    text=s.get("candidate") or before["text"],
                    title=before.get("title", ""),
                ),
                剧情核对=canon.packet(
                    report, roster.SETTINGS.get().get("memory_mode", "auto"), role, pov
                ),
            )
            if role == "REVISE":
                info = canon.redact(info, old, pov)
            self.db.commit()
            out = autowrite.check(
                stage, models.chat(role, craft.ROLLING+autowrite.instructions(stage,skill),info)
            )
            if self.epoch() != self.p["epoch"]:
                raise ValueError("设定更新，请恢复复核")
            return out

        if not s.get("candidate"):
            self.store("按作者要求修订")
            s["candidate"] = consult("REVISE", "repair")["text"]
        self.store("复核修订稿")
        verdict = consult("CHIEF", "chief")
        flags = canon.inspect(old, s["candidate"], verdict.get("changes", []))
        candidate = s.pop("candidate")
        advance(s, "chapter")
        s["proposal"] = dict(text=candidate, result=verdict, flags=flags)
        s["waiting"] = True
        record(self.db, self.job, s, "修订候选", s["note"], self.done)
        self.store("待确认 · 本章修订")
        raise jobs.Paused()

    def prepare(self, changed):
        import jobs

        s = self.s
        if changed and s["phase"] != "master":
            if s["phase"] in ("writing", "sync"):
                advance(s, "detail")
            s.pop("partial", None)
            s["note"] += " 作者设定或原文已更新，核对受影响的未写章节，保留已完成正文。"
        if s["phase"] == "revision":
            self.propose_revision()
        if s["phase"] == "complete":
            return False
        if (
            s["phase"] == "writing"
            and self.controls["each"]
            and self.done > s.get("reviewed", 0)
        ):
            self.saved(self.done)
        if s["phase"] == "writing" and self.done >= s["first"] + len(
            s["accepted"]["detail"]["chapters"]
        ):
            advance(s, "assess")
        if s["phase"] != "writing":
            self.generate()
        if s["phase"] != "writing":
            raise jobs.Paused()
        return True

    def saved(self, done):
        import jobs

        self.done = done
        self.rows = None
        s = self.s
        if self.controls["each"]:
            advance(s, "chapter")
            s["waiting"] = True
            record(self.db, self.job, s, "章节存稿", "等待作者审阅", done)
            self.store("待确认 · 章节审阅")
            raise jobs.Paused()
        if done >= s["first"] + len(s["accepted"]["detail"]["chapters"]):
            advance(s, "assess")
            self.generate()


def accept_detail(db, job, s, p, d, done, why):
    s["accepted"]["detail"] = d
    record(db, job, s, "确认卷纲", why, done)
    advance(
        s,
        "sync"
        if s.get("selection")
        or s.get("editedDetail")
        or s["vol"] + 1 < len(s["accepted"]["frame"]["volumes"])
        else "writing",
    )


def summary(db, job):
    s = read(db, job)
    if not s:
        return {}
    return dict(
        phase=s["phase"],
        label=LABELS[s["phase"]],
        seq=s["seq"],
        waiting=s["waiting"],
        volume=s["vol"] + 1,
    )


def lookup(db, book, job, lock=False):
    row = db.execute(
        """select params,status,done from fm_job where id=%s and book=%s and kind='create' and params->>'flow'='rolling'"""
        + (" for update" if lock else ""),
        (job, book),
    ).fetchone()
    if not row:
        raise ValueError("找不到滚动规划")
    return row


def view(db, book, q):
    p, status, done = lookup(db, book, q.job)
    s = read(db, q.job) or initial()
    versions = db.execute(
        """select data->>'seq',data->>'action',data->>'phase',data->>'at',data->>'reason',data->>'volume',data->>'by'
     from fm_step where job=%s and n=0 and stage like 'revision-%%' order by stage desc limit 25 offset %s""",
        (q.job, q.offset),
    ).fetchall()
    out = dict(
        state=s,
        history=versions,
        impact=impact(s, done),
        controls=p["controls"],
        status=status,
        done=done,
    )
    version = (q.fact or {}).get("version", q.index)
    if type(version) is not int or version < 0 or version > s["seq"]:
        raise ValueError("版本号无效")
    if version:
        out["version"] = read(db, q.job, "revision-%06d" % version)
    if s["phase"] == "chapter" and done:
        out["chapter"] = novel.leaf(db, p["key"], p["n"] + done - 1)
    return out


def action(db, book, q):
    import jobs

    job = q.job
    db.execute("select pg_advisory_xact_lock(hashtext(%s))", (book,))
    p, status, done = lookup(db, book, job, True)
    s = read(db, job)
    doc = q.fact or {}
    if (
        status != "paused"
        or not s.get("waiting")
        or type(doc.get("seq")) is not int
        or doc["seq"] != s["seq"]
    ):
        raise ValueError("页面版本已变化，请刷新规划")
    phase = s["phase"]
    op = doc.get("action", "confirm")
    note = novel.clean(doc.get("note", ""), 1500, True)
    a = s["accepted"]
    why = note or ("确认" + LABELS[phase])
    old = s["draft"]
    raw = doc.get("draft", old)

    def archive(label):
        s["draft"] = raw
        record(db, job, s, label, why, done)

    if op == "revise" and phase == "chapter":
        candidate = novel.clean(doc.get("text", ""), 20000, True)
        if not candidate and not note:
            raise ValueError("请修改正文或填写修订要求")
        s["expected"] = novel.leaf(db, p["key"], p["n"] + done - 1)["rev"]
        s["candidate"] = candidate
        s.pop("proposal", None)
        advance(s, "revision")
        record(db, job, s, "请求修订", note or "手工修改", done)
    if op == "discard" and phase == "chapter" and s.get("proposal"):
        s.pop("proposal")
        record(db, job, s, "放弃候选", "保留原稿", done)
        return dict(status="paused", seq=s["seq"])
    if op in ("edit", "restore"):
        target = doc.get("target")
        if target not in ("master", "frame", "detail"):
            raise ValueError("请选择规划层级")
        if target not in a:
            raise ValueError("没有对应的正式版本")
        if op == "restore":
            v = doc.get("version")
            if type(v) is not int or not 1 <= v <= s["seq"]:
                raise ValueError("无此版本")
            prior = read(db, job, "revision-%06d" % v)
            raw = prior.get("accepted", {}).get(target)
            if not raw or (target == "detail" and prior["volume"] != s["vol"] + 1):
                raise ValueError("该版本没有本卷对应规划")
            why = "从版本 %s 恢复为草案 " % v + note
        else:
            raw = a[target]
        if target == "detail" and phase in ("options", "assess", "chapter"):
            raise ValueError("已完成的卷请保留原规划")
        if phase in ("options", "assess", "chapter", "next"):
            s["returnGate"] = phase
        advance(s, target)
        s.update(waiting=True, draft=deepcopy(raw))
        record(db, job, s, "恢复草案" if op == "restore" else "修改草案", why, done)
        p["gate"] = target
        db.execute("update fm_job set params=%s where id=%s", (Jsonb(p), job))
        return dict(status="paused", seq=s["seq"])
    if op == "revise" and phase == "chapter":
        pass
    elif op == "regenerate":
        if phase in ("chapter", "complete", "next"):
            raise ValueError("当前阶段不能重新规划")
        advance(s, phase)
        if phase == "options":
            s["oldOptions"] = old["options"]
            if "index" in doc:
                i = doc["index"]
                if type(i) is not int or not 0 <= i < len(old["options"]):
                    raise ValueError("方案序号不正确")
                s["redo"] = i
        record(db, job, s, "重新构思", note or "保留旧版本", done)
    elif op == "confirm":
        if phase == "master":
            raw = validate(phase, raw)
            before = a.get("master", old)
            changed = [
                k
                for k in MASTER
                if before["levels"][k] == "锁定"
                and (
                    before["sections"][k] != raw["sections"][k]
                    or raw["levels"][k] != "锁定"
                )
            ]
            if changed and (doc.get("confirmImpact") is not True or not note):
                raise ValueError("涉及锁定项，请查看影响范围并填写变更原因")
            a["master"] = raw
            archive("确认总纲")
            db.execute(
                "update fm_lane set name=%s where id=%s",
                (raw["title"][:46] + " · " + p["key"][:8], p["key"]),
            )
            advance(s, "frame")
            if "frame" in a:
                s.update(waiting=True, draft=deepcopy(a["frame"]))
                record(db, job, s, "复核分卷", why, done)
        elif phase == "frame":
            raw = validate(phase, raw)
            i = s["vol"]
            if i >= len(raw["volumes"]):
                raise ValueError("不能删除已写卷")
            if a.get("frame") and raw["volumes"][:i] != a["frame"]["volumes"][:i]:
                raise ValueError("已写完的卷不可重排")
            if s.get("returnGate") in ("options", "next") and i + 1 >= len(
                raw["volumes"]
            ):
                raise ValueError("请保留下卷，或在完卷前调整结局")
            if s.get("returnGate") and raw["volumes"][i] != a["frame"]["volumes"][i]:
                raise ValueError("请保留已经完成或待审的当前卷")
            if (
                not s.get("returnGate")
                and raw["volumes"][i]["chapters"] <= done - s["first"]
            ):
                raise ValueError("当前卷需给出预计章数并保留已写章节")
            a["frame"] = raw
            count = sum(v["chapters"] for v in volumes(s, p))
            if not 500 <= p["remaining"] / count <= 5500:
                raise ValueError("请调整分卷，使每章平均在 500 至 5500 字之间")
            p["count"] = count
            archive("确认分卷")
            gate = s.pop("returnGate", None)
            advance(
                s,
                "options"
                if gate == "next"
                else gate
                if gate in ("options", "assess")
                else "detail",
            )
            if gate == "chapter":
                advance(s, "chapter")
                s["waiting"] = True
        elif phase == "detail":
            n = volumes(s, p)[s["vol"]]["chapters"]
            if old.get("blocked"):
                raise ValueError("有未解冲突，请给出依据并重新规划")
            raw = validate(phase, raw, n)
            if raw["blocked"]:
                raise ValueError("规划存在待解决事项")
            if (
                raw["chapters"][: done - s["first"]]
                != old["chapters"][: done - s["first"]]
            ):
                raise ValueError("已经存稿的细纲不允许回写，请只修改后续章节")
            cut = p["n"] - 1
            prior = canon.project(canon.rows(db, book, cut, p["key"], cut + done))
            if constraints(
                prior, [raw["卷大纲"], raw["chapters"][done - s["first"] :]]
            ):
                raise ValueError("规划与当前事实冲突，请修改后再确认")
            s["editedDetail"] = raw != old
            s["draft"] = raw
            accept_detail(db, job, s, p, raw, done, why)
        elif phase == "sync":
            raw = validate(phase, raw)
            if old["重大变更"] and (doc.get("confirmImpact") is not True or not note):
                raise ValueError("请核对重大变更并说明理由")
            vs = a["frame"]["volumes"]
            for x in raw["changes"]:
                i = x["卷序"] - 1
                if not s["vol"] < i < len(vs):
                    raise ValueError("只可同步未写卷")
                vs[i]["arc"] = text(x["建议"])
            a["sync"] = raw
            archive("确认未来方向")
            advance(s, "writing")
        elif phase == "assess":
            raw = validate(phase, raw)
            a["assess"] = cite(raw, Runner(db, job, book, p, done, None, None).body())
            archive("确认完卷")
            if s["vol"] + 1 == len(a["frame"]["volumes"]):
                advance(s, "complete")
            elif p["controls"]["manualNext"]:
                advance(s, "next")
                s["waiting"] = True
                record(db, job, s, "完卷留停", why, done)
            else:
                advance(s, "options")
        elif phase == "next":
            archive("启动下卷构思")
            advance(s, "options")
        elif phase == "options":
            raw = validate(phase, raw, 3)
            picks = doc.get("picks", {})
            if not isinstance(picks, dict) or not all(
                type(picks.get(k)) is int and 0 <= picks[k] < 3
                for k in ("主线", "人物", "卷末")
            ):
                raise ValueError("请选择主线、人物和卷末方案")
            chosen = raw["options"][picks["主线"]].copy()
            for field, source in (("人物弧线", "人物"), ("卷末转折", "卷末")):
                chosen[field] = raw["options"][picks[source]][field]
            cut = p["n"] - 1
            facts = canon.project(canon.rows(db, book, cut, p["key"], cut + done))
            if constraints(
                facts,
                [
                    chosen["梗概"],
                    chosen["人物弧线"],
                    chosen["关键阶段"],
                    chosen["卷末转折"],
                ],
            ):
                raise ValueError("方案与有效事实冲突，请重新构思或修正后再选择")
            s["selection"] = dict(方案=chosen, 来源=picks, 约束=note)
            archive("合并选案" if len(set(picks.values())) > 1 else "选择下卷")
            s["vol"] += 1
            s["first"] = done
            v = a["frame"]["volumes"][s["vol"]]
            v.update(
                name=chosen["卷名"],
                arc=chosen["目标"],
                核心冲突=chosen["冲突"],
                卷末钩子=chosen["卷末转折"],
            )
            a.pop("detail", None)
            advance(s, "detail")
        elif phase == "chapter":
            if s.get("proposal"):
                import autowrite

                proposal = s["proposal"]
                chief = proposal["result"]
                if not chief["ok"] or proposal["flags"]:
                    raise ValueError("修订未通过，请继续修改或保留原稿")
                pos = p["n"] + done - 1
                leaf = novel.leaf(db, p["key"], pos)
                if leaf.pop("rev") != s["expected"]:
                    raise ValueError("原稿已更新")
                lines = proposal["text"]
                current_epoch = db.execute(
                    "select (select coalesce(max(seq),0) from fm_identity_log where (manual or data->>'op'='review') and book=%s and lane in ('',%s)) + coalesce(max(r.seq),0) from fm_ruling r join fm_canon c on c.id=r.fact where c.book=%s and c.lane in ('',%s)",
                    (book,p["key"],book,p["key"]),
                ).fetchone()[0]
                if (
                    p["epoch"] != current_epoch
                    or list(autowrite.sources(db, book, p["n"] - 1)) != p["source"]
                ):
                    raise ValueError("依据已变更，请重新审阅候选")
                stat = read(db, job, "state")
                stat["written"] += autowrite.size(lines) - autowrite.size(leaf["text"])
                put(db, job, "state", stat)
                leaf.update(
                    text=lines,
                    memory=chief["memory"],
                    threads=chief["threads"],
                    reviews={"CHIEF": chief["text"]},
                )
                rev = novel.save(db, p["key"], pos, s["expected"], leaf)["rev"]
                canon.ingest(
                    db,
                    book,
                    p["key"],
                    pos,
                    rev,
                    lines,
                    [("draft", chief.get("changes", []))],
                )
                p.setdefault("revisions", {})[str(pos)] = rev
                s.pop("proposal")
            s["reviewed"] = done
            archive("确认已阅")
            advance(s, "writing")
        else:
            raise ValueError("未知阶段")
    else:
        raise ValueError("未知操作")
    s["note"] = note
    p["gate"] = s["phase"] if s["waiting"] else ""
    put(db, job, "rolling", s)
    db.execute(
        "update fm_job set params=%s,total=%s where id=%s", (Jsonb(p), p["count"], job)
    )
    if s["waiting"]:
        return dict(status="paused", seq=s["seq"])
    return jobs.control(db, book, job, "resume")
