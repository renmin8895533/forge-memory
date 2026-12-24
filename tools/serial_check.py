"""Long-run acceptance: real API + PostgreSQL, deterministic model and vector doubles."""

import os
import sys
from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_archive import NetworkTests, extracted  # noqa: E402


def exercise(count):
    if not os.getenv("FORGE_TEST_DSN") or not 1 <= count <= 1000:
        raise SystemExit("Set FORGE_TEST_DSN to a disposable database, count 1 to 1000")
    suite = NetworkTests()
    start = monotonic()
    calls = []
    try:
        suite.setUp()
        api = suite.post

        def answer(role, prompt, data, model=None):
            calls.append(role)
            if role == "PLAN":
                return {"scenes": ["留灯"]}
            if role == "REVIEW":
                return {"blocking": []}
            if role == "WRITE":
                n = data["chapter"]
                if n > 1 and str(n - 1) + "号" not in data["previous_tail"]:
                    raise AssertionError("missing chapter tail")
                return dict(title="留灯", summary="守夜", content=f"阿林点亮了第{n}号灯。")
            if role == "EXTRACT":
                return {"facts": [extracted("阿林", data["text"])]}
            raise AssertionError(role)

        goal = "每天亮一盏新灯"
        first = api("begin", query=goal, chapter=1, count=count)
        run = first["run"]
        epoch = first["epoch"]
        with patch("story.chat", side_effect=answer):
            for n in range(1, count + 1):
                args = dict(run=run, epoch=epoch, chapter=n, query=goal, brief=f"点亮第{n}号灯")
                draft = api("draft", **args)
                if n % 100 == 0:
                    api("halt", run=run)
                    second = api("begin", run=run)
                    epoch = second["epoch"]
                    api("draft", **args, status=422)
                    args["epoch"] = epoch
                    suite.assertEqual(draft, api("draft", **args))
                text = draft["content"]
                api("record", chapter=n, text=text)
                if n % 75 == 0:
                    api("failed", run=run, epoch=epoch, chapter=n)
                    epoch = api("begin", run=run)["epoch"]
                    suite.assertEqual(api("record", chapter=n, text=text)["extracted"], 0)
                result = api("done", run=run, epoch=epoch, chapter=n)
                suite.assertEqual(result["next"], n + 1)
                if n % 50 == 0:
                    print(n, "chapters", round(monotonic() - start, 2), "seconds", flush=True)
        suite.assertEqual(result["status"], "complete")
        suite.assertEqual(len(calls), count * 4)
        status = api("status")
        for field in ("latest", "indexed", "extracted"):
            suite.assertEqual(status[field], count)
        suite.assertEqual(status["budget"]["used"], 0)
        print(
            "OK",
            count,
            "sequential chapters,",
            len(calls),
            "simulated requests, 0 paid,",
            round(monotonic() - start, 2),
            "seconds",
        )
    finally:
        suite.doCleanups()


if __name__ == "__main__":
    arg = ArgumentParser()
    arg.add_argument("--count", type=int, default=500)
    exercise(arg.parse_args().count)
