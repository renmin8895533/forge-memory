"""Private, offline reader trials. Only share the individual reader's form."""
import argparse
import hashlib
import json
import secrets
from collections import Counter
from pathlib import Path

DIMENSIONS = ("追读", "角色辨识", "情绪余味", "因果", "文风")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def prepare(stories, readers):
    """Assign both orders, opaque labels and unique forms. Text must already be anonymised."""
    if not isinstance(readers, int) or not 3 <= readers <= 100:
        raise ValueError("每对故事需 3 至 100 位不同读者")
    if not isinstance(stories, list) or not stories:
        raise ValueError("缺少配对稿件")
    seen, forms, key = set(), [], {}
    for story in stories:
        if not all(isinstance(story.get(k), str) and story[k].strip()
                   for k in ("id", "genre", "before", "after")):
            raise ValueError("需要独立故事编号、题材和两份匿名稿")
        a, b = story["before"].strip(), story["after"].strip()
        if max(len(a), len(b)) > 1.2 * min(len(a), len(b)):
            raise ValueError("配对稿件篇幅相差超过两成，请重选同场景片段")
        if story["id"] in seen or a == b or a in seen or b in seen:
            raise ValueError("重复故事或稿件")
        seen.update([story["id"], a, b])
        order = [bool(i % 2) for i in range(readers)]
        if secrets.randbelow(2):
            order = [not x for x in order]
        secrets.SystemRandom().shuffle(order)
        for swapped in order:
            token = secrets.token_hex(12)
            text = dict(zip("甲乙", (b, a) if swapped else (a, b)))
            key[token] = dict(story=story["id"], genre=story["genre"],
                              candidate="甲" if swapped else "乙", digest=fingerprint(text))
            forms.append(dict(id=token, text=text, reader="", source="人工",
                              guide="填匿名读者编号。逐项选甲、乙或平，写下理由并摘录对应版本的唯一原句。平局可摘任一版。模型评审将 source 改为模型。",
                              votes={k: dict(pick="", reason="", quote="") for k in DIMENSIONS}))
    secrets.SystemRandom().shuffle(forms)
    return key, forms


def tally(key, forms, source="人工"):
    stories = {}
    seen = set()
    for item in key.values():
        stories.setdefault(item["story"], dict(genre=item["genre"], orders=Counter(),
                                               votes={d: Counter() for d in DIMENSIONS}))
    tokens = set()
    for form in forms:
        if form.get("source") != source:
            raise ValueError("人工与模型必须分别统计")
        token = form["id"]
        item = key.get(token)
        reader = form.get("reader", "").strip().casefold()
        if not item or not reader or token in tokens or (item["story"], reader) in seen:
            raise ValueError("未知表单、匿名编号缺失或同一读者重复投票")
        if item["digest"] != fingerprint(form["text"]):
            raise ValueError("稿件已变化，请重新配对")
        tokens.add(token)
        seen.add((item["story"], reader))
        record = stories[item["story"]]
        record["orders"][item["candidate"]] += 1
        for d in DIMENSIONS:
            v = form["votes"][d]
            pick = v["pick"]
            if pick not in ("甲", "乙", "平") or not v["reason"].strip():
                raise ValueError("缺少选择或理由")
            quote = v["quote"].strip()
            choices = "甲乙" if pick == "平" else pick
            if len(quote) < 4 or not any(form["text"][c].count(quote) == 1 for c in choices):
                raise ValueError("需要可定位的原句")
            result = "平" if pick == "平" else "胜" if pick == item["candidate"] else "负"
            record["votes"][d][result] += 1
    scores = Counter()
    groups = {}
    for story, record in stories.items():
        n = sum(record["orders"].values())
        complete = n >= 3 and len(record["orders"]) == 2
        for d, v in record["votes"].items():
            result = ("未验" if not complete else "胜" if v["胜"] > n / 2 else
                      "负" if v["负"] > n / 2 else "平")
            record.setdefault("outcome", {})[d] = result
        result = record["outcome"]["追读"]
        scores[result] += 1
        groups.setdefault(record["genre"], Counter())[result] += 1
    advance = (source == "人工" and len(stories) >= 6 and len(groups) >= 3
               and scores["未验"] == 0 and scores["胜"] * 3 >= 2 * len(stories)
               and all(sum(g.values()) >= 2 and g["负"] < sum(g.values()) for g in groups.values()))
    return dict(source=source, stories=stories, genres=groups, pursuit=scores,
                advance=advance, note="读者身份和独立性需组织者核实，结果只用于决定下一轮试验。")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["prepare", "tally"])
    p.add_argument("folder", type=Path)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--readers", type=int, default=3)
    p.add_argument("--source", choices=["人工", "模型"], default="人工")
    args = p.parse_args()
    folder = args.folder
    secret = folder / "private.json"

    def save(path, value):
        with path.open("x", encoding="utf8") as out:
            json.dump(value, out, ensure_ascii=False, indent=2)

    def read(path):
        return json.loads(path.read_text("utf-8-sig"))

    if args.action == "prepare":
        if len(args.files) != 1:
            p.error("需要一个配对稿件 JSON 文件")
        key, forms = prepare(read(args.files[0]), args.readers)
        folder.mkdir(parents=True, exist_ok=False, mode=0o700)
        save(secret, key)
        # Separate subfolders allow controlled allocation without revealing the key.
        for form in forms:
            group = folder / fingerprint(key[form["id"]]["story"])[:12]
            group.mkdir(exist_ok=True)
            save(group / (form["id"] + ".json"), form)
    else:
        print(json.dumps(tally(read(secret), [read(f) for f in args.files], args.source),
                         ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
