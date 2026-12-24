"""Local, extractive reading map. Paragraph IDs remain traceable to the original."""

import math
import re
from collections import Counter

from psycopg.types.json import Jsonb

import manuscript
import textcore

VERSION = 1
TURN = re.compile(
    r"突然|忽然|原来|不料|却|直到|竟|终于|发现|意识到|没想到|谁知|陡然|只见|不禁|岂料|蓦然|于是|当即|闻言|从此|但见|此时|与此同时|片刻后|次日|翌日|决定|答应|拒绝|承认|不得不|必须|只好"
)
VERB = re.compile(
    r"杀|攻|死|救|退|追|逃|见|发觉|交给|丢|开口|赶到|前往|离开|带走|答应|回来|说出|冲|挥|夺|毁|赶紧|抵达|放弃|推开|下令|转身|走向|倒下|想起|问道|喊道|笑道|遇到|拿出|获得|归来|获得|命令|响起|站起"
)
META = re.compile(
    r"^(?:PS[：:]|求(?:票|月票|推荐|订阅)|本章完|作者(?:有话|的话)|感谢.*打赏|未完待续|请.*订阅|新书|[（(]本章完|https?://)",
    re.I,
)
SPLIT = re.compile(r"[^。！？?!…\n]+(?:[。！？?!…]+[”’」』\"]*)?")
HAN = re.compile(r"[\u3400-\u9fff]{2,}")
EDGE = frozenset(
    "他你她它的得地也在是就我而了有但对个为会没又到和这那很只把都说将不如看可被让于然之便要还从与着一下上过自来里出给去中后么了并们去其时才再"
)
WEAK = frozenset(
    "自己 他们 这个 那个 这样 没有 不是 可以 只是 此刻 此时 现在 正在 什么 好像 已经 知道 还是 身体 时候 眼前 如果 之前 一个 瞬间 同样 直接 甚至 有些 怎么 两人 也是 心中 因为 不过 开口 一声 似乎 看到 眼睛 完全 闻言 随后".split()
)


