"""Model-independent time-of-use rules, usage accounting and cache-friendly context."""

import re
from datetime import date, datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from cn_calendar import holidays

BEIJING = timezone(timedelta(hours=8))
CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
PRESET = {
    "mode": "peak",
    "days": [1, 2, 3, 4, 5],
    "windows": [["09:00", "12:00"], ["14:00", "18:00"]],
    "quiet": [],
    "busy": [],
    "notify": True,
}
FLAT = {"mode": "flat", "days": [], "windows": [], "quiet": [], "busy": [], "notify": False}


def get(db, name, default):
    row = db.execute("select value from fm_system where name=%s", (name,)).fetchone()
    return row[0] if row else default


def put(db, name, data):
    db.execute(
        "insert into fm_system(name,value) values(%s,%s) on conflict(name) do update set value=excluded.value",
        (name, Jsonb(data)),
    )


def setting(db):
    return get(db, "studio_defaults", {})


def cached(usage, inputs):
    if type(inputs) != int or inputs < 0:
        return None
    for n in ("prompt_cache_hit_tokens", "cached_input_tokens", "cache_read_input_tokens", "cached_tokens"):
        v = usage.get(n)
        if type(v) == int and 0 <= v <= inputs:
            return v
    for n in ("input_tokens_details", "prompt_tokens_details"):
        v = usage.get(n) or {}
        if (
            isinstance(v, dict)
            and type(v.get("cached_tokens")) == int
            and 0 <= v["cached_tokens"] <= inputs
        ):
            return v["cached_tokens"]
    v = usage.get("prompt_cache_miss_tokens")
    if type(v) == int and 0 <= v <= inputs:
        return inputs - v
    return None


# Preserve every value, list order and message role. Put the most reusable data first.
FIXED = (
    "合同",
    "写作要求",
    "书籍设定",
    "书目",
    "rules",
    "bible",
    "world",
    "author",
    "source",
    "style",
    "分卷",
    "outline",
    "original",
    "场景技法",
    "前文逐章摘录",
    "衔接原文",
    "甲乙原文",
    "资料",
    "素材",
    "原文",
    "passage",
    "paragraphs",
    "chapter_text",
    "context",
    "facts",
    "branch",
    "memory",
    "history",
    "persistent",
    "prior",
    "open_threads",
    "known",
    "text",
    "draft",
)
TAIL = (
    "n",
    "chapter",
    "index",
    "goal",
    "target",
    "任务",
    "目标",
    "本章任务",
    "核查目标",
    "query",
    "instruction",
    "review",
    "changes",
)


def stable(data):
    if not isinstance(data, dict):
        return data
    return {
        k: data[k]
        for k in (*FIXED, *[k for k in data if k not in FIXED and k not in TAIL], *TAIL)
        if k in data
    }


def normalize(doc):
    if not isinstance(doc, dict) or doc.get("mode") not in ("flat", "peak", "valley"):
        raise ValueError("请选择计费时段类型")
    if type(doc.get("notify", False)) != bool:
        raise ValueError("提醒开关无效")
    mode = doc["mode"]
    if mode == "flat":
        return dict(FLAT)
    days = doc.get("days")
    windows = doc.get("windows")
    if not isinstance(days, list) or not days or any(type(i) != int or i < 1 or i > 7 for i in days):
        raise ValueError("请至少选择一个星期")
    if not isinstance(windows, list) or not 1 <= len(windows) <= 12:
        raise ValueError("请填写 1 至 12 个时间段")
    for w in windows:
        if (
            not isinstance(w, list)
            or len(w) != 2
            or any(not isinstance(t, str) or not CLOCK.fullmatch(t) for t in w)
            or w[0] == w[1]
        ):
            raise ValueError("起止时间须为不同的时分，支持跨午夜")

    def dates(k):
        rows = doc.get(k, [])
        if not isinstance(rows, list) or len(rows) > 730:
            raise ValueError("请检查例外日期")
        try:
            return sorted({date.fromisoformat(x).isoformat() for x in rows})
        except (TypeError, ValueError):
            raise ValueError("日期请用 YYYY-MM-DD") from None

    quiet, busy = dates("quiet"), dates("busy")
    if set(quiet) & set(busy):
        raise ValueError("同一日期不能同时设为高峰和低谷")
    return dict(
        mode=mode,
        days=sorted(set(days)),
        windows=windows,
        quiet=quiet,
        busy=busy,
        notify=doc.get("notify", False),
    )


