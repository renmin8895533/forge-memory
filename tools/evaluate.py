"""Measure chapter retrieval over the entire 120-chapter simplified edition.

Every test is a new query. Rank by paragraph, with no filtering on chapter,
no artificial query synonyms and no deduplication of neighbouring paragraphs.
Only the expected chapter numbers below are used when scoring.
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import archive_pg as pg  # noqa: E402

QUESTIONS = [
    ("三个人在桃园发誓同生共死", (1,)),
    ("张飞鞭打督邮", (2,)),
    ("刘关张三人合战吕布", (5,)),
    ("王允让貂蝉离间董卓和吕布", (8,)),
    ("曹操和刘备青梅煮酒谈论天下英雄", (21,)),
    ("关羽过五关斩六将", (27,)),
    ("曹操偷袭乌巢烧毁袁绍的粮草", (30,)),
    ("刘备三顾茅庐拜访诸葛亮", (37, 38)),
    ("赵云在乱军中救出阿斗", (41,)),
    ("蒋干盗书中计", (45,)),
    ("诸葛亮趁大雾用草船借箭", (46,)),
    ("诸葛亮在七星坛借东风", (49,)),
    ("关羽在华容道放走曹操", (50,)),
    ("马超追杀曹操，曹操割须弃袍", (58,)),
    ("庞统在落凤坡中箭身亡", (63,)),
    ("关云长单刀赴会", (66,)),
    ("华佗为关羽刮骨疗毒", (75,)),
    ("陆逊火烧刘备的连营", (84,)),
    ("刘备白帝城临终托孤", (85,)),
    ("诸葛亮七擒孟获", (90,)),
    ("空城计，诸葛亮在城楼上弹琴吓退司马懿", (95,)),
    ("孔明挥泪斩马谡", (96,)),
    ("五丈原诸葛亮病逝", (104,)),
    ("孙皓向晋军投降，三国统一", (120,)),
]


def evaluate(db, book):
    status = pg.status(db, book)
    if status["source"] != 120 or status["remaining"]:
        raise ValueError("expected the complete, indexed 120-chapter edition")
    start = perf_counter()
    rows = []
    for text, expected in QUESTIONS:
        t = perf_counter()
        warnings = []
        trace = {}
        hits = pg.recall(db, book, text, 20, origin=True, warnings=warnings, trace=trace)
        if warnings or len(trace["vector"]) < 20:
            raise RuntimeError("semantic retrieval was unavailable")
        trace["hybrid"] = [r["chapter"] for r in hits]
        rank = {
            mode: next((i for i, n in enumerate(seq[:20], 1) if n in expected), None)
            for mode, seq in trace.items()
        }
        rows.append(
            dict(
                query=text,
                expected=expected,
                rank=rank,
                top5=trace["hybrid"][:5],
                latency_ms=round((perf_counter() - t) * 1000, 1),
            )
        )
    measures = {}
    for mode in ("bm25", "vector", "hybrid"):
        ranks = [r["rank"][mode] for r in rows]
        measures[mode] = {
            f"hit@{k}": sum(1 for rank in ranks if rank and rank <= k) for k in (1, 5, 10, 20)
        }
        measures[mode]["mrr@20"] = round(sum(1 / x for x in ranks if x) / len(rows), 4)
    times = sorted(r["latency_ms"] for r in rows)
    return dict(
        archive=status,
        cases=len(rows),
        seconds=round(perf_counter() - start, 2),
        p95_ms=times[math.ceil(0.95 * len(times)) - 1],
        metrics=measures,
        results=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", default="三国演义")
    args = parser.parse_args()
    if not os.getenv("BGE_DIR"):
        raise SystemExit("BGE_DIR must point to the local BGE-M3 INT8 model")
    with pg.connect() as db:
        data = evaluate(db, args.book)
    print(json.dumps(data, ensure_ascii=False), flush=True)
    if data["metrics"]["hybrid"]["hit@5"] < math.ceil(len(QUESTIONS) * 0.9):
        raise SystemExit("target: 90% hit@5")