def init(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS fm_outline(
        chapter bigint PRIMARY KEY REFERENCES fm_chapter ON DELETE CASCADE,
        version int NOT NULL, title text NOT NULL, preface boolean NOT NULL,
        data jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now());
    CREATE TABLE IF NOT EXISTS fm_close_read(
        chapter bigint PRIMARY KEY REFERENCES fm_chapter ON DELETE CASCADE,
        data jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now());
    """)


def heading(n, first, many):
    line = first.strip().lstrip("#").strip()
    if manuscript.HEADING.fullmatch(line):
        return line, False
    if n == 1 and many:
        return "卷首资料", True
    return (line[:62] if line and len(line) < 63 else f"第{n}章"), False


def anchors(text, limit=7):
    """Repeated expressions with diverse left/right neighbours. Not inferred identities."""
    freq = Counter()
    around = {}
    for match in HAN.finditer(text):
        s = match[0]
        for i, c in enumerate(s[:-1]):
            if c in EDGE:
                continue
            for n in (2, 3, 4):
                if i + n > len(s) or s[i + n - 1] in EDGE:
                    continue
                item = s[i : i + n]
                if item in WEAK or (n > 2 and any(x in EDGE for x in item[1:-1])):
                    continue
                freq[item] += 1
                l, r = around.setdefault(item, (set(), set()))
                l.add(s[i - 1] if i else "^")
                r.add(s[i + n] if i + n < len(s) else "$")
    ranked = []
    for item, k in freq.items():
        if k < 2:
            continue
        l, r = around[item]
        degree = min(len(l), len(r))
        score = math.log1p(k) * (1 + math.log(max(1, degree))) * (1 + 0.14 * (len(item) - 2))
        if k > 2 and degree == 1:
            score *= 0.64
        ranked.append((score, item))
    out = []
    for _, item in sorted(ranked, reverse=True):
        if not any(item in x or x in item for x in out):
            out.append(item)
            if len(out) >= limit:
                break
    return out


def cadence(texts):
    accelerated = textcore.style(texts)
    if accelerated is not None:
        return accelerated
    sentences = [s for t in texts for s in SPLIT.findall(t) if s.strip(" “”。")]
    clean = [re.sub(r"\s", "", s) for s in sentences]
    short = sum(len(s) <= 12 for s in clean)
    quote = sum(len(m) for t in texts for m in re.findall(r'[“「『"]([^”」』"\n]+)', t))
    chars = sum(len(t) for t in texts)
    return dict(
        chars=chars,
        paragraphs=len(texts),
        sentences=len(clean),
        short=short,
        dialogue=quote,
        questions=sum(t.count("？") + t.count("?") for t in texts),
        ellipses=sum(t.count("……") + t.count("...") for t in texts),
    )


def profile(counts):
    return {
        **counts,
        "average": round(counts["chars"] / max(1, counts["sentences"]), 1),
        "dialogue_pct": round(100 * counts["dialogue"] / max(1, counts["chars"]), 1),
        "short_pct": round(100 * counts["short"] / max(1, counts["sentences"]), 1),
    }


def extract(rows):
    """Split at local semantic valleys near balanced stops; cite one salient sentence per beat."""
    import numpy as np

    usable = [
        r
        for r in rows
        if not manuscript.HEADING.fullmatch(r[1])
        and not META.search(r[1])
        and re.search(r"[\w\u3400-\u9fff]", r[1])
    ]
    if not usable:
        usable = rows
    texts = [r[1] for r in usable]
    counts = cadence(texts)
    motifs = anchors("\n".join(texts))
    if not usable:
        return dict(beats=[], anchors=[], counts=counts, dense=False)
    k = len(usable)
    dense = all(row[2] is not None for row in usable)
    scores = [0.0] * k
    central = [0.0] * k
    if dense:
        v = np.asarray([r[2] for r in usable], dtype=np.float32)
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)
        cumul = np.concatenate([np.zeros_like(v[:1]), np.cumsum(v, axis=0)])
        idx = np.arange(k)
        left = cumul[idx] - cumul[np.maximum(idx - 4, 0)]
        right = cumul[np.minimum(idx + 4, k)] - cumul[idx]
        scores = (
            1
            - (left * right).sum(axis=1)
            / np.maximum(np.linalg.norm(left, axis=1) * np.linalg.norm(right, axis=1), 1e-6)
        ).tolist()
    size = min(k, max(1, min(6, math.ceil(counts["chars"] / 950))))
    cuts = [0]
    for i in range(1, size):
        mid = round(k * i / size)
        drift = int(0.31 * k / size)
        choices = range(max(cuts[-1] + 1, mid - drift), min(k - size + i, mid + drift) + 1)

        def boundary(j, mid=mid, drift=drift):
            return (
                scores[j] + 0.09 * bool(TURN.match(texts[j])) - 0.09 * abs(j - mid) / max(drift, 1)
            )

        cuts.append(max(choices, key=boundary))
    cuts.append(k)
    beats = []
    seen = set()
    for start, end in zip(cuts, cuts[1:], strict=False):
        if dense:
            vv = v[start:end]
            center = vv.mean(axis=0)
            central[start:end] = (
                (vv * center).sum(axis=1) / max(float(np.linalg.norm(center)), 1e-6)
            ).tolist()
        options = []
        for j in range(start, end):
            for sentence in SPLIT.findall(texts[j]) or [texts[j]]:
                s = sentence.strip()
                if not s:
                    continue
                merit = 1.8 * central[j] + 0.42 * bool(TURN.search(s)) + 0.42 * bool(VERB.search(s))
                merit += min(0.6, 0.30 * sum(t in s for t in motifs)) + 0.14 * min(1, len(s) / 36)
                merit -= (
                    0.7 * (len(s) < 11)
                    + 0.35 * (len(s) > 110)
                    + 0.4 * (s.startswith(("“", "「", "『", '"')))
                    + 2 * (s in seen)
                )
                options.append((merit, j, s))
        _, idx, s = max(options, default=(0, start, texts[start]))
        seen.add(s)
        beats.append(
            dict(
                start=usable[start][0],
                end=usable[end - 1][0],
                pos=usable[idx][0],
                quote=s[:150],
            )
        )
    return dict(beats=beats, anchors=motifs, counts=counts, dense=dense)


def pending(db, book):
    return db.execute(
        """SELECT c.id,n,split_part(ltrim(body,E' \\t\\r\\n'),E'\\n',1)
        FROM fm_chapter c LEFT JOIN fm_outline o ON c.id=o.chapter WHERE c.book=%s AND c.origin
        AND (o.version IS DISTINCT FROM %s OR (o.data->>'dense'='false' AND NOT EXISTS
        (SELECT FROM fm_para p WHERE p.chapter=c.id AND p.embedding IS NULL))) ORDER BY n""",
        (book, VERSION),
    ).fetchall()


def run(db, book, progress):
    waiting = pending(db, book)
    many = bool(
        db.execute(
            "SELECT 1 FROM fm_chapter WHERE book=%s AND origin AND n>1 LIMIT 1", (book,)
        ).fetchone()
    )
    for i, (cid, n, first) in enumerate(waiting, 1):
        title, front = heading(n, first, many)
        with db.cursor(binary=True) as cur:
            rows = cur.execute(
                """SELECT pos,body,vector_send(embedding::vector) FROM fm_para
                                WHERE chapter=%s ORDER BY pos""",
                (cid,),
            ).fetchall()
        from speed import unpack

        data = extract(
            [(pos, body, unpack(raw) if raw is not None else None) for pos, body, raw in rows]
        )
        db.execute(
            """INSERT INTO fm_outline(chapter,version,title,preface,data)
        VALUES(%s,%s,%s,%s,%s) ON CONFLICT(chapter) DO UPDATE SET version=excluded.version,
        title=excluded.title,preface=excluded.preface,data=excluded.data,created=now()""",
            (cid, VERSION, title, front, Jsonb(data)),
        )
        progress(i)


def tally(db, book):
    row = db.execute(
        """SELECT count(*), count(o.chapter), count(*) FILTER (WHERE o.preface), count(r.chapter)
                FROM fm_chapter c LEFT JOIN fm_outline o ON c.id=o.chapter
                LEFT JOIN fm_close_read r ON r.chapter=c.id WHERE c.book=%s AND c.origin""",
        (book,),
    ).fetchone()
    return dict(total=row[0], ready=row[1], preface=row[2], refined=row[3])


def summary(db, book):
    rows = db.execute(
        """SELECT n,preface,o.data->'counts',o.data->'anchors',o.data->>'dense',r.chapter IS NOT NULL
        FROM fm_chapter c LEFT JOIN fm_outline o ON c.id=o.chapter LEFT JOIN fm_close_read r ON r.chapter=c.id
        WHERE book=%s AND origin ORDER BY n""",
        (book,),
    ).fetchall()
    if len(rows) > 1 and rows[0][1] is None and rows[0][0] == 1:
        first = db.execute(
            """SELECT left(ltrim(body),200) FROM fm_chapter
                            WHERE book=%s AND origin AND n=1""",
            (book,),
        ).fetchone()[0]
        rows[0] = (1, heading(1, first.lstrip().splitlines()[0], True)[1], *rows[0][2:])
    front = sum(bool(r[1]) for r in rows)
    chapters = [r for r in rows if not r[1]]
    arcs = []
    whole = Counter(cadence([]))
    for i in range(0, len(chapters), 20):
        segment = chapters[i : i + 20]
        tags = Counter()
        rhythm = Counter(cadence([]))
        for _, _, counts, phrases, *_ in segment:
            if counts:
                rhythm.update(counts)
                whole.update(counts)
                tags.update(phrases)
        arcs.append(
            dict(
                start=segment[0][0],
                end=segment[-1][0],
                first=i + 1,
                last=i + len(segment),
                tags=[s for s, _ in tags.most_common(6)],
                style=profile(rhythm),
            )
        )
    return dict(
        total=len(rows),
        preface=front,
        ready=sum(bool(r[2]) for r in rows),
        chapters=len(chapters),
        mapped=sum(bool(r[2]) for r in chapters),
        dense=sum(r[4] == "true" for r in rows),
        refined=sum(r[5] for r in rows),
        arcs=arcs,
        style=profile(whole),
    )


def page(db, book, start, limit, query=""):
    needle = query.strip()
    rows = db.execute(
        """SELECT n,o.title,o.preface,o.data,r.data,left(ltrim(c.body,E' \\n\\t\\r'),155)
        FROM fm_chapter c LEFT JOIN fm_outline o ON o.chapter=c.id LEFT JOIN fm_close_read r ON r.chapter=c.id
        WHERE book=%s AND c.origin AND c.n>=%s AND (%s='' OR strpos(coalesce(o.title,'')||
        coalesce(o.data::text,'')||coalesce(r.data::text,''),%s)>0) ORDER BY n LIMIT %s""",
        (book, start, needle, needle, limit + 1),
    ).fetchall()
    many = bool(
        db.execute(
            "SELECT 1 FROM fm_chapter WHERE book=%s AND origin AND n>1 LIMIT 1", (book,)
        ).fetchone()
    )
    items = []
    for n, title, preface, data, detail, first in rows[:limit]:
        if title is None:
            title, preface = heading(n, first.splitlines()[0] if first else "", many)
        items.append(dict(n=n, title=title, preface=preface, outline=data, detail=detail))
    return dict(items=items, next=rows[-1][0] if len(rows) > limit else None)
