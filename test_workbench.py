"""Focused offline release checks. Only run against an isolated PostgreSQL database."""

import base64
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import model_router
import test_archive
import vault

TEXT = """第一章 纸鸢
因为梭子断了，阿净只好买了一碗茶。她拔出短剑。
第二章 渡口
铜钥匙早已落进了井底。
第三章 山外
那枚贝壳里藏着未拆的信。
"""


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "use a disposable database")
class Acceptance(unittest.TestCase):
    setUp = test_archive.NetworkTests.setUp
    post = test_archive.NetworkTests.post
    step = test_archive.NetworkTests.step
    save = test_archive.NetworkTests.save

    def run_task(self, kind, **data):
        job = self.post("create_task", kind=kind, **data)["job"]
        self.step()
        record = self.db.execute("select status,error from fm_job where id=%s", (job,)).fetchone()
        self.assertEqual(record, ("complete", ""))
        return job

    def test_study_and_snapshot(self):
        self.save(TEXT)
        self.post("notebook", kind="schedule", mode="lens")
        self.step()
        page = self.post("canvas", kind="study", query="交锋")
        self.assertEqual((page["done"], page["samples"][0]["n"]), (3, 1))
        self.assertEqual(len(page["phases"]), 3)
        self.assertGreaterEqual(len(self.post("canvas", kind="skills")["items"]), 14)
        self.post("notebook", kind="mark", origin=True, chapter=1, offset=2, text="重读")
        self.assertEqual(self.post("canvas", kind="marks")["items"][0]["note"], "重读")
        self.assertTrue(self.post("canvas", kind="audit", text="他感到十分困惑。")["issues"])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, FORGE_SNAPSHOTS=folder, FORGE_PROJECTS=folder + "/empty"),
        ):
            vault.snapshot(self.db)
            self.assertTrue(self.post("canvas", kind="ops")["snapshots"])
            manifest = json.loads(next(Path(folder).glob("*.json")).read_bytes())
            self.assertIn("fm_lens", manifest["tables"])

    def test_roles_and_forks(self):
        self.save(TEXT)
        k = self.post("notebook", kind="fork", mode="parallel", start=2, query="转身")["key"]
        self.post("notebook", kind="rule", mode="book", text="保留问句")
        self.post(
            "configure",
            routes={"REVISE": "alpha"},
            fact={
                "daily": 9,
                "profiles": {
                    "alpha": {
                        "context": 64000,
                        "output": 1024,
                        "effort": "high",
                        "input_price": 2,
                        "output_price": 3,
                    }
                },
            },
        )
        seen = []

        def reply(role, task):
            seen.append((role, task))
            task.usage = {"input_tokens": 100, "output_tokens": 60}
            return '{"text":"他不再回头。","memory":"断梭"}'

        with patch.dict(os.environ, FORGE_CALL_LIMIT="20"), patch("model_router.endpoint", side_effect=reply):
            self.run_task("draft", key=k, chapter=2, revision=0, mode="max")
        self.assertEqual(len(seen), 8)
        for role, t in seen:
            self.assertNotIn("铜钥匙", t.prompt)
            self.assertNotIn("贝壳", t.prompt)
            self.assertIn("保留问句", t.prompt)
            if role in ("WRITE", "REVISE"):
                self.assertEqual(t.settings["effort"], "high")
                self.assertEqual(t.max_tokens, 1024)
        leaf = self.post("canvas", kind="branch", key=k, chapter=2)["leaf"]
        self.assertEqual(leaf["memory"], "断梭")
        data = dict(
            kind="save", key=k, chapter=2, revision=1, text="他用手摸了摸衣袖。", fact={"approved": True}
        )
        self.assertTrue(self.post("notebook", **data)["suggest"])
        self.post("notebook", **data, status=422)
        with ZipFile(io.BytesIO(base64.b64decode(self.post("canvas", kind="epub", key=k)["data"]))) as z:
            self.assertIn("衣袖", z.read("c2.xhtml").decode())
        self.assertTrue(self.post("canvas", kind="ops")["costs"])

    def test_holdout_and_judge(self):
        self.save(TEXT)

        def draft(role, task):
            self.assertNotIn("铜钥匙", task.prompt)
            self.assertNotIn("贝壳", task.prompt)
            return '{"text":"风过松林。"}'

        with patch("model_router.endpoint", side_effect=draft):
            key = self.run_task("exam", chapter=2)

        def exam():
            return self.post("canvas", kind="exams", key=key)["exam"]

        self.assertNotIn("labels", exam())
        self.assertEqual(len(exam()["entries"]), 3)
        self.post("create_task", kind="judge", chapter=3, key=key, status=422)
        scores = [[7] * 10] * 3
        with patch("model_router.endpoint", return_value=json.dumps(dict(ratings=scores, note="ok"))):
            self.run_task("judge", chapter=2, key=key)
        self.assertNotIn("judge", exam())
        self.post("notebook", kind="score", key=key, fact={"ratings": scores})
        self.assertEqual(exam()["judge"]["scores"][0]["total"], 70)
        self.assertIn("原著", exam()["labels"])

    def test_admission(self):
        self.post(
            "configure",
            fact={"daily_cost": 0.001, "profiles": {"alpha": {"input_price": 10, "output_price": 10}}},
        )
        with model_router.routing(self.db, self.book), self.assertRaisesRegex(ValueError, "预算"):
            model_router.chat("WRITE", "创作", {"note": "空"})
        self.assertEqual(self.post("models")["budget"]["used"], 0)
