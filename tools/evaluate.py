"""Measure paragraph retrieval on a user-provided set of chapter references."""

import argparse
import json
import math
import os
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import archive_pg as pg  # noqa: E402


def evaluate(db, book, questions):
    status = pg.status(db, book)
    if not status["source"] or status["remaining"]:
        raise ValueError("index the complete book first")
    if not isinstance(questions, list) or not questions:
        raise ValueError("supply at least one [query, [chapter, ...]] entry")
    for item in questions:
        if not (
            isinstance(item, list)
            and len(item) == 2
            and isinstance(item[0], str)
            and item[0].strip()
            and isinstance(item[1], list)
            and item[1]
            and all(type(n) is int and n >= 0 for n in item[1])
        ):
            raise ValueError("expected [query, [chapter, ...]]")
    start = perf_counter()
    rows = []
    for text, expected in questions:
        t = perf_counter()
        warnings = []
        trace, timings = {}, {}
        hits = pg.recall(db, book, text, 20, origin=True, warnings=warnings, trace=trace, timings=timings)
        if warnings or not trace.get("vector"):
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
                covered6=len(set(expected) & set(trace["hybrid"][:6])),
                timings_ms=timings,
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
        p95_stages_ms={k:sorted(r["timings_ms"].get(k,0) for r in rows)[math.ceil(.95*len(rows))-1]
                       for k in sorted({k for r in rows for k in r["timings_ms"]})},
        coverage6=sum(r["covered6"] for r in rows)/sum(len(set(r["expected"])) for r in rows),
        metrics=measures,
        results=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", required=True)
    parser.add_argument("--cases", type=Path, required=True)
    args = parser.parse_args()
    if not os.getenv("BGE_DIR"):
        raise SystemExit("BGE_DIR must point to the local BGE-M3 INT8 model")
    with pg.connect() as db:
        data = evaluate(db, args.book, json.loads(args.cases.read_text("utf-8-sig")))
    print(json.dumps(data, ensure_ascii=False), flush=True)
    if data["metrics"]["hybrid"]["hit@5"] < math.ceil(data["cases"] * 0.9):
        raise SystemExit("target: 90% hit@5")
