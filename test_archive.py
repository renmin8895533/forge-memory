"""PostgreSQL + FastAPI integration tests, including recoverable failures. No cloud calls."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import archive_pg as pg
import jobs
import model_router as models
from service import app


def embedded(ts):
    return ["[1," + "0," * 1022 + "0]"] * len(ts)


def extracted(subject, quote, kind="事件", **extra):
    return dict(kind=kind, subject=subject, detail=quote, quote=quote, **extra)


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "set FORGE_TEST_DSN to an isolated PG database")
class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.book = uuid4().hex
        self.token = uuid4().hex
        self.enterContext(
            patch.dict(
                os.environ,
                PG_DSN=os.environ["FORGE_TEST_DSN"],
                FORGE_TOKEN=self.token,
                FORGE_WORKER="0",
                FORGE_CALL_LIMIT="3",
                FORGE_BUDGET_ID=self.book,
                FORGE_DSH_MODELS="",
                CANDIDATES="alpha,beta",
                WRITE_MODEL="alpha",
                EXTRACT_MODEL="test",
                PLAN_MODEL="planner",
                REVIEW_MODEL="auditor",
                FORGE_REVISIONS="2",
                PLAN_URL="https://invalid.example/plan",
                EXTRACT_URL="https://invalid.example/extract",
                REVIEW_URL="https://invalid.example/audit",
                WRITE_URL="https://invalid.example/write",
            )
        )
        self.enterContext(
            patch("model_router.endpoint", side_effect=AssertionError("unexpected live request"))
        )
        self.enterContext(patch("archive_pg.encode", side_effect=embedded))
        self.client = self.enterContext(TestClient(app))
        self.db = self.enterContext(pg.connect())

    def post(self, action, status=200, **kwargs):
        response = self.client.post(
            "/memory",
            json={"action": action, "book": self.book, **kwargs},
            headers={"Authorization": "Bearer " + self.token},
        )
        self.assertEqual(response.status_code, status, response.text[:250])
        return response.json()

    def step(self):
        job = jobs.claim(self.db) or jobs.claim(self.db, True)
        self.assertIsNotNone(job)
        jobs.execute(self.db, job, Event())

    def save(self, text):
        self.assertGreater(pg.ingest(self.db, self.book, text), 0)
        self.db.commit()

    def test_auth_precedes_validation_and_no_echo(self):
        for path in ("/memory", "/bridge/reply", "/bridge/claim", "/health"):
            r = self.client.post(path, json={"api_key": "test-secret"})
            self.assertEqual(401, r.status_code)
            self.assertNotIn("test-secret", r.text)
        self.assertNotIn("private text", str(self.post("unknown", status=422, text="private text")))
        response = self.client.get("/health", headers={"Authorization": "Bearer " + self.token})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["pgvector"])
        self.assertNotIn(self.token, str(self.post("models")))

    def test_immutable_source_and_receipts(self):
        text = "第一回\n林舟入城。\n第二回\n林舟出城。"
        self.save(text)
        self.save(text)
        self.assertEqual(self.post("status")["paragraphs"], 4)
        for other in ("第一回\n林舟入城。\n", text + "尾声", text + "\n第三回\n归来。"):
            with self.assertRaises(ValueError), self.db.transaction():
                pg.ingest(self.db, self.book, other)
        self.assertEqual(self.post("chapter", chapter=2)["body"], "第二回\n林舟出城。")
        self.post("chapter", chapter=99, status=404)
        self.assertEqual(
            self.post("books")["books"].count(
                {"book": self.book, "source": 2, "latest": 0, "characters": len(text)}
            ),
            1,
        )
        pg.save(self.db, self.book, 1, "月亮升起。")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pg.save(self.db, self.book, 2, "月 亮升起。")

    def test_retrieval_range_fallback_isolation(self):
        self.save("第一回\n他捡起玉扣。\n第二回\n夜里玉扣失窃。")
        pg.save(self.db, self.book, 1, "玉扣被找回。")
        self.db.commit()
        got = self.post("recall", query="玉扣", origin=True, start=2, end=2, hybrid=False)
        self.assertEqual({(h["origin"], h["chapter"]) for h in got["hits"]}, {(True, 2)})
        self.assertEqual(len(self.post("recall", query="扣", origin=False, hybrid=False)["hits"]), 1)
        self.assertFalse(self.post("recall", query="玉扣", book=self.book + "x")["hits"])
        with patch("archive_pg.encode", side_effect=RuntimeError("should be redacted")):
            data = self.post("recall", query="玉扣")
            self.assertTrue(data["warnings"])
            self.assertNotIn("redacted", str(data))
            self.assertIn("bm25", data["hits"][0]["ranks"])
        self.post("recall", query="文", start=2, end=1, status=422)

    def test_multi_piece_preview_confirm_and_jobs(self):
        id = self.post("upload", text="第一章\n灯亮了。\n", index=0, count=2)["upload"]
        self.post("preview", upload=id, status=422)
        self.post("upload", text="重复但不同", upload=id, index=0, count=2, status=422)
        self.post("upload", text="第二章\n夜深了。", upload=id, index=1, count=2)
        self.post("preview", book=self.book + "x", upload=id, status=422)
        report = self.post("preview", upload=id)
        self.assertEqual(report["chapters"], 2)
        self.post("import", upload=id, digest="bad", status=422)
        job = self.post("import", upload=id, digest=report["digest"])["job"]
        self.assertEqual(self.post("import", upload=id, digest=report["digest"])["job"], job)
        self.post("index", status=422)
        self.assertEqual(self.post("pause", job=job)["status"], "paused")
        self.post("resume", job=job)
        self.step()
        self.assertEqual(self.post("status")["source"], 2)
        self.step()
        self.assertEqual(self.post("status")["indexed"], 4)
        self.assertEqual(self.post("index")["total"], 0)
        self.post("preview", upload=id, status=422)

    def test_pause_mid_index_and_restart(self):
        self.save("第一章\n" + "\n".join(f"故事第{i}段" for i in range(20)))
        id = self.post("index")["job"]
        job = jobs.claim(self.db)

        def stop(batch):
            self.post("pause", job=id)
            return embedded(batch)

        with patch("archive_pg.encode", side_effect=stop):
            jobs.execute(self.db, job, Event())
        self.assertEqual(self.post("jobs")["jobs"][0]["status"], "paused")
        self.assertEqual(self.post("status")["indexed"], 8)
        self.post("resume", job=id)
        self.step()
        result = self.post("status")
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(result["jobs"][0]["done"], 21)

    def test_model_failure_resume_retains_valid_chunks(self):
        text = "林舟敲门。" + "甲" * 7595 + "深夜离去。"
        self.save(text)
        j = self.post("extract", origin=True, start=1, end=1)

        def model(role, instruction, data):
            if "林舟敲门" in data["text"]:
                return {"facts": [extracted("敲门", "林舟敲门"), extracted("入室", "进门")]}
            raise models.ModelError("interrupt")

        with patch("story.chat", side_effect=model):
            self.step()
        self.assertEqual(self.post("jobs")["jobs"][0]["status"], "failed")
        self.assertEqual(self.post("status")["extracted"], 0)
        self.post("resume", job=j["job"])
        with patch("story.chat", return_value={"facts": [extracted("离去", "深夜离去")]}) as called:
            self.step()
        self.assertEqual(called.call_count, 1)
        self.assertEqual(self.post("timeline")["total"], 2)
        items = self.post("review_queue")["items"]
        self.assertEqual(len(items), 1)
        self.post("edit", origin=True, proposal=items[0]["id"], op="dismiss")
        self.assertFalse(self.post("review_queue")["items"])
        ignored=self.post("review_queue",kind="dismissed")
        self.assertEqual(ignored["counts"]["dismissed"],1)
        self.post("edit",origin=True,proposal=ignored["items"][0]["id"],op="restore")
        self.assertEqual(self.post("review_queue")["items"][0]["id"],items[0]["id"])

    def test_graph_no_spoilers_and_manual_correction(self):
        self.save("第一章\n阿林进城。\n第二章\n阿林离城。")
        for n, detail, value in [(1, "阿林进城", "城里"), (2, "阿林离城", "城外")]:
            f = extracted("阿林", detail, "状态", attribute="地点", value=value)
            self.post("edit", chapter=n, origin=True, fact=f)
        g = self.post("graph", origin=True, end=1)
        self.assertEqual(g["people"]["阿林"]["states"]["地点"]["value"], "城里")
        self.assertEqual(self.post("graph")["people"]["阿林"]["states"]["地点"]["value"], "城外")
        self.assertEqual(self.post("timeline", origin=True, kind="状态", query="离城")["total"], 1)
        self.post("edit", origin=True, fact=extracted("阿林", "不存在"), status=422)
        r = self.post("timeline")["items"][0]
        self.post(
            "edit",
            origin=True,
            op="replace",
            slot=r["slot"],
            revision=r["revision"],
            fact=extracted("入城", "阿林进城"),
        )
        self.post("edit", origin=True, op="remove", slot=r["slot"], revision=r["revision"], status=422)
        self.assertEqual(self.post("status")["extracted"], 0)

    def test_record_recovery_scopes_to_current_chapter(self):
        self.save("第一章\n原著。\n第二章\n完。")
        with patch("story.chat", side_effect=models.ModelError("interrupted")):
            self.post("record", chapter=1, text="月色依旧。", status=422)
        self.assertEqual(self.post("status")["latest"], 1)
        with patch("story.chat", return_value=dict(facts=[extracted("月色", "月色依旧")])) as mock:
            self.assertEqual(self.post("record", chapter=1, text="月色依旧。")["extracted"], 1)
            self.assertEqual(self.post("record", chapter=1, text="月色依旧。")["extracted"], 0)
            self.assertEqual(mock.call_count, 1)
        status = self.post("status")
        self.assertEqual((status["indexed"], status["extracted"]), (1, 1))
        self.post("record", chapter=1, text="被修改。", status=422)

    def test_shared_call_limit_is_atomic(self):
        def try_reserve(i):
            try:
                return models.reserve("book-" + str(i), "PLAN", "test")
            except models.ModelError:
                return None

        with ThreadPoolExecutor(max_workers=6) as workers:
            ok = list(workers.map(try_reserve, range(8)))
        self.assertEqual(sum(x is not None for x in ok), 3)
        self.assertEqual(self.post("models")["budget"], {"limit": 3, "used": 3})
        self.post("probe", role="PLAN", status=422)

    def test_relay_identity_and_redaction(self):
        with patch.dict(os.environ, FORGE_DSH_MODELS="local/model"):
            relay = models.Relay()
            job = models.Task("local/model", "instruction", "prompt", 400)
            outputs = []
            th = Thread(target=lambda: outputs.append(relay.ask(job, timeout=4)), daemon=True)
            th.start()
            self.assertEqual(relay.claim("abc", ["unknown"], 0.1), {"disabled": True})
            item = relay.claim("trusted", ["local/model"], timeout=2)
            self.assertFalse(relay.finish("wrong", item["id"], "compromised", ""))
            self.assertTrue(relay.finish("trusted", item["id"], "ok", ""))
            self.assertFalse(relay.finish("trusted", item["id"], "again", ""))
            th.join(timeout=5)
            self.assertEqual(outputs, ["ok"])
            self.assertFalse(relay.tasks)

    def test_blind_scores_and_route(self):
        with patch(
            "story.chat",
            side_effect=lambda role, *args: (
                {"plan": "桥"}
                if role == "PLAN"
                else dict(title="雨", content="城外一场雨。", summary="过桥。")
            ),
        ):
            res = self.post("blind", query="过桥", brief="从城门走到桥头")
        ticket = res["ticket"]
        self.assertNotIn("alpha", str(res))
        self.post("score", query=ticket, scores=[20, 20], status=422)
        self.post("score", query=ticket, scores=[90, 88], pick=2, status=422)
        ballot = self.post("score", query=ticket, scores=[90, 88])
        self.assertNotIn("models", ballot)
        self.assertEqual(ballot["chosen"], 1)
        self.post("reveal", query=ticket, book=self.book + "x", status=404)
        reveal = self.post("reveal", query=ticket)
        self.post("score", query=ticket, scores=[3, 4], status=422)
        self.post("choose", query=ticket)
        self.assertEqual(self.post("models")["selected"]["WRITE"], reveal["models"][0])
        self.post("configure", routes=dict(WRITE="external"), status=422)
        self.assertEqual(self.post("status")["latest"], 0)

    def test_checkpoints_on_review_and_native_repair(self):
        history = []

        def call(role, instruction, data, model=None):
            history.append(role)
            if role == "PLAN":
                return dict(plan="花开")
            if role == "REVIEW":
                return dict(blocking=["状态冲突"] if history.count(role) == 1 else [])
            return dict(title="花夜", content="一朵花开了。", summary="花开了", force=True)

        args = dict(brief="夜色", query="花开", basis="fixed")
        with patch("story.chat", side_effect=call):
            res = self.post("draft", **args)
            self.assertEqual(res["audit"]["revision"], 1)
            self.assertNotIn("force", res)
            self.assertEqual(self.post("draft", **args), res)
            fixed = self.post("draft", revision=2, feedback="原生门禁退回", **args)
            self.assertEqual(fixed["audit"]["revision"], 2)
        self.assertEqual(history, ["PLAN", "WRITE", "REVIEW", "WRITE", "REVIEW", "WRITE", "REVIEW"])
        self.assertEqual(self.post("status")["latest"], 0)

    def test_fence_and_paid_replay_controls(self):
        info = self.post("begin", query="出城")
        self.post("begin", run=info["run"], status=422)
        self.post("halt", run=info["run"])
        second = self.post("begin", run=info["run"], renew=True)
        self.post("failed", run=info["run"], epoch=info["epoch"], status=422)
        state = self.post("progress", run=info["run"], epoch=second["epoch"])
        self.assertEqual((state["attempt"], state["status"]), (1, "running"))

    def test_derived_card_and_history_with_undo(self):
        self.save("第一章\n顾七得知使团改道。顾七拿走了地图。")
        knowledge = extracted("顾七", "顾七得知使团改道", "知情")
        v = self.post("edit", origin=True, fact=knowledge)["revision"]
        self.post("edit", origin=True, fact=extracted("顾七", "顾七拿走了地图", "物资"))
        first = self.post("card")
        self.assertEqual(len(first["people"][0]["changes"]), 2)
        self.post("edit", origin=True, op="undo", revision=v, status=422)
        self.post("edit", origin=True, op="undo", revision=v + 1)
        self.assertEqual(self.post("card")["people"][0]["changes"][0]["kind"], "知情")
        self.assertEqual(self.post("chapter")["changes"][0]["op"], "undo")
        self.post("edit", origin=True, op="undo", revision=v + 2, status=422)

    def test_only_explicit_desktop_confirmation_consumes_request(self):
        req = self.post("propose", intent={"action": "batch", "query": "雨", "chapter": 1})["id"]
        self.post("propose", intent={"action": "sync"}, status=422)
        self.post("accept", key=req, book="wrong", status=422)
        self.assertEqual(self.post("runs")["requests"][0]["status"], "pending")
        self.assertEqual(self.post("accept", key=req)["payload"]["action"], "batch")
        self.post("accept", key=req, status=422)
        self.post("propose", intent={"action": "record"}, status=422)
        self.assertEqual(self.post("status")["budget"]["used"], 0)
        self.assertFalse(self.post("runs")["runs"])

    def test_private_truth_redacted_for_writer_and_revision(self):
        rule = {"kind": "作者真相", "subject": "身份", "detail": "他是旧王", "phrase": "旧王", "due": 3}
        key = self.post("rule", rule=rule)["id"]
        self.assertEqual(self.post("card")["active"][0]["status"], "暂保密")
        history = []

        def chat(role, instruction, data, model=None):
            history.append(role)
            if role == "PLAN":
                return {"scenes": ["灯灭了"]}
            if role == "REVIEW":
                return {"blocking": [], "observations": {"人物": "符合身份", "extra": "bad"}}
            self.assertNotIn("他是旧王", str(data["author_rules"]))
            return dict(
                title="城楼",
                summary="雨夜",
                content="他是旧王。" if history.count("WRITE") == 1 else "看守点亮了旧灯。",
            )

        with patch("story.chat", side_effect=chat):
            args = dict(brief="过城门", query="雨", basis="v1")
            d = self.post("draft", **args)
            self.assertEqual(d["audit"]["observations"], {"人物": "符合身份"})
            self.assertEqual(history, ["PLAN", "WRITE", "WRITE", "REVIEW"])
            self.post("draft", **args)
            self.assertEqual(len(history), 4)
            self.post("archive_rule", key=key)
            self.post("draft", **args)
            self.assertEqual(history.count("PLAN"), 2)
        self.post("rule", rule={"kind": "禁用表达", "subject": "禁用", "detail": "重复"}, status=422)

    def test_record_receipt_and_disabling_extraction(self):
        self.post("configure", routes={"EXTRACT": "", "CANDIDATES": []})
        with patch("story.chat", side_effect=AssertionError("must not charge")):
            self.post(
                "record",
                text="灰鸽到了。",
                audit=dict(
                    chapter=1, reviewed=True, score=8, chars=5, observations={"规范": "通过"}, revision=1
                ),
            )
            self.post("record", text="灰鸽到了。")
        self.assertEqual(self.post("runs")["receipts"][0]["score"], 8)
        self.assertEqual(self.post("status")["extracted"], 0)
        self.post("extract", start=1, end=1, status=422)

    def test_batch_recovery(self):
        run = self.post("begin", chapter=1, count=500, query="进城")["run"]
        self.post("done", run=run, chapter=1, status=422)
        self.post("begin", chapter=1, count=2, query="冲突", status=422)
        self.post("halt", run=run)
        with patch("story.chat", side_effect=AssertionError("paused batch cannot write")):
            self.post("draft", query="进城", brief="长街", run=run, status=422)
        self.assertEqual(self.post("begin", run=run)["chapter"], 1)
        pg.save(self.db, self.book, 1, "飞鸟掠过。")
        self.db.commit()
        self.assertEqual(self.post("done", run=run, chapter=1)["next"], 2)
        self.post("failed", run=run, chapter=2)
        self.assertEqual(self.post("begin", run=run)["chapter"], 2)
        self.assertEqual(self.post("runs")["runs"][0]["end"], 500)


if __name__ == "__main__":
    unittest.main()