def band(rule, now=None):
    if rule["mode"] == "flat":
        return "平时"
    now = (now or datetime.now(BEIJING)).astimezone(BEIJING)
    d = now.date().isoformat()
    if d in rule["quiet"]:
        return "低谷"
    if d in rule["busy"]:
        return "高峰"
    if now.date() in holidays(now.year):
        return "低谷"
    today = now.isoweekday() in rule["days"]
    prev = (now - timedelta(days=1)).isoweekday() in rule["days"]
    t = now.strftime("%H:%M")
    active = any(
        (today and s <= t < e) if s < e else ((today and t >= s) or (prev and t < e))
        for s, e in rule["windows"]
    )
    return "高峰" if active == (rule["mode"] == "peak") else "低谷"


def deep_models():
    import roster

    b = roster.bundle()
    cat = b.get("catalog", {})
    out = {}
    for name, meta in cat.items():
        vendor = name.partition("/")[0]
        mid = b.get("routes", {}).get(name, {}).get("model") or name.partition("/")[2]
        if "deepseek" in mid.lower():
            out[name] = dict(name=meta.get("display") or vendor, model=mid)
    return out


def tariff(db, name):
    rule = get(db, "tariff." + name, FLAT)
    # Older clients could save notify=true even for an unmetered schedule.
    return rule if rule.get("mode") in ("peak", "valley") else dict(FLAT)


def page(db, book):
    schedules = []
    for alias, m in deep_models().items():
        rule = tariff(db, alias)
        today = datetime.now(BEIJING).date()
        holiday = holidays(today.year).get(today, "")
        schedules.append(dict(**m, alias=alias, rule=rule, band=band(rule), holiday=holiday))
    stats = [
        dict(
            model=m,
            requests=n,
            observed=o,
            tokens=int(t),
            hits=int(h),
            ratio=round(100 * h / t, 2) if t else None,
        )
        for m, n, o, t, h in db.execute(
            """
      select model,count(*),count(cache_hits),coalesce(sum(input_tokens) filter(where cache_hits is not null),0),
      coalesce(sum(cache_hits),0) from fm_calls where book=%s and started>now()-interval '7 days' group by model order by count(*) desc""",
            (book,),
        )
    ]
    last = db.execute(
        "select model,tariff_band,to_char(started at time zone 'Asia/Shanghai','MM-DD HH24:MI') from fm_calls where book=%s and notice order by id desc limit 1",
        (book,),
    ).fetchone()
    return dict(
        items=schedules,
        stats=stats,
        last=" · ".join(last) if last else "",
        preset=PRESET,
        clock=datetime.now(BEIJING).strftime("%m-%d %H:%M"),
    )


def update(db, doc):
    if (
        not isinstance(doc, dict)
        or not isinstance(doc.get("alias"), str)
        or doc["alias"] not in deep_models()
    ):
        raise ValueError("请选择可用的 DeepSeek 通道")
    rule = normalize(doc.get("rule"))
    put(db, "tariff." + doc["alias"], rule)
    return dict(band=band(rule))


