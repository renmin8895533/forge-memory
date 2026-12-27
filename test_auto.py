import json
import os
import unittest
from threading import Event
from datetime import datetime
from unittest.mock import patch

import autowrite
import jobs
import model_router
import novel
import studio_policy as policy
import test_archive


class Utilities(unittest.TestCase):
    def test_gemini_stream(self):
        import provider_store as providers

        def feed(body):
            return providers.response_stream(
                providers.httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)
            )

        raw = 'data: {"type":"response.output_text.delta","delta":"终稿"}\n\n'
        self.assertEqual(feed(raw).status_code, 502)
        self.assertEqual(feed(raw + 'data: {"type":"response.failed"}\n').status_code, 502)
        data = feed(
            raw + 'data: {"type":"response.completed","response":{"usage":{"input_tokens":2}}}\n'
        ).json()
        self.assertEqual(data["output"][0]["content"][0]["text"], "终稿")
        self.assertEqual(data["usage"]["input_tokens"], 2)

    def test_prefix_and_usage(self):
        pair = {"goal": "动态", "original": ["甲", "乙"], "n": 1, "rules": ["约束"]}
        result = policy.stable(pair)
        self.assertEqual(result, pair)
        self.assertEqual(list(result)[:2], ["rules", "original"])
        self.assertEqual(policy.cached({"input_tokens_details": {"cached_tokens": 0}}, 20), 0)
        self.assertEqual(policy.cached({"prompt_cache_hit_tokens": 100}, 200), 100)
        self.assertIsNone(policy.cached({"cached_tokens": 500}, 200))

    def test_tariff(self):
        def band(rule, s):
            return policy.band(
                policy.normalize(rule), datetime.fromisoformat(s).replace(tzinfo=policy.BEIJING)
            )

        self.assertEqual(band(policy.PRESET, "2026-12-25T12:00"), "低谷")
        self.assertEqual(band(policy.PRESET, "2026-12-25T14:00"), "高峰")
        rule = dict(mode="valley", days=[5], windows=[["22:30", "05:10"]], notify=True)
        self.assertEqual(band(rule, "2026-12-26T05:09"), "低谷")
        self.assertEqual(band(rule, "2026-12-26T05:10"), "高峰")
        self.assertEqual(band(dict(rule, busy=["2026-12-26"]), "2026-12-26T04:00"), "高峰")
        with self.assertRaises(ValueError):
            policy.normalize(dict(rule, days=[]))
        self.assertEqual(band(policy.FLAT, "2026-12-26T10:00"), "平时")


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "isolated database only")
class Flow(unittest.TestCase):
    post = test_archive.NetworkTests.post
    step = test_archive.NetworkTests.step
    save = test_archive.NetworkTests.save

    def setUp(self):
        test_archive.NetworkTests.setUp(self)
        self.enterContext(patch.dict(os.environ, FORGE_CALL_LIMIT=""))
        self.seen = []

    def answer(self, role, task):
        s = next(k for k, v in autowrite.INSTRUCTIONS.items() if v in task.system)
        self.seen.append(s)
        self.assertNotIn("禁止越界", task.prompt)
        obj = dict(
            title="暗河", text="这就是代价。", memory="过桥费已付", threads="余款", fix=True, ok=True
        )
        if s in ("text", "repair"):
            obj["text"] = ("细雨" if s == "text" else "细雪") * 1150
        return json.dumps(obj)

    def test_shutdown_during_resume_keeps_completed_count(self):
        job = self.book + "-resume"
        self.db.execute(
            """insert into fm_job(id,book,kind,params,total,status,done)
            values(%s,%s,'create','{}',5,'running',3)""", (job, self.book)
        )
        stopping = Event()
        stopping.set()
        jobs.execute(self.db, (job, self.book, "create", {}, 3, 5), stopping)
        row = self.db.execute("select status,done from fm_job where id=%s", (job,)).fetchone()
        self.assertEqual(row, ("paused", 3))

    def test_new_book(self):
        start = self.post(
            "create_task", kind="auto", mode="new", query="最终没人认出他", fact={"words": 4600}
        )
        self.book = start["book"]
        with patch("model_router.endpoint", side_effect=self.answer):
            self.step()
        data = self.post("canvas", kind="auto")["items"][0]
        self.assertEqual(
            (data["status"], data["done"], data["detail"]["written"]), ("complete", 2, 4600), data
        )
        self.assertEqual(self.seen.count("volume"), 1)
        leaf = novel.leaf(self.db, start["key"], 2)
        self.assertFalse(leaf["approved"])
        self.assertIn("细雪", leaf["text"])
        self.assertIn(self.book, [b["book"] for b in self.post("books")["books"]])

    def test_resume_and_cutoff(self):
        self.save("第一章 雨\n衣衫湿透。\n第二章 禁止越界\n后文不得读取。")
        n = autowrite.sources(self.db, self.book, 1)[1]
        self.post(
            "create_task",
            kind="auto",
            mode="continue",
            query="还债",
            fact={"words": n + 120, "cut": 1},
            status=422,
        )
        task = self.post(
            "create_task", kind="auto", mode="continue", query="还债", fact={"words": 2300 + n, "cut": 1}
        )

        def fail_once(role, t):
            if role == "WRITE":
                raise ValueError("模拟中断")
            return self.answer(role, t)

        with patch("model_router.endpoint", side_effect=fail_once):
            self.step()
        self.assertEqual(self.post("canvas", kind="auto")["items"][0]["status"], "failed")
        self.post("resume", job=task["job"])
        with patch("model_router.endpoint", side_effect=self.answer):
            self.step()
        self.assertEqual(self.seen.count("project"), 1)
        self.assertEqual(self.post("canvas", kind="auto")["items"][0]["status"], "complete")
        self.assertIn("禁止越界", novel.source(self.db, self.book, 2))

    def test_resume_notices_follow_actual_role(self):
        def names(**doc):
            return [x["alias"] for x in policy.reminders(self.db, self.book, doc)]

        job = self.book + "-paused"
        self.db.execute(
            """insert into fm_job(id,book,kind,params,total,status)
            values(%s,%s,'extract','{}',10,'failed')""",
            (job, self.book),
        )
        policy.put(self.db, "tariff.alpha", policy.PRESET)
        policy.put(self.db, "tariff.old", dict(policy.FLAT, notify=True))
        routes = dict(EXTRACT="sol", READER="alpha", WRITE="alpha", PLAN="astra")
        with (
            patch.object(policy, "deep_models", return_value={"alpha": {}, "old": {}}),
            patch.object(model_router, "choices", return_value=routes),
            patch("roster.load", return_value={"fallback": {"sol": "alpha"}}),
        ):
            self.assertEqual(names(action="resume", job=job, kind="judge"), [])
            self.assertEqual(names(action="resume", job="missing"), [])
            self.assertEqual(names(action="index"), [])
            self.assertEqual(names(action="create_task", kind="auto", flow="choose"), [])
            self.assertEqual(names(action="create_task", kind="auto", flow="auto"), ["alpha"])
            self.assertEqual(names(action="probe", model="old"), [])
            self.assertEqual(names(action="workshop", mode="plan"), [])
            routes["EXTRACT"] = "alpha"
            self.assertEqual(names(action="resume", job=job), ["alpha"])
            self.assertEqual(names(action="refine"), ["alpha"])
            self.db.execute("update fm_job set kind='index' where id=%s", (job,))
            self.assertEqual(names(action="resume", job=job), [])
            self.db.execute("update fm_job set kind='refine',status='paused' where id=%s", (job,))
            self.assertEqual(names(action="resume", job=job), ["alpha"])
            self.assertEqual(policy.reminders(self.db, "other", dict(action="resume", job=job)), [])
            policy.put(self.db, "tariff.alpha", dict(policy.PRESET, notify=False))
            self.assertEqual(names(action="resume", job=job), [])
            self.assertFalse(policy.normalize(dict(policy.FLAT, notify=True))["notify"])

    def test_notify_switch(self):
        with patch.object(
            policy, "deep_models", return_value={"alpha": {"name": "test", "model": "deepseek"}}
        ):
            for state in (True, False):
                self.post(
                    "notebook",
                    kind="tariffs",
                    fact=dict(alias="alpha", rule=dict(policy.PRESET, notify=state)),
                )
                self.assertEqual(
                    bool(
                        self.post("canvas", kind="notices", fact={"action": "probe", "model": "alpha"})[
                            "items"
                        ]
                    ),
                    state,
                )
