"""Use a disposable PostgreSQL database, with no external model calls."""

import os
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

import archive_pg as pg
import story
from service import app


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "set FORGE_TEST_DSN to disposable DB")
class PgTests(unittest.TestCase):
    def setUp(self):
        self.book = uuid.uuid4().hex
        self.enterContext(
            patch.dict(
                os.environ,
                PG_DSN=os.environ["FORGE_TEST_DSN"],
                FORGE_TOKEN="a" * 32,
                EXTRACT_URL="mock",
                EXTRACT_MODEL="mock",
                FORGE_WORKER="0",
                CANDIDATES="alpha,beta",
                WRITE_MODEL="alpha",
            )
        )
        self.enterContext(
            patch("archive_pg.encode", side_effect=lambda ts: [str([1] + [0] * 1023)] * len(ts))
        )
        self.client = self.enterContext(TestClient(app))
        self.db = self.enterContext(pg.connect())

    def post(self, action, **kw):
        r = self.client.post(
            "/memory",
            json=dict(book=self.book, action=action, **kw),
            headers={"Authorization": "Bearer " + "a" * 32},
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_scope(self):
        self.assertEqual(
            self.client.post("/memory", json=dict(book=self.book, action="status")).status_code, 401
        )
        pg.ingest(self.db, self.book, "第一章\n长安夜雨\n第二章\n一把铜钥匙")
        self.db.commit()
        self.assertEqual(pg.sync(self.db, self.book), 4)
        self.assertEqual(pg.sync(self.db, self.book), 0)
        self.assertEqual(pg.recall(self.db, self.book, "铜钥匙", hybrid=False)[0]["chapter"], 2)
        self.assertEqual(pg.recall(self.db, self.book + "other", "钥匙"), [])
        self.assertEqual(pg.latest(self.db, self.book), 0)

    def test_thread(self):
        a = dict(kind="伏笔", subject="玉佩", detail="遗失", quote="遗失玉佩")
        b = dict(kind="关系", subject="乙", target="甲", detail="师徒", quote="乙拜甲为师")
        c = dict(kind="回收", subject="玉佩", detail="找回", quote="找回玉佩")
        with patch("story.chat", side_effect=[dict(facts=[a, b]), dict(facts=[c])]):
            for n, body in enumerate(["乙拜甲为师，遗失玉佩。", "他找回玉佩。"], 1):
                self.post("record", chapter=n, text=body)
                self.assertEqual(self.post("record", chapter=n, text=body)["extracted"], 0)
        graph = self.post("graph")
        self.assertEqual(graph["edges"][0]["target"], "甲")
        self.assertEqual(graph["threads"][0]["resolution"]["chapter"], 2)
        with self.assertRaises(ValueError):
            pg.save(self.db, self.book, 4, "跳章")

    def test_evidence(self):
        pg.save(self.db, self.book, 1, "甲独行。")
        self.db.commit()
        with patch(
            "story.chat",
            return_value=dict(facts=[dict(kind="事件", subject="乙", detail="抵达", quote="乙抵达")]),
        ):
            with self.assertRaises(ValueError):
                story.extract_pending(self.db, self.book)
        self.assertEqual(story.state(self.db, self.book)["recent"], [])

    def test_blind(self):
        def model(role, prompt, data, model=None):
            if role == "PLAN":
                return dict(plan="城门")
            return dict(title="长街", content="灯火阑珊", summary="入城", force=True)

        with patch("story.chat", side_effect=model):
            data = self.post("blind", query="入城", brief="过城门")
            self.assertNotIn("alpha", str(data))
            self.assertNotIn("force", str(data))
            self.assertCountEqual(self.post("reveal", query=data["ticket"])["models"], ["alpha", "beta"])
            self.assertEqual(self.post("status")["latest"], 0)
