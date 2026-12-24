"""Local, evidence-linked reading. Heuristic labels stay separate from approved facts."""

import re
from collections import Counter, defaultdict
from psycopg.types.json import Jsonb

import reading
import lore

SCENES = {
    "交锋": "拳|踢|剑|刀|砸|闪身|挡住|格挡|扑向|厮杀",
    "惊悚": "阴森|血腥|诡异|恐惧|恐怖|黑暗|鬼|毛骨悚然|尸体",
    "登场": "名叫|名为|自称|初见|来者|只见一|陌生人",
    "日常": "饭|吃|喝|买|洗|碗|衣服|茶|闲聊",
    "对手": "威胁|算计|阴谋|冷笑|讥讽|敌人|狞笑",
    "爆发": "轰然|终于|爆发|震撼|目瞪口呆|震惊|一击",
    "突破": "境界|晋升|升级|突破|进阶|练成|大成",
    "转折": "却不料|谁知|竟然|没想到|反而|然而|忽然|原来",
    "回收": "这才明白|早有|当初|恍然|原来如此|谜底|果然",
    "内心": "心想|念头|意识到|想起|心里|暗道|忐忑",
    "对白": "“|「|『|说道|问道|低声",
    "幽默": "忍俊不禁|哭笑不得|吐槽|笑出声|无语|荒唐",
    "压抑": "无力|受辱|无助|绝望|压制|不得不",
    "反馈": "愣住|倒吸|哗然|惊呼|脸色大变|震惊",
}
MOTIFS = {
    "因果": "因为|因此|所以|导致|结果|为了|只因|于是|以致",
    "设定": "规矩|规则|必须|禁止|不可|禁忌|传说|据说|据传",
    "战力": "战力|等级|品阶|境界|突破|级别|实力|第[一二三四五六七八九十百0-9]+层",
    "物品": "交给|获得|拿到|消耗|用完|收回|捡起|丢失|归还|耗尽|送给",
    "知情": "知道|不知|听说|瞒着|得知|秘密|察觉|揭开",
    "线索": "仿佛|似乎|怀疑|隐约|奇怪|线索|异常|莫非|谜团",
}
MARKS = {k: re.compile(v) for k, v in (SCENES | MOTIFS).items()}
ISSUES = [
    (
        "解释代替动作",
        "感到十分|他很愤怒|心中充满|内心无比|这意味着|这说明",
        "删掉判断，用手上动作或对方的反应传达。",
    ),
    ("套用比喻", "宛如|仿佛是|犹如|如同|一股莫名|难以言喻", "换成视角人物熟悉的具体事物。"),
    ("动机跳跃", "毫无缘由|想也没想|不知为何|毫无理由|突然决定", "在决定前露出顾虑、损失或诱因。"),
    ("配角同声", "众人纷纷|全场震惊|所有人都|无不赞叹", "给其中一人不同的利益或反应。"),
    ("对手让步过快", "束手就擒|任由|乖乖交出|毫无防备|轻易地|毫不费力", "补一次合理的反制和主角付出的代价。"),
    (
        "机械并列",
        r"(?:不是.{1,24}而是|一边.{1,16}一边|既.{1,20}又).{0,50}(?:不是|一边|既)",
        "只保留改变局面的一项，打破句长。",
    ),
]


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fm_lens(
        chapter bigint PRIMARY KEY REFERENCES fm_chapter ON DELETE CASCADE, data jsonb NOT NULL)""")


def pending(db, book):
    return db.execute(
        """SELECT c.id FROM fm_chapter c LEFT JOIN fm_lens l ON c.id=l.chapter
        WHERE c.book=%s AND c.origin AND l.chapter IS NULL ORDER BY c.n""",
        (book,),
    ).fetchall()


def analyze(rows):
    counts = Counter()
    evidence = {}
    turns = []
    words = Counter()
    starts = Counter()
    pov = Counter()
    for pos, s in rows:
        words.update(re.findall(r"[\u4e00-\u9fff]{2,6}(?=了|的|地|着|，|。)", s))
        starts[s[:3]] += 1
        pov.update(re.findall(r"我|他|她", s))
        for k, pattern in MARKS.items():
            matches = list(pattern.finditer(s))
            if not matches:
                continue
            counts[k] += len(matches)
            i = max(0, matches[0].start() - 32)
            sample = dict(pos=pos, quote=s[i : i + 118], strength=len(matches))
            if k not in evidence or evidence[k]["strength"] < len(matches):
                evidence[k] = sample
            if k == "因果" and len(turns) < 3:
                turns.append(sample)
    if rows:
        for k, (pos, t) in [("开篇", rows[0]), ("章末", rows[-1])]:
            evidence[k] = dict(pos=pos, quote=t[:110] if k == "开篇" else t[-110:], strength=1)
        ending = rows[-1][1]
    else:
        ending = ""
    return dict(
        counts=counts,
        examples=evidence,
        causes=turns,
        words=words.most_common(12),
        leads=starts.most_common(6),
        pov=pov,
        rhythm=reading.cadence([t for _, t in rows]),
        ending="设问"
        if re.search("[?？]", ending)
        else "留白"
        if "…" in ending
        else "突变"
        if MARKS["转折"].search(ending)
        else "陈述",
    )


def run(db, book, progress):
    for i, (cid,) in enumerate(pending(db, book), 1):
        rows = db.execute("SELECT pos,body FROM fm_para WHERE chapter=%s ORDER BY pos", (cid,)).fetchall()
        db.execute("INSERT INTO fm_lens VALUES(%s,%s) ON CONFLICT DO NOTHING", (cid, Jsonb(analyze(rows))))
        if i % 8 == 0:
            progress(i)
    db.commit()


def study(db, book, req):
    rows = db.execute(
        """SELECT c.n,l.data,o.title,o.data->'anchors',r.data->>'summary'
       FROM fm_chapter c JOIN fm_lens l ON l.chapter=c.id LEFT JOIN fm_outline o ON o.chapter=c.id
       LEFT JOIN fm_close_read r ON r.chapter=c.id WHERE c.book=%s AND c.origin AND c.n BETWEEN %s AND %s
       ORDER BY c.n""",
        (book, req.start, req.end or 2147483647),
    ).fetchall()
    focus = req.query or "交锋"
    query = req.text.strip()[:80]
    samples = []
    causes = []
    arcs = []
    hints = defaultdict(list)
    phases = []
    for i in range(3):
        block = rows[len(rows) * i // 3 : len(rows) * (i + 1) // 3]
        if not block:
            continue
        counters = {k: Counter() for k in ("rhythm", "counts", "pov", "words", "leads", "endings")}
        for n, d, *_ in block:
            for k in ("rhythm", "counts", "pov"):
                counters[k].update(d[k])
            for k in ("words", "leads"):
                counters[k].update(dict(d[k]))
            counters["endings"][d["ending"]] += 1
        phases.append(
            dict(
                first=block[0][0],
                last=block[-1][0],
                style=reading.profile(counters.pop("rhythm")),
                **{k: v.most_common(8) for k, v in counters.items()},
            )
        )
    for i in range(0, len(rows), 20):
        chunk = rows[i : i + 20]
        tags = Counter(t for row in chunk for t in row[3] or [])
        peak = max(
            chunk,
            key=lambda row: sum(row[1]["counts"].get(k, 0) for k in ("转折", "交锋", "突破", "爆发", "反馈")),
        )
        arcs.append(
            dict(
                start=chunk[0][0],
                end=chunk[-1][0],
                peak=peak[0],
                title=peak[2],
                tags=list(dict(tags.most_common(6))),
                hint=(
                    peak[4]
                    or peak[1]["examples"].get("转折", peak[1]["examples"].get("章末", {})).get("quote", "")
                )[:120],
            )
        )
    for n, d, title, tags, _ in rows:
        x = d["examples"].get(focus)
        if x and (not query or query in x["quote"] or query in (title or "")):
            samples.append(dict(n=n, title=title, **x))
        for y in d["causes"]:
            if not query or query in y["quote"]:
                causes.append(dict(n=n, **y))
        if "线索" in d["examples"]:
            z = d["examples"]["线索"]
            for t in tags or []:
                if t in z["quote"] and (not query or query in z["quote"]):
                    hints[t].append(dict(n=n, **z))
    state = lore.state(db, book, until=req.end or 2147483647, origin=True)
    people = []
    for name, x in state["people"].items():
        hs = [z for z in x["history"] if z["chapter"] >= req.start]
        if hs and (not query or query in name):
            people.append(dict(name=name, first=hs[0]["chapter"], last=hs[-1]["chapter"], events=hs[-6:]))
    samples.sort(key=lambda s: -s["strength"])
    return dict(
        done=len(rows),
        scenes=list(SCENES) + ["开篇", "章末"] + list(MOTIFS),
        count=len(samples),
        samples=samples[req.offset : req.offset + req.limit],
        arcs=arcs,
        phases=phases,
        people=people[:40],
        cause_count=len(causes),
        causes=causes[req.offset : req.offset + req.limit],
        inferences=[
            dict(term=k, confidence="多处重复" if len(v) > 3 else "待核实", evidence=v[:3])
            for k, v in sorted(hints.items(), key=lambda x: -len(x[1]))
            if len(v) >= 2
        ][:15],
    )


def craft(db, book, cut, goal):
    """Statistics only. Never include names, raw prose or examples from a later chapter."""
    focus = [k for k, p in MARKS.items() if k in SCENES and (k in goal or p.search(goal))][:3]
    counts = Counter()
    endings = Counter()
    order = Counter()
    pov = Counter()
    cadence = Counter()
    rows = db.execute(
        """SELECT l.data FROM fm_lens l JOIN fm_chapter c ON l.chapter=c.id
         WHERE book=%s AND origin AND n<=%s ORDER BY n DESC""",
        (book, cut),
    )
    taken = 0
    for (data,) in rows:
        if focus and not any(k in data["counts"] for k in focus):
            continue
        counts.update(data["counts"])
        endings[data["ending"]] += 1
        pov.update(data["pov"])
        cadence.update(data["rhythm"])
        flow = [
            k for k, x in sorted(data["examples"].items(), key=lambda pair: pair[1]["pos"]) if k in SCENES
        ][:5]
        if flow:
            order["→".join(flow)] += 1
        taken += 1
        if taken >= 32:
            break
    if not taken and focus:
        return craft(db, book, cut, "")
    return dict(
        focus=focus,
        samples=taken,
        profile=reading.profile(cadence) if taken else {},
        perspective=pov,
        structure=order.most_common(4),
        scene=counts.most_common(6),
        ending=endings,
    )


def audit(text):
    lines = [t.strip() for t in text.splitlines() if t.strip()]
    flags = []

    def add(i, k, tip):
        flags.append(dict(index=i, label=k, tip=tip, excerpt=lines[i][:90]))

    for i, t in enumerate(lines):
        for k, r, tip in ISSUES:
            if re.search(r, t):
                add(i, k, tip)
        if i >= 3:
            lengths = [len(l) for l in lines[i - 3 : i + 1]]
            if min(lengths) > 15 and max(lengths) - min(lengths) < 6:
                add(i, "四段长度相近", "用一句短促回答或延长关键动作。")
        if t in lines[:i] and len(t) > 12:
            add(i, "整段复用", "核对是否应删去这一段。")
    if lines and re.search("从此|他终于明白|真正的意义|这就是|新的篇章", lines[-1]):
        add(len(lines) - 1, "收尾升华", "让最后一个动作、物件或疑问收住场面。")
    if len(lines) >= 7:
        if not re.search("手指|衣|鞋|脚|筷|汗|袖|端起|杯|鼻|指节|咬|拧|抹|擦|呼吸|气味", text):
            add(0, "生活细节偏少", "用人物与具体物件的互动交代处境。")
        if len(re.findall("震惊|惊呆|骇然|倒吸", text)) >= 3:
            add(0, "反馈方式重复", "让第二次胜利引发新代价。")
        if len(re.findall(r"“[^”]+”", text)) >= 5 and len(set(re.findall(r"“(.{2})", text))) <= 2:
            add(0, "对白起句雷同", "给不同人物独有的语气、词汇和回避方式。")
    return flags[:40]
