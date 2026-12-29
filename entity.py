"""Evidence-based identity projections. Source mentions stay immutable."""

from collections import defaultdict, Counter
from hashlib import sha256
from itertools import combinations
import json
import re
from functools import lru_cache

from psycopg.types.json import Jsonb

TYPES = ("人物", "地点", "势力", "物品", "能力", "事件", "世界观")
CAST = ("人物", "状态", "关系", "知情", "物资")
UNCERTAIN = re.compile(
    "传闻|听说|据说|据传|谣言|自称|怀疑|未必|并非|可能是|假称|谎称|误以为|似乎|猜想|好像|以为|误认"
)
SPECIAL = re.compile(
    "替身|冒充|假扮|克隆|复制体|转世|夺舍|附身|分身|多重人格|第二人格|同名不同人|冒名|另一个同名"
)
DIRECT = re.compile(
    "又名|原名|改名|改称|旧称|曾用名|曾经.{0,5}作为|本名|也就是|其实就是|正是|也叫|真名|俗称|化名|原来就是|又称|简称|人称|称[为作]|更名|可以理解为|原先的|也被叫做|曾叫"
)
KIN = re.compile("父子|兄弟|姐妹|母子|之父|之母|师徒|亲属|双胞胎|仇敌|夫妻")


def key(*parts):
    return sha256(
        json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()[:24]


def init(db):
    db.execute("""create table if not exists fm_review_basis(book text,job text,data jsonb not null,primary key(book,job));
 create table if not exists fm_identity_log(
 seq bigserial primary key,book text not null,lane text not null default '',stamp text not null,
 manual boolean not null,n int not null,data jsonb not null,created timestamptz default now(),
 unique(book,lane,stamp));
 create table if not exists fm_identity_passage(chapter bigint references fm_chapter(id) on delete cascade,pos int,body text not null,primary key(chapter,pos));
 create index if not exists fm_identity_scope on fm_identity_log(book,manual,lane,n)""")


def pairing(t, a, b):
    return (t, *sorted((a.strip(), b.strip())))


def category(x):
    k = x.get("kind")
    if k == "别名":
        return x.get("entity_type") or "人物"
    if k in CAST:
        return "人物"
    if k in TYPES:
        return k
    return ""


def evidence(x):
    return dict(
        n=x.get("n"),
        pos=x.get("pos"),
        lane=x.get("lane", ""),
        quote=x.get("quote", "")[:300],
    )


def assignment(bound, t, name, n, lane):
    # A title may be inherited more than once. Do not rewrite earlier occurrences.
    history = bound.get((t, name, lane), ())
    return next((v for start, v, end in history if start <= n <= end), None)


# A statement about a particular line of dialogue has a smaller scope than a
# book-wide alias. Never turn a job title, a shared surname or co-occurrence
# into a global key on its own.
ADDRESS_RISK = re.compile(
    r"冒牌|假冒|并非|认错|误叫|错认|同名|同姓|另一个|另一位|两个(?:人都|都叫)|"
    r"接任|继任|顶替|继承.{0,4}称号|上一任|前任|新任|换了人|代[他她人]回答|"
    r"抢(?:先|着)(?:答|说)|插嘴|不是.{0,8}(?:本人|同一|叫|他|她)|疑似|不叫|别叫|戏称|调侃"
)
OCCUPATION = re.compile(
    r"^(.{1,2})(?:总|董|局|处|队|工|总裁|老板|主任|经理|董事长|医生|教授|老师|"
    r"校长|局长|队长|书记|将军|警官|先生|女士|师傅|师父|掌柜|大夫|大人|院长)$"
)


def unsafe_address(text):
    return UNCERTAIN.search(text) or SPECIAL.search(text) or ADDRESS_RISK.search(text)


@lru_cache(maxsize=3072)
def _pattern(expr):
    return re.compile(expr)


def _matches(expr, text):
    return _pattern(expr).search(text)


def address_cue(person, title, text):
    """Only certify a speaker hand-off or an explicit name disclosure."""
    if min(len(person), len(title)) < 2 or person == title:
        return ""
    s = re.sub(r"\s+", "", text)
    if person not in s or title not in s.replace(person, ""):
        return ""
    a, b = map(re.escape, (person, title))
    # Test mandatory literal fragments before compiling a name-specific regex.
    # A question about a former office holder can identify that person
    # without implying that they still hold the office.
    if ("，也就是" in s and not unsafe_address(s.replace("上一任", ""))
            and _matches(r"[“「]" + a + r"[？?](?:谁|是谁|哪位)[？?][”」][^“”「」]{0,20}[“「](?:上一任)?[^“”「」。，]{1,10}，也就是(?:大家口中说的|人们所说的)?" + b + r"[。”」]", s)):
        return "问名后明确指认"
    if unsafe_address(text):
        return ""
    if "是" + title + "的" in s and _matches(a + r"(?:就是|是)" + b + r"的(?:名字|本名|全名|真名)[。！；”」]?$", s):
        return "原文点明姓名"
    if "代号" in s and (_matches(a + r"[，,](?:也就是|即|又称)?代号[“「]?" + b + r"(?=的|[」”。，、！？；]|$)", s)
            or _matches(r"这位是" + a + r"[，,](?:就是)?(?:我|他|她)[^。，！？“”「」]{0,16}提到过的那位[……，,]*代号" + b + r"(?=[”」。，！]|$)", s)):
        return "原文明确代号"
    if "哪个" in s and _matches(r"[“「]哪个" + b + r"[？?][^“”「」]{0,24}" + a + r"(?:吧|吗)?[？?][”」][“「]正是(?:您的朋友|你说的)?" + a + r"[！。!」”]", s):
        return "追问后明确指认"
    nickname = title in (person[-1] * 2, "阿"+person[-1], "小"+person[0], "老"+person[0], person[-2:])
    if nickname and "看向" in s and _matches(r"看向" + a + r"的(?:眼神|目光)[^“”「」。！？]{0,18}[：:][“「]" + b + r"[，！,！]", s):
        return "具名指向后呼唤乳名"
    if "指了指" in s and _matches(r"指了指(?:对面的|身边的)?" + a + r"[：:][“「](?:你|您)?听听" + b + r"怎么说", s):
        return "当面指认"
    if ("我就是" in s or "我叫" in s) and _matches(a + r"[^“”「」。！？]{1,24}[：:][“「]我(?:就是|叫)" + b + r"[，！,。!]", s):
        return "本场自报称呼"
    if "我叫" in s and _matches(b + r"[^“”「」。！？]{0,34}。他(?:坚持着|径直)?[^“”「」。！？]{0,20}(?:拱了拱手|行礼)[：:][“「][^“”「」]{0,22}我叫" + a + r"[，！,。!]", s):
        return "本场自报姓名"
    if re.search("也就是|又名|本名|人称|被称为|外号|又称|幼名|小名|全名|真名", s) and (
            _matches(a + r"[，,]?(?:也就是|又名|本名(?:是|叫)?|人称|被称为|外号(?:是|叫)?|又称|幼名|小名(?:叫)?)[「“]?(?:代号)?" + b + r"(?=[」”。，、！？；\s]|$)", s)
            or _matches(b + r"(?:的信息[。；，](?:发现|得知)(?:他|她)?|[，,])?(?:全名|本名|真名)(?:是|叫|为)?[“「]?" + a + r"(?=[」”。，、！？；]|$)", s)):
        return "原文点明姓名"
    if "“" not in s and "「" not in s:
        return ""
    if _matches(a + r"(?:的|身旁|旁边|身边|背后|身后|身前|一旁|对面|叫住|抢着|让|替|帮|打断|示意|看着|望着|旁的)", s):
        return ""
    occupation = OCCUPATION.fullmatch(title)
    if occupation and not (person.startswith(occupation[1]) or person in ("老"+occupation[1], "小"+occupation[1])):
        return ""
    if re.fullmatch(r"老板|老师|主任|医生|将军|先生|师父|队长|夫人|父亲|母亲|陛下|大人", title):
        return ""
    # Require the *reply*, not just the question, to be attributed to the
    # proposed person. Bound both turns and never skip intervening dialogue.
    call = r"[“「]" + b + r"[，,！!？?：:。][^“”「」]{0,80}[”」]"
    reply = r"[“「][^“”「」]{1,80}[”」][，,]?" + a
    if (re.fullmatch(r"(?:宫司|院长|掌柜|管家|司祭|长老|大长老|祭司|堂主|馆长|组长|局长|队长)", title)
            and _matches(r"[“「]" + a + r"[，,！!？?][^“”「」]{0,60}[”」][“「][^“”「」]{1,48}[”」]" + b + r"(?:望向|答道|问道|应声|转身|回头|抬头)", s)):
        return "呼名后职衔应答"
    called = "“" + title in s or "「" + title in s
    if called and _matches(call + reply + r"(?:$|[，。]|[^。！？“”「」]{0,11}(?:答|应|说|道|问|喊|抬|转|摇|望|看|听|愣|睁|点|眼里|回头|皱))", s):
        return "呼名后本人应答"
    if called and _matches(call + a + r"[^“”「」。！？]{0,32}(?:答道|应道|回应|应声|回道|回答|反问|说道)[：:，,。]", s):
        return "点名后具名回应"
    if called and _matches(r"(?:向|冲着|对着|朝着|转向|拍了拍|望向|看向|对|朝|冲)" + a +
                 r"[，,]?(?:轻声|低声|高声|急忙|大声|恭敬地|笑着)?(?:喊|叫|唤|问|说|道)(?:道|了声|了一声)?[：:,，]?[“「]" + b + r"[，,！!？?。…”」]", s):
        return "指名呼唤"
    if "介绍自己" in s and _matches(r"[“「](?:这(?:位)?是|那(?:位)?是)" + b + r"[。，！,][^「」“”]{0,60}[”」].{0,100}?(?:见|听).{0,4}介绍自己[，,]" + a, s):
        return "介绍后本人确认"
    return ""


def occurrence(x):
    return (x.get("lane", ""), x.get("n", x.get("chapter")), x.get("revision"),
            x["subject"], x.get("target"), x.get("quote"))


def source_addresses(db, book, cut, items):
    """Re-read exact, unique quotes at the requested revision, including across paragraphs."""
    from canon import SourceAnchors
    claims = defaultdict(list)
    for x in items:
        if (x.get("kind") == "别名" and category(x) == "人物" and x.get("target")
                and not x.get("lane") and x.get("origin", True) and x["n"] <= cut
                and not any(x.get(k) for k in ("source_changed", "rejected", "locked", "seq"))
                and x.get("confidence") not in ("推测", "传闻", "谎言", "猜测")
                and x.get("quote") and x.get("revision") is not None):
            claims[x["n"]].append(x)
    found = {}
    if not claims:
        return found
    for n, rev, body in db.execute(
        """select c.n,c.revision,c.body from fm_chapter c join fm_projection p
        on p.book=c.book and p.n=c.n and p.lane='' and p.rev=c.revision
        where c.origin and c.book=%s and c.n=any(%s) and c.n<=%s""",
        (book, list(claims), cut),
    ):
        anchor = SourceAnchors(body, rev)
        for x in claims[n]:
            loc = anchor.locate(x["quote"], x["revision"])
            if loc["status"] != "unique":
                continue
            a, b = x["subject"], x["target"]
            first, last = loc["spans"][0]["pos"], loc["spans"][-1]["pos"]
            if last - first > 3:
                continue
            # Include the complete attributed reply if extraction stopped
            # at the end of the question. Do not scan for distant matches.
            start = anchor.bounds[first-1][0]
            # The next assertion can concern an unrelated subject. Keep
            # uncertainty within the attribution, not a later line of speech.
            exact = x["quote"]
            if not unsafe_address(body[max(start, loc["start"]-22):loc["start"]]) and not re.match(
                    r"[，,。]?(?:却|才发现|原来|其实)?(?:不是|并非|认错|冒充|假扮|替身|分身)",
                    body[loc["end"]:loc["end"]+16]):
                cue = address_cue(a, b, exact)
                if cue:
                    found[occurrence(x)] = dict(n=n, pos=first, end_pos=last, lane="",
                                                quote=exact, cue=cue)
                    continue
            for end_pos in range(last, min(len(anchor.bounds), first + 2) + 1):
                section = body[start:anchor.bounds[end_pos-1][1]]
                if len(section) > 650 or unsafe_address(section):
                    break
                cue = address_cue(a, b, section)
                if cue and a in x["quote"] and b in x["quote"].replace(a, ""):
                    found[occurrence(x)] = dict(n=n, pos=first, end_pos=end_pos, lane="",
                                                quote=section, cue=cue)
                    break
    return found


def reviewed_addresses(review, a, b):
    """Join only neighboring evidence from an applicable, versioned original review."""
    refs = [x for x in review.get("evidence", ()) if x.get("pos") and not x.get("lane")]
    paragraphs = {(x["n"], x["pos"]): x["quote"] for x in refs}
    for (n, pos), first in paragraphs.items():
        second = paragraphs.get((n, pos+1))
        if not second:
            continue
        q = first + "\n" + second
        cue = address_cue(a, b, q)
        if cue and len(q) <= 650:
            yield dict(n=n, pos=pos, end_pos=pos+1, lane="", quote=q, cue=cue)


class PassageMatches:
    """Reuse only literal matches in a single extraction. Never reuse a decision."""

    def __init__(self):
        self.names = {}
        self.hits = {}

    def read(self, passages, bytype):
        names = {t: frozenset(s for s in values if len(s) >= 2) for t, values in bytype.items()}
        names = {t: values for t, values in names.items() if values}
        old, old_names = self.hits, self.names
        delta = set()
        for t in names.keys() | old_names.keys():
            delta.update(names.get(t, set()) ^ old_names.get(t, set()))
        if len(delta) > 32:
            old = {}
        patterns = {
            t: _pattern("|".join(map(re.escape, sorted(values, key=lambda n: (-len(n), n)))))
            for t, values in names.items()
        }
        hits = {}
        for n, pos, body, lane in passages:
            found = hits.get(body)
            if found is None and body in old and not any(word in body for word in delta):
                found = old[body]
            if found is None:
                found = {}
                if DIRECT.search(body) or SPECIAL.search(body) or "同一人" in body or "不是" in body:
                    for t, pattern in patterns.items():
                        matches = list(dict.fromkeys(pattern.findall(body)))[:12]
                        if len(matches) >= 2:
                            found[t] = matches
            if len(hits) < 24000 and len(body) <= 1200:
                hits[body] = found
            if found:
                for t in names:
                    if t in found:
                        yield n, pos, body, lane, t, found[t]
        self.names, self.hits = names, hits


def evaluate(book, rows, passages, manual=(), corroborate=None, *, addressed=None, scan=None):
    """Resolve all disputed names together. Author vetoes apply transitively."""
    addressed = addressed or {}
    proposals = defaultdict(list)
    mentions = defaultdict(list)
    related = defaultdict(set)
    times = defaultdict(set)
    identities = defaultdict(set)
    seen = {}
    pins = {}
    bound = defaultdict(list)
    manual = list(manual)
    reviews = {pairing(x["type"], x["left"], x["right"]): x
               for x in manual if x["op"] == "review"}
    manual = [x for x in manual if x["op"] not in ("review","defer")]
    for event in reversed(manual):
        if event["op"] == "assign":
            bound[event["type"], event["left"], event.get("lane", "")].append(
                (event["at"], event["right"],event.get("until",10**9))
            )
    for periods in bound.values():
        periods.sort(key=lambda item: item[0], reverse=True)
    for x in rows:
        t = category(x)
        if not t or x.get("rejected") or x.get("source_changed"):
            continue
        name = x["subject"]
        peer = x.get("target")
        ln = x.get("lane", "")
        # Legacy event extraction sometimes stored a quoted speaker as the event
        # subject. Retain the event; only index its attribution as a mention.
        if (
            t == "事件"
            and x.get("pos")
            and re.fullmatch(r"[\u4e00-\u9fff·]{2,8}", name)
            and name in x.get("quote","")
            and _matches(
                r"(?:^|[”」！？。])"
                + re.escape(name)
                + r"[^“”。！？]{0,9}(?:开口|答道|问道|喊道|说道|低语|冷笑道|反问|回应)[：:，。]",
                x.get("quote", ""),
            )
        ):
            speaker = assignment(bound, "人物", name, x["n"], ln) or name
            ref = dict(x, subject=speaker, kind="发言提及")
            mentions["人物", speaker].append(ref)
            seen["人物", speaker] = min(x["n"], seen.get(("人物", speaker), x["n"]))
        owner = assignment(bound, t, name, x["n"], ln)
        other = (
            assignment(bound, t, peer, x["n"], ln)
            if peer and x["kind"] in ("关系", "别名")
            else None
        )
        if owner or other:
            x = x.copy()
            if owner:
                x.update(subject=owner, identity=owner, original_name=name, aliases=[])
                name = owner
            if other:
                x.update(target=other, target_identity=other)
                peer = other
        ix = (t, name)
        mentions[ix].append(x)
        seen[ix] = min(x["n"], seen.get(ix, x["n"]))
        if x.get("identity") and x["identity"] != name:
            identities[ix].add(x["identity"])
            if x.get("locked"):
                pins[ix] = x["identity"]
        if (
            x.get("tick") is not None
            and x.get("location")
            and x.get("perspective") not in ("回忆", "预想")
        ):
            times[ix].add((x["tick"], x["location"]))
        if x.get("kind") == "关系" and peer:
            related[ix].add(peer)
            related[t, peer].add(name)
            mentions[t, peer].append(x)
        if x["kind"] == "别名" and peer and name != peer:
            proposals[pairing(t, name, peer)].append(x)
        for alias in x.get("aliases", []):
            if alias and alias.strip() and alias.strip() != name.strip():
                proposals[pairing(t, name, alias)].append(x)

    # Expand via connected facts and independent anchors, never merge on title similarity.
    for (t, a), peers in related.items():
        for b in peers:
            if (t, b) in identities and a in identities[t, b]:
                proposals[pairing(t, a, b)]
    for (t, name), ids in identities.items():
        for other in ids:
            if len(ids) > 1:
                proposals[pairing(t, name, other)]
    for x in manual:
        if x.get("op") == "assign":
            continue
        if x.get("op") != "undo":
            proposals[pairing(x["type"], x["left"], x["right"])]
    candidates = defaultdict(list)
    # One pass over original paragraphs. Keep offsets in the original chapter.
    bytype = defaultdict(set)
    for t, name in mentions:
        bytype[t].add(name)
    for t, a, b in proposals:
        bytype[t].update((a, b))
    for n, pos, body, lane, t, found in (scan or PassageMatches()).read(passages, bytype):
        for a, b in combinations(found, 2):
            if a in b or b in a:
                continue
            lo, hi = sorted([body.find(a), body.find(b)])
            if hi - lo > 64:
                continue
            k = pairing(t, a, b)
            between = body[lo + len(a) : hi]
            if (
                k not in proposals
                and t == "事件"
                and not re.search(
                    "事件|行动|战役|事变|计划", body[lo : hi + len(b) + 6]
                )
            ):
                continue
            if k not in proposals and (
                not DIRECT.search(between)
                or len(between) > 16
                or re.search(r"[。！？；]", between)
            ):
                continue
            if (
                k not in proposals
                and len(re.findall(r"[\u4e00-\u9fa5]", DIRECT.sub("", between))) > 4
            ):
                continue
            fragment = body[max(0, lo - 12) : hi + len(b) + 32]
            proposals[k]
            candidates[k].append(dict(n=n, pos=pos, quote=fragment, lane=lane))
    locks = {
        pairing(x["type"], x["left"], x["right"]): x
        for x in manual
        if x["op"] in ("merge", "split")
    }
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def order(x):
        return (seen.get(x, 10**8), x[1])

    blocked = set()
    decisions = []
    for k, claims in sorted(proposals.items()):
        t, a, b = k
        A, B = (t, a), (t, b)
        claimants = claims + mentions[A] + mentions[B]
        proof = []
        veto = []
        direct = False
        typ = "别称"
        sources = set()
        narrative = [
            evidence(x)
            for x in claimants
            if x.get("pos")
            and x.get("confidence") not in ("未核实", "推测", "传闻", "谎言")
        ] + candidates[k]
        for ref in narrative:
            q = ref["quote"]
            if not (a in q and b in q) or not q or q in sources:
                continue
            sources.add(q)
            if UNCERTAIN.search(q):
                continue
            if SPECIAL.search(q) or re.search(
                "不是同一人|不是同一个|并非同一|同名异人", q
            ):
                typ = SPECIAL.search(q)[0] if SPECIAL.search(q) else "同名异人"
                veto.append(dict(**ref, reason=typ))
                continue
            if a in b or b in a:
                short, long = sorted([a, b], key=len)
                if short not in q.replace(long, ""):
                    continue
            ca, cb = q.find(a), q.find(b)
            if a in b:
                ca = q.replace(b, " " * len(b)).find(a)
            if b in a:
                cb = q.replace(a, " " * len(a)).find(b)
            l, r = sorted((ca, cb))
            sub = q[l : r + max(len(a), len(b))]
            link = DIRECT.search(sub)
            if (
                link
                and len(sub) < 78
                or "同一人" in sub
                or (
                    claims
                    and re.search(
                        r"你可以叫我|我的名字叫|那位是|这位.{1,8}帝君|指了指.{0,14}听听|问鼎.{0,15}成为",
                        q,
                    )
                )
            ):
                if not claims and re.search(r"[“「]", q[:r]):
                    continue
                if not claims and re.fullmatch(
                    r"(?:僧王|教授|老师|陛下|师父|老板|大人|主任|医生|帝君|将军|队长)",
                    a if len(a) < len(b) else b,
                ):
                    continue
                direct = True
                typ = (
                    "化名"
                    if re.search("化名|隐姓|潜入|真名", q)
                    else "曾用名"
                    if re.search("曾经|原名|更名|改名|旧称", q)
                    else "称谓"
                )
            proof.append(ref)
        for x in claimants:
            if (
                x["kind"] == "关系"
                and {x["subject"], x.get("target")} == {a, b}
                and x.get("pos")
                and not UNCERTAIN.search(x.get("quote", ""))
            ):
                veto.append(
                    dict(
                        **evidence(x),
                        reason="独立人物关系"
                        if not KIN.search(x["detail"])
                        else "亲属或师承",
                    )
                )
        if any(u == v and p != q for u, p in times[A] for v, q in times[B]):
            veto.append(dict(reason="同一时刻异地"))
        if (
            len(identities[A]) > 1
            or len(identities[B]) > 1
            or (
                identities[A]
                and identities[B]
                and identities[A].isdisjoint(identities[B])
            )
        ):
            veto.append(dict(reason="不同身份标识"))
        if any(x in pins and pins[x] != y[1] for x, y in ((A, B), (B, A))):
            veto.append(dict(reason="作者已锁定身份"))
        common = related[A] & related[B]

        def tags(index):
            return {
                x[v]
                for x in mentions[index]
                for v in ("owner", "location", "attribute", "event", "via", "value")
                if x.get(v) and len(str(x[v])) >= 2
            }

        tags_common = tags(A) & tags(B)
        chapters = {x["n"] for x in proof}
        origin = any(not x.get("lane") for x in proof)
        # Extraction, a shortened quote and the source paragraph can all describe
        # the very same observation. Count separate anchors, never repeated claims.
        anchor = lambda r: (r.get("lane", ""), r["n"], r.get("pos"))
        proof = list({anchor(r): r for r in reversed(proof)}.values())[::-1]
        anchors = {anchor(r) for r in proof}
        support = []
        if direct and len(anchors) == 1:
            for x in claimants:
                if not x.get("pos") or x.get("pending") or anchor(x) in anchors:
                    continue
                snippet = x.get("quote", "")
                if (
                    not snippet
                    or snippet in sources
                    or UNCERTAIN.search(snippet)
                    or SPECIAL.search(snippet)
                ):
                    continue
                if not (a in snippet or b in snippet):
                    continue
                support.append(evidence(x))
                break
            if not support and corroborate:
                support = corroborate(proof[0], a, b)
        score = (
            0.98
            if direct
            and proof
            and (len(anchors) > 1 or support)
            and (claims or len(chapters) > 1 or (mentions[A] and mentions[B]))
            else (
                0.96
                if len(chapters) > 1 and common and tags_common
                else 0.84
                if proof
                else 0.6
                if claims
                else 0.35
            )
        )
        if not origin and any(x.get("pending") for x in claims):
            score = min(score, 0.8)
        lock = locks.get(k)
        if lock and lock["op"] == "split":
            veto.append(dict(reason="作者明确分离"))
        if lock and lock["op"] == "merge":
            score = 1
        if veto:
            blocked.add(k)
        result = (
            "关联"
            if lock and lock["op"] == "merge"
            else "分离"
            if veto
            else "关联"
            if score >= 0.95 and proof
            else "待核"
            if score >= 0.5
            else "独立"
        )
        if veto and not lock and typ == "别称":
            result = "待核"
        hist = [x["n"] for x in claimants if x["subject"] == b]
        decisions.append(
            dict(
                type=t,
                left=a,
                right=b,
                confidence=score if not veto or result == "关联" else 0,
                status=result,
                alias_type=typ,
                first=min(hist or chapters or [1]),
                last=max(hist or chapters or [1]),
                evidence=proof[:6],
                support=support,
                against=veto[:6],
                shared=sorted(common)[:8],
                features=sorted(tags_common)[:8],
                locked=bool(lock),
                reason=lock["reason"]
                if lock
                else "原文揭示及档案互证"
                if direct and score >= 0.95 and not veto
                else "存在身份反证，需复核"
                if veto
                else "需补充独立的身份揭示及时间证据",
            )
        )
    # Machine reviews apply only to existing, unpinned proposals.
    for d in decisions:
        k = pairing(d["type"], d["left"], d["right"])
        r = reviews.get(k)
        if not r or d["locked"]:
            continue
        d["review"] = {f:r[f] for f in ("verdict","models","notes","reviews","expanded","reason","evidence")}
        d["review"]["context"] = r.get("context", [])
        d["review"]["rounds"] = r.get("rounds", [])
        # A plausible match may only become pending during the shared-owner
        # pass below. Attach its audit evidence now, without forcing a link.
        if d["status"] != "待核" and r["verdict"] != "different":
            continue
        if r["verdict"] == "different":
            d.update(status="分离", reason="双模型核实为不同主体", confidence=0)
            blocked.add(k)
        elif r["verdict"] == "same" and not d["against"] and k not in blocked:
            d.update(status="关联", reason="全书原文与时间线交叉复核", confidence=r.get("confidence") or 0.93)
        else:
            d.update(reason=r["reason"])
    # Resolve single-owner evidence first. Two source labels for a nickname
    # can belong to one already proven person. Do not use the contested
    # nickname itself to establish that equivalence.
    owners = defaultdict(set)
    for k, claims in proposals.items():
        for x in claims:
            alias = k[1] if x["subject"] == k[2] else k[2]
            if alias != x["subject"]:
                owners[k[0], alias].add(x["subject"])
    # Evaluate source-backed evidence only after applying explicit vetoes
    # and review overrides. Single occurrences stay local to the exact quote.
    contexts = {}
    for d in decisions:
        if d["type"] != "人物" or d["locked"]:
            continue
        k = pairing(d["type"], d["left"], d["right"])
        if d["against"] or d["status"] != "待核":
            # A relationship between two unnamed parties does not refute
            # an explicit codename in this passage. Never lift the global veto.
            if (d["against"] and d.get("review", {}).get("verdict") != "different"
                    and all(z.get("reason") == "独立人物关系" and d["left"] not in z.get("quote", "")
                            and d["right"] not in z.get("quote", "") for z in d["against"])
                    and not any(node[:2] in (("人物", k[1]), ("人物", k[2])) for node in bound)):
                for x in proposals[k]:
                    v = addressed.get(occurrence(x))
                    if v and v["cue"] == "原文明确代号":
                        contexts[occurrence(x)] = v
                        d.setdefault("address_evidence", []).append(v)
            continue
        claims = [x for x in proposals[k] if x["kind"] == "别名" and x.get("target")
                  and pairing("人物", x["subject"], x["target"]) == k]
        review = d.get("review") or {}
        votes = review.get("reviews", [])
        if not claims or "different" in votes or k in blocked:
            continue
        person, title = claims[0]["subject"], claims[0]["target"]
        if any(node[:2] in (("人物", person), ("人物", title)) for node in bound):
            continue
        anchors = {occurrence(x): addressed[occurrence(x)] for x in claims
                   if occurrence(x) in addressed}
        if not anchors:
            continue
        contexts.update(anchors)
        verified = {(v["n"], v["pos"]): v for v in anchors.values()}
        joint = votes == ["same", "same"] and len(set(review.get("models", ()))) == 2
        if joint:
            for v in reviewed_addresses(review, person, title):
                verified.setdefault((v["n"], v["pos"]), v)
        d["address_evidence"] = list(verified.values())[:6]
        # Require distinct chapters, distinct text, unambiguous ownership
        # and no evidence of succession, impersonation or mistaken identity.
        contested = any(len(owners["人物", name]) > 1 for name in (person, title))
        danger = any(unsafe_address(x.get("quote", "")) for x in
                     [*claims, *review.get("evidence", ()), *review.get("context", ())])
        independent = any(x["n"] != y["n"] and x["quote"] != y["quote"]
                          for x, y in combinations(verified.values(), 2))
        scope_only = any(v["cue"].startswith(("本场", "追问", "呼名后职衔", "问名后")) for v in verified.values())
        if (independent and not contested and not danger and not scope_only
                and (joint or (not review and all(v["cue"] == "原文点明姓名"
                                                 for v in verified.values())))):
            d.update(status="关联", alias_type="称谓", confidence=0.96,
                     reason="独立章节中点名、本人应答或姓名揭示相互印证")
        elif (all(occurrence(x) in anchors for x in claims)
              and not contested and not danger):
            d.update(status="本处确认", alias_type="称谓",
                     reason="本处原文已确认，未将其他章节的同名或职衔归给此人")
    splits = {k for k, v in locks.items() if v["op"] == "split"}

    def shared(node):
        return len({root((node[0], owner)) for owner in owners[node]}) > 1

    queue = sorted(
        (d for d in decisions if d["status"] == "关联"),
        key=lambda x: (not x["locked"], -x["confidence"]),
    )
    while queue:
        deferred = []
        changed = False
        for d in queue:
            t = d["type"]
            a, b = (t, d["left"]), (t, d["right"])
            a1, b1 = root(a), root(b)
            if a1 == b1:
                continue
            if not d["locked"] and (shared(a) or shared(b)):
                deferred.append(d)
                continue
            if any(
                {root((t, x)), root((t, y))} == {a1, b1}
                for kind, x, y in (splits if d["locked"] else blocked)
                if kind == t
            ):
                d.update(status="待核", reason="经其他别名存在反证")
                continue
            k = pairing(t, a[1], b[1])
            target = locks.get(k, {}).get("left")
            if not target:
                names = {v["subject"] for v in proposals[k]}
                if len(names) == 1:
                    target = next(iter(names))
            lead = root((t, target)) if target else min((a1, b1), key=order)
            parent[b1 if lead == a1 else a1] = lead
            changed = True
        if not changed:
            for d in deferred:
                d.update(status="待核", reason="称谓仍对应多个不同主体")
            break
        queue = deferred
    for d in decisions:
        if (
            d["status"] in ("待核", "独立")
            and (not d.get("review") or d["review"]["verdict"] == "same")
            and not d["against"]
            and root((d["type"], d["left"])) == root((d["type"], d["right"]))
        ):
            d.update(
                status="关联", reason="经已核实的同一身份链交叉确认", confidence=0.95
            )
    profiles = {}
    aliases = defaultdict(list)
    for t, name in set(mentions) | set(parent):
        canonical = root((t, name))[1]
        if name != canonical:
            aliases[t, canonical].append(name)
    for t, name in sorted(set(mentions) | set(parent)):
        main = root((t, name))[1]
        ns = [main, *sorted(aliases[t, main])]
        entries = [x for v in ns for x in mentions[t, v]]
        if not entries:
            continue
        entries.sort(key=lambda x: x["n"])
        cid = "E" + key(book, t, min(((t, v) for v in ns), key=order)[1])
        if cid not in profiles:
            profiles[cid] = dict(
                character_id=cid,
                type=t,
                canonical_name=main,
                aliases=ns[1:],
                first_seen=entries[0]["n"],
                last_seen=entries[-1]["n"],
                current_status=next(
                    (
                        x["detail"]
                        for x in reversed(entries)
                        if x["kind"] == "状态" and not x.get("pending")
                    ),
                    "",
                ),
                identity_history=[
                    dict(n=x["n"], change=x["detail"], pos=x.get("pos"))
                    for x in entries
                    if x["kind"] in ("人物", "状态", "别名")
                ][-20:],
                relations=sorted(set().union(*(related[t, v] for v in ns)))[:30],
                evidence_refs=[evidence(x) for x in entries if x.get("pos")][:5],
            )
    idx = {
        (v["type"], name): v
        for v in profiles.values()
        for name in [v["canonical_name"], *v["aliases"]]
    }
    return dict(
        profiles=profiles, decisions=decisions, index=idx, bound=dict(bound), book=book,
        contexts=contexts, separations={
            pairing(d["type"], d["left"], d["right"]): d["reason"] for d in decisions
            if d["status"] == "分离" and (d["locked"] or d.get("review", {}).get("verdict") == "different")
        }
    )


def raw(db, book, cut, lane, upto):
    # Do not send this text outside the database host or cache a future cutoff.
    db.execute(
        """with missing as materialized(select id from fm_chapter c where book=%s and origin and n<=%s and
   not exists(select from fm_identity_passage x where x.chapter=c.id and x.pos=0))
   insert into fm_identity_passage select id,0,'' from missing union all
   select p.chapter,p.pos,p.body from fm_para p join missing m on p.chapter=m.id where p.body~%s on conflict do nothing""",
        (book, cut, DIRECT.pattern + "|" + SPECIAL.pattern + "|同一人|不是"),
    )
    for n, p, b in db.execute(
        """select c.n,p.pos,p.body from fm_identity_passage p join fm_chapter c on p.chapter=c.id where c.book=%s and c.origin and c.n<=%s and p.pos>0 order by c.n,p.pos""",
        (book, cut),
    ):
        yield n, p, b, ""
    if lane:
        for n, p, b in db.execute(
            """select p.n,p.pos,p.body from fm_passage p join fm_lane l on p.lane=l.id
   where l.book=%s and p.lane=%s and p.n<=%s and p.pos>0 and not exists(select from fm_leaf f where f.lane=p.lane and f.n=p.n and f.rev>p.rev) order by p.n,p.pos""",
            (book, lane, upto),
        ):
            yield n, p, b, lane


def log(db, book, cut, lane, upto):
    events = db.execute(
        """select seq,data,created::text from fm_identity_log where book=%s and (manual or data->>'op'='review')
 and ((lane='' and n<=%s) or (lane=%s and lane<>'' and n<=%s)) order by seq""",
        (book, cut, lane, upto),
    ).fetchall()
    live = {}
    for seq, d, at in events:
        if d["op"] == "undo":
            live.pop(d["previous"], None)
        else:
            live[seq] = d
    if any(x["op"] == "review" for x in live.values()):
        import identity_review
        live = identity_review.applicable(db,book,cut,live)
    return events, live


def resolve(db, book, cut, items, lane="", upto=0, *, preview=False, scan=None, addressed=None):
    events, live = log(db, book, cut, lane, upto)

    # An indexed lookup cache stores only source paragraphs that can reveal an identity.
    def candidates():
        known = {}
        for x in items:
            if x.get("pos") and x.get("quote"):
                known[x["n"], x["pos"], x["lane"]] = x["quote"]
        for (n, p, l), q in known.items():
            yield n, p, q, l
        # Expand beyond extracted evidence, also for chapters without any facts.
        yield from raw(db, book, cut, lane, upto)

    def corroborate(ref, a, b):
        if ref.get("lane"):
            return []
        # Indexed local context only, with the same source horizon as the decision.
        for pos, body in db.execute(
            """select p.pos,p.body from fm_para p join fm_chapter c on p.chapter=c.id
          where c.book=%s and c.origin and c.n=%s and c.n<=%s and p.pos between %s and %s
          and p.pos<>%s and (strpos(p.body,%s)>0 or strpos(p.body,%s)>0)
          order by abs(p.pos-%s),p.pos""",
            (
                book,
                ref["n"],
                cut,
                ref["pos"] - 16,
                ref["pos"] + 16,
                ref["pos"],
                a,
                b,
                ref["pos"],
            ),
        ):
            if UNCERTAIN.search(body) or SPECIAL.search(body) or ref["quote"] in body:
                continue
            left = min(v for v in (body.find(a), body.find(b)) if v >= 0)
            return [
                dict(
                    n=ref["n"],
                    pos=pos,
                    lane="",
                    quote=body[max(0, left - 36) : left + 84],
                )
            ]
        return []

    if addressed is None:
        addressed = source_addresses(db, book, cut, items)
    result = evaluate(book, items, candidates(), live.values(), corroborate,
                      addressed=addressed, scan=scan)
    result["seq"] = events[-1][0] if events else 0
    result["audit"] = [
        dict(seq=i, **x, created=dt, active=i in live) for i, x, dt in reversed(events)
    ]
    deferred={d["decision"]:seq for seq,d in live.items()
              if d["op"]=="defer" and d.get("lane","")==lane}
    for d in result["decisions"]:
        d["id"] = key(book, lane, d)
        if d["id"] in deferred:
            d["deferred"]=deferred[d["id"]]
    if result["decisions"] and not preview:
        db.execute(
            """insert into fm_identity_log(book,lane,stamp,n,manual,data)
    select %s,%s,obj->>'id',%s,false,obj from jsonb_array_elements(%s::jsonb) obj on conflict do nothing""",
            (book, lane, max(cut, upto), Jsonb(result["decisions"])),
        )
    return result


def apply(items, res, *, graph=False):
    idx = res["index"]
    for x in items:
        t = category(x)
        n = x.get("n", x.get("chapter"))
        if not t:
            continue
        for field, idfield in (("subject", "identity"), ("target", "target_identity")):
            if not x.get(field) or (
                field == "target" and x["kind"] not in ("关系", "别名")
            ):
                continue
            name = x[field]
            override = assignment(res["bound"], t, name, n, x.get("lane", ""))
            p = idx.get((t, override or name))
            if override:
                x[idfield] = p["canonical_name"] if p else override
                if field == "subject":
                    x["character_id"] = (
                        p["character_id"] if p else "E" + key(res["book"], t, override)
                    )
                    x["aliases"] = p["aliases"] if p else []
            elif p:
                if (
                    not x.get(idfield)
                    or (t, x.get(idfield)) in idx
                    and idx[t, x[idfield]] is p
                ):
                    x[idfield] = p["canonical_name"]
                    if field == "subject":
                        x["character_id"] = p["character_id"]
                        x["aliases"] = [
                            a for a in [p["canonical_name"], *p["aliases"]] if a != name
                        ]
            if field == "subject" and x["kind"] == "别名":
                other = x.get("target", "")
                q = idx.get(
                    (
                        t,
                        assignment(res["bound"], t, other, n, x.get("lane", ""))
                        or other,
                    )
                )
                excluded = res.get("separations", {}).get(pairing(t, name, other))
                if excluded and not override and not assignment(res["bound"], t, other, n, x.get("lane", "")):
                    # A disallowed alias is not an open ambiguity. Keep the
                    # source fact in history without reintroducing the link.
                    x.update(identity_excluded=excluded, rejected=True)
                    continue
                local = res.get("contexts", {}).get(occurrence(x)) if x.get("origin", True) else None
                if local and (not p or q is not p):
                    x["context_identity"] = local["cue"]
                    if graph:
                        x["entity_type"] = t
                    continue
                if not p or q is not p:
                    x["pending"] = True
                    x["unresolved_identity"] = True
                    x.pop("aliases", None)
                    if graph:
                        x["entity_type"] = ""
                elif graph:
                    x["entity_type"] = t
    return items


def review_group(d):
    """A sorting suggestion, never authority to retype or merge an entity."""
    opinion = d.get("review") or {}
    votes = opinion.get("reviews") or []
    if not votes:
        return "待取证"
    notes = " ".join(opinion.get("notes", []))
    if d["type"] == "人物" and re.search("地名|地点|经文|物品|丹药|地理|药物", notes):
        place = r"(?:村|乡|镇|市|县|城|公园|山庄|山脉|山谷|街|寺|岛|码头)$"
        obj = r"(?:经|典|册|丸|丹|药|剑|器|符)$"
        for pattern, kind in ((place,"地点"),(obj,"物品")):
            if all(re.search(pattern,d[k]) for k in ("left","right")):
                d["suggested_type"]=kind
                return "核对类型"
    if len(set(votes))>1:
        return "意见不同"
    return "佐证不足" if votes[0]!="unsure" else "按情境区分"


def affected(rows,doc,lane,limit):
    """Show possible direct references, not a promise that all will change."""
    start=doc.get("at",1)
    end=doc.get("until") if doc.get("op")=="assign" else None
    end=limit if end is None else end
    if type(start)!=int or type(end)!=int or not 1<=start<=end<=limit:
        raise ValueError("选择有效的章节范围")
    names=[s.strip() for s in (doc.get("left"),doc.get("right")) if isinstance(s,str) and s.strip()]
    if len(set(names))!=2:
        raise ValueError("请填写不同的称谓")
    refs=[x for x in rows if x.get("lane","")==lane and start<=x["n"]<=end and
          any(s in (x.get("subject"),x.get("target"),*x.get("aliases",[])) for s in names)]
    return dict(chapters=sorted(set(x["n"] for x in refs)),count=len(refs),
                locks=sum(bool(x.get("locked")) for x in refs),start=start,end=end)


def dashboard(db, book, q, *, frame=None):
    import canon

    cut = db.execute(
        "select coalesce(max(n),0) from fm_chapter where book=%s and origin", (book,)
    ).fetchone()[0]
    lane = q.key or ""
    upto = 0
    if q.end:
        cut = min(cut, q.end)
    if lane:
        row = db.execute(
            "select cut,coalesce((select max(n) from fm_leaf where lane=l.id),0) from fm_lane l where l.book=%s and l.id=%s",
            (book, lane),
        ).fetchone()
        if not row:
            raise ValueError("找不到手稿")
        cut, upto = row
    doc = q.fact or {}
    if frame is not None and frame["cut"] == cut and q.action == "canvas" and not doc:
        original = frame["solution"]
        # Groups and type suggestions are presentation state.
        r = dict(original, decisions=[d.copy() for d in original["decisions"]])
    else:
        if q.action == "notebook":
            db.execute("select pg_advisory_xact_lock(hashtext(%s))", (book,))
        rows = canon.rows(db, book, cut, lane, upto, resolve=False)
        r = resolve(db, book, cut, rows, lane, upto, preview=doc.get("preview") is True)
    if q.action == "canvas" and doc.get("preview") is True:
        if doc.get("seq")!=r["seq"]:
            raise ValueError("消歧版本已变化，请刷新")
        return affected(rows,doc,lane,upto if lane else cut)
    if q.action == "notebook":
        events, active = log(db, book, cut, lane, upto)
        if doc.get("seq") != (events[-1][0] if events else 0):
            raise ValueError("消歧版本已变化，请刷新")
        op = doc.get("op")
        if op not in ("merge", "split", "undo", "assign", "defer"):
            raise ValueError("未知消歧操作")
        reason = doc.get("reason")
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 360:
            raise ValueError("请说明依据")
        at = doc.get("at", 1)
        if type(at) is not int or not 1 <= at <= (upto if lane else cut):
            raise ValueError("请选择有效章序")
        event = dict(reason=reason, op=op, at=at, lane=lane)
        if op == "assign" and doc.get("until") is not None:
            end=doc["until"]
            if type(end) is not int or end<at or end>(upto if lane else cut):
                raise ValueError("结束章需在生效章与已写末章之间")
            event["until"]=end
        if op == "undo":
            prev = doc.get("previous")
            if type(prev) != int or prev not in active or active[prev]["lane"] != lane:
                raise ValueError("请选择有效裁定")
            event.update(previous=prev, at=active[prev]["at"])
        else:
            t = doc.get("type", "人物")
            a, b = doc.get("left"), doc.get("right")
            if (
                t not in TYPES
                or not all(
                    isinstance(n, str) and 0 < len(n.strip()) <= 80 for n in (a, b)
                )
                or a.strip() == b.strip()
            ):
                raise ValueError("请填写不同的称谓")
            event.update(type=t, left=a.strip(), right=b.strip())
            if op=="defer":
                match=next((d for d in r["decisions"] if d["id"]==doc.get("decision")
                    and d["status"]=="待核" and not d.get("deferred")
                    and (d["type"],d["left"],d["right"])==(t,a,b)),None)
                if match is None:
                    raise ValueError("候选已发生变化，请刷新")
                event.update(decision=match["id"])
        seq = db.execute(
            "insert into fm_identity_log(book,lane,stamp,n,manual,data) values(%s,%s,%s,%s,true,%s) returning seq",
            (book, lane, key(event, r["seq"]), event["at"], Jsonb(event)),
        ).fetchone()[0]
        fresh = canon.project(canon.rows(db, book, cut, lane, upto))
        return dict(
            seq=seq,
            rechecked=len(fresh),
            warnings=sum(bool(canon.risk(x)) for x in fresh),
        )
    if doc.get("cases") is not None:
        return grade(r, doc["cases"])
    groups = defaultdict(int)
    for d in r["decisions"]:
        if d["status"] == "待核":
            d["group"]=review_group(d)
            if not d.get("deferred"):
                groups[d["group"]]+=1
    query = q.query.strip()
    decisions = [x for x in r["decisions"] if not query or query in str(x)]
    profiles = [x for x in r["profiles"].values() if not query or query in str(x)]
    if q.mode.startswith("group-"):
        decisions=[d for d in decisions if d.get("group")==q.mode[6:]]
    if q.mode in ("pending","deferred") or q.mode.startswith("group-"):
        decisions = [x for x in decisions if x["status"]=="待核"
                     and bool(x.get("deferred"))==(q.mode=="deferred")]
    if q.mode == "reviewed":
        decisions = [x for x in decisions if x.get("review") and x["status"] != "待核"]
    eligible = [x for x in r["decisions"] if x["status"] == "待核" and not x["locked"] and not x.get("deferred")]
    reviewed = [x for x in r["decisions"] if x.get("review")]
    latest = next((x for x in r["audit"] if x["op"] == "review" and x["active"]), {})
    decisions.sort(key=lambda x: (x["status"] != "待核", x["left"]))
    audit = db.execute(
        """select seq,data,created::text from fm_identity_log where book=%s and not manual and data->>'op' is distinct from 'review' and lane=%s order by seq desc limit %s offset %s""",
        (book, lane, q.limit, q.offset),
    ).fetchall()
    return dict(
        seq=r["seq"],
        total=len(decisions),
        count=len(profiles),
        profiles=profiles[q.offset : q.offset + q.limit],
        decisions=decisions[q.offset : q.offset + q.limit],
        audit_count=len(r["audit"]),
        history_count=db.execute(
            "select count(*) from fm_identity_log where book=%s and not manual and data->>'op' is distinct from 'review' and lane=%s",
            (book, lane),
        ).fetchone()[0],
        pending=sum(groups.values()),
        deferred=sum(bool(d.get("deferred")) for d in r["decisions"]),
        groups=dict(groups),
        reviewable=len(eligible),
        previously_reviewed=sum(bool(x.get("review")) for x in eligible),
        resolved=sum(x["status"] != "待核" for x in reviewed),
        last_reviewers=latest.get("models", []),
        audit=r["audit"][q.offset : q.offset + q.limit],
        history=audit,
    )


def grade(res, cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 10000:
        raise ValueError("请提供逐对标注列表")
    counts = Counter()
    results = []
    lookup = {pairing(d["type"], d["left"], d["right"]): d for d in res["decisions"]}
    for c in cases:
        if (
            not isinstance(c, dict)
            or type(c.get("same")) is not bool
            or not all(
                isinstance(c.get(k), str) and c[k].strip() for k in ("left", "right")
            )
        ):
            raise ValueError("标注须包含 left、right、same")
        t = c.get("type", "人物")
        k = pairing(t, c["left"], c["right"])
        if t not in TYPES or k[1] == k[2]:
            raise ValueError("请提供有效类型和两个不同称谓")
        d = lookup.get(k, {})
        a, b = (res["index"].get((t, v)) for v in k[1:])
        yes = a is not None and a is b
        counts["正例" if c["same"] else "反例"] += 1
        counts["候选召回"] += bool(c["same"] and (yes or d))
        counts["未找到实体"] += not (a and b)
        counts["识别齐全的反例"] += bool(a and b and not c["same"])
        counts["待核"] += d.get("status") == "待核"
        counts["有证据"] += bool(yes and d.get("evidence"))
        counts["合并"] += yes
        counts["正确合并"] += yes and c["same"]
        counts["误合并"] += yes and not c["same"]
        if c.get("repair"):
            counts["拆分样本"] += 1
            counts["拆分正确"] += not yes and not c["same"] and bool(a and b)
        results.append(
            dict(
                left=k[1],
                right=k[2],
                same=yes,
                correct=bool(a and b) and yes == c["same"],
                expected=c["same"],
                matched=bool(a and b),
                pending=d.get("status") == "待核",
                type=t,
                evidence=d.get("evidence", []),
                reason=d.get("reason", ""),
            )
        )

    def ratio(a, n):
        return counts[a] / n if n else None

    return dict(
        counts=dict(counts),
        results=results,
        metrics=dict(
            实体召回率=ratio("候选召回", counts["正例"]),
            匹配精确率=ratio("正确合并", counts["合并"]),
            错误合并率=ratio("误合并", counts["识别齐全的反例"]),
            双方识别率=round(1 - counts["未找到实体"] / len(cases), 4),
            别名覆盖率=ratio("正确合并", counts["正例"]),
            人工介入率=ratio("待核", len(cases)),
            拆分修复率=ratio("拆分正确", counts["拆分样本"]),
            证据追溯率=ratio("有证据", counts["合并"]),
        ),
    )
