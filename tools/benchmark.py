"""Exercise an isolated PostgreSQL archive. Optional indexing uses local BGE, never a chat model."""

import argparse
import json
import os
import random
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import archive_pg as pg  # noqa: E402


def manuscript():
    rng = random.Random(42)
    vocab = [chr(0x4E00 + i) for i in range(2000)]
    for n in range(1, 1001):
        marker = {1: "师父离开时留下半块青铜指环", 773: "琉璃灯塔深藏海底", 1000: "旧日盟约终于兑现"}.get(
            n, ""
        )
        # 10 x 200 Chinese letters plus separators in each chapter.
        chunks = [marker + "".join(rng.choices(vocab, k=200 - len(marker)))]
        chunks += ["".join(rng.choices(vocab, k=200)) for _ in range(9)]
        yield f"第{n}章\n" + "\n".join(chunks)


def main(book, vectors):
    if not os.environ.get("FORGE_TEST_DSN"):
        raise SystemExit("FORGE_TEST_DSN must point to a disposable database")
    os.environ["PG_DSN"] = os.environ["FORGE_TEST_DSN"]
    if vectors and not os.environ.get("BGE_DIR"):
        raise SystemExit("Set BGE_DIR for local CPU indexing")
    text = "\n".join(manuscript())
    with pg.connect() as db:
        pg.init(db)
        db.commit()
        start = perf_counter()
        if pg.ingest(db, book, text) != 1000:
            raise RuntimeError("chapter boundary mismatch")
        db.commit()
        print(
            json.dumps({"import_seconds": round(perf_counter() - start, 3), **pg.status(db, book)}),
            flush=True,
        )

        def progress(done):
            if done % 400 == 0:
                print("BGE", done, round(perf_counter() - start, 1), flush=True)

        def check(hybrid):
            for q, n in [("半块青铜指环", 1), ("琉璃灯塔", 773), ("旧日盟约", 1000)]:
                t = perf_counter()
                hit = pg.recall(db, book, q, hybrid=hybrid)[0]
                print(
                    json.dumps(
                        dict(
                            query=q,
                            chapter=hit["chapter"],
                            ranks=hit["ranks"],
                            latency_ms=round((perf_counter() - t) * 1000, 1),
                        ),
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                if hit["chapter"] != n or (hybrid and "vector" not in hit["ranks"]):
                    raise RuntimeError("anchor not retrieved")

        check(False)
        if vectors:
            pg.sync(db, book, progress)
            if pg.status(db, book)["indexed"] != 11000:
                raise RuntimeError("missing vectors")
            check(True)
        print("OK", round(perf_counter() - start, 2), flush=True)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--book", default="bench-2m-v1")
    args.add_argument("--vectors", action="store_true")
    opt = args.parse_args()
    main(opt.book, opt.vectors)