def reminder_models(db, book, doc):
    """Resolve the same book and role selection the worker will use."""
    import model_router as models
    import roster

    if not isinstance(doc, dict):
        return set()
    action, p = doc.get("action"), doc
    if action == "probe":
        return {doc["model"]} if isinstance(doc.get("model"), str) else set()
    picking = action == "create_task" and doc.get("kind") == "pick"
    rolling = action=="create_task" and doc.get("kind")=="rolling"
    if rolling and doc.get("op") in ("restore","edit","discard"):return set()
    if action == "resume" or picking or rolling:
        if not isinstance(doc.get("job"), str):
            return set()
        row = db.execute(
            """select kind,params,status,done,total from fm_job
            where id=%s and book=%s and status in ('paused','failed')""",
            (doc["job"], book),
        ).fetchone()
        if not row:
            return set()
        action, p, status, done, total = row
        if picking and (action != "create" or p.get("flow") != "choose" or status != "paused"):
            return set()
    else:
        done, total = 0, 0
    roles = {
        "extract": ("EXTRACT",),
        "refine": ("REFINE",),
        "audition": ("CANDIDATES",),
        "serial": ("PLAN", "WRITE", "EXTRACT", "REVIEW"),
        "reconcile": ("EXTRACT",),
    }.get(str(action), ())
    if action == "workshop":
        roles = (
            ("PLAN",)
            if p.get("mode") == "plan"
            else (("WRITE", "REVIEW") if p.get("revise") else ("WRITE",))
        )
    elif action in ("create", "create_task"):
        import novel

        kind = p.get("task") if action == "create" else p.get("kind")
        if kind in ("entity","identity"):
            return {m for m in p.get("reviewers",[]) if isinstance(m,str)} if isinstance(p.get("reviewers"),list) else set()
        if kind == "exam" and p.get("candidates"):
            return set(p["candidates"][done:])
        if kind == "judge" and p.get("judge"):
            return {p["judge"]}
        if kind=="auto" and p.get("flow")=="rolling":
            phase=p.get("gate")
            if doc.get("job"):
                from rolling import read
                state=read(db,doc["job"])
                phase=state.get("phase",phase)
                if doc.get("op")=="revise" or phase=="revision":roles=("REVISE","CHIEF")
                elif doc.get("op")=="regenerate":roles=("PLAN",)
                elif phase=="assess" and (done>=total or p["controls"]["manualNext"]):return set()
                elif phase=="master" and "frame" in state.get("accepted",{}):return set()
                elif phase in ("writing","sync","chapter") or (phase=="detail" and len(state.get("accepted",{}).get("frame",{}).get("volumes",[]))==1):
                    roles=("WRITE","REVIEW","REVISE","CHIEF","PLAN") if done<total else ("PLAN",)
                else:roles=("PLAN",)
            else:roles=("PLAN",)
        elif kind == "auto" and p.get("flow") == "choose" and "choice" not in p and not picking:
            roles = ("PLAN",)
        elif kind == "auto" and total and done + 1 == total and not doc.get("renew"):
            # Already persisted stages of the last chapter are reused on resume.
            n = p["n"] + done
            stages = {
                s for (s,) in db.execute("select stage from fm_step where job=%s and n=%s", (doc["job"], n))
            }
            roles = tuple(
                r
                for k, r in (
                    ("plan", "PLAN"),
                    ("text", "WRITE"),
                    ("check", "REVIEW"),
                    ("revision", "REVISE"),
                    ("chief", "CHIEF"),
                )
                if k not in stages
            )
        else:
            roles = {
                "exam": ("CANDIDATES",),
                "judge": ("READER",),
                "paragraph": ("REVISE",),
                "exercise": ("WRITE","REVIEW","CHIEF"),
                "evolution": ("WRITE","REVIEW","CHIEF"),
                "auto": novel.STEPS["fine"],
                "draft": novel.STEPS.get(str(p.get("mode")), ()),
            }.get(str(kind), ())
    if not roles:
        return set()
    routes = models.choices(db, book)
    active = set()
    for role in roles:
        route = routes.get(role) or routes.get(roster.EXTRA.get(role, ""))
        if isinstance(route, list):
            active.update(route)
        elif route:
            active.add(route)
    return active


def reminders(db, book, doc):
    active = reminder_models(db, book, doc)
    if not active:
        return []
    seen = []
    for alias in sorted(active.intersection(deep_models())):
        rule = tariff(db, alias)
        if rule["notify"]:
            seen.append(dict(alias=alias, band=band(rule)))
    return seen
