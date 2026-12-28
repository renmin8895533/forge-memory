"""Offline acceptance of the hosted workflow. No provider keys or requests."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import atelier
import model_router as models
import reading
import test_archive
import test_panel
import writing

BOOK = "卷首\n渡口旧闻。\n第001章 潮尺\n林苇把铜哨放在石阶上。\n潮水已经漫过了第三道刻度。\n第002章 雨停\n许砚带来了旧票据。\n"


class Local(unittest.TestCase):
    def test_exact_evidence(self):
        paras = {1: "第一章", 2: "林苇把铜哨放下。", 3: "许砚推开窗。"}
        raw = dict(
            summary="窗开了",
            stakes="风",
            craft="声响",
            turns=[
                dict(pos=3, quote="林苇把铜哨", event="放下"),
                dict(pos=2, quote="船已经沉了", event="凭空"),
            ],
        )
        self.assertEqual(
            atelier.detail(raw, paras)["turns"], [dict(pos=2, quote="林苇把铜哨", event="放下")]
        )
        raw["turns"] = raw["turns"][1:]
        with self.assertRaises(ValueError):
            atelier.detail(raw, paras)

    def test_conflicting_quotes_are_not_guessed(self):
        raw = dict(
            summary="甲", stakes="乙", craft="丙", turns=[dict(quote="船靠岸了", pos=100, event="靠岸")]
        )
        with self.assertRaises(ValueError):
            atelier.detail(raw, {2: "船靠岸了", 9: "船靠岸了"})

    def test_motif_and_scene(self):
        rows = [(1, "第一章 小船", None)] + [
            (i + 2, "潮水漫过了石阶。" * (1 + i % 3), [1, 0] if i < 55 else [0, 1]) for i in range(110)
        ]
        out = reading.extract(rows)
        self.assertTrue(out["dense"])
        self.assertGreater(len(out["beats"]), 1)
        self.assertEqual(out["beats"][0]["start"], 2)
        self.assertEqual(out["beats"][-1]["end"], 111)
        for beat in out["beats"]:
            self.assertIn(beat["quote"], rows[beat["pos"] - 1][1])
        self.assertEqual(reading.extract([])["beats"], [])

    def test_viewpoint_and_overlap(self):
        raw = "潮水漫过第三道石阶，林苇还在等那只迟到的旧木船。"
        stats = atelier.diagnostics(
            raw + "他不知道的是，许砚已死。", raw.replace("，", "。"), "voice", False
        )
        self.assertGreater(stats["overlap"]["percent"], 50)
        self.assertEqual(len(stats["flags"]), 2)
        self.assertEqual(atelier.overlap("甲" * 80, "乙" * 90)["percent"], 0)

    def test_discard_ungrounded_critique(self):
        got = atelier.critique(
            dict(issues=[dict(quote="天已经黑了"), dict(quote="潮水漫过", why="慢", fix="断句")]),
            "潮水漫过石阶。",
        )
        self.assertEqual(got["dropped"], 1)
        self.assertEqual(got["issues"][0]["fix"], "断句")

    def test_route_alias_and_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "routes"
            path.write_text(
                '{"vendor/writer":{"model":"writer","url":"https://api.example/v1/responses","key":"fake"}}'
            )
            path.chmod(0o600)
            with (
                patch.dict(
                    os.environ, FORGE_DSH_MODELS="vendor/writer,desk", FORGE_NATIVE_ROUTES=str(path)
                ),
                patch("model_router.httpx.post") as call,
            ):
                # Only emulate the test credential's POSIX mode on Windows.
                real_stat = Path.stat
                def credential_stat(file, *args, **kwargs):
                    if file == path and os.name == "nt":
                        return type("Stat", (), dict(st_mode=0o100600))()
                    return real_stat(file, *args, **kwargs)
                with patch.object(Path, "stat", credential_stat):
                    self.assertEqual(models.bridge_models(), ["desk"])
                    call.return_value.json.return_value = {
                        "output": [dict(content=[dict(type="output_text", text="ok")])]
                    }
                    self.assertEqual(
                        models.endpoint("WRITE", models.Task("vendor/writer", "system", "message", 50)),
                        "ok",
                    )
                    self.assertEqual(call.call_args.kwargs["json"]["model"], "writer")
                    self.assertFalse(call.call_args.kwargs["json"]["store"])
                    path.write_text(
                        '{"vendor/writer":{"url":"http://remote","key":"fake","model":"writer"}}'
                    )
                    with self.assertRaisesRegex(ValueError, "配置"):
                        models.native_routes()


class Panel(unittest.TestCase):
    setUp = test_panel.PanelTests.setUp
    login = test_panel.PanelTests.login
    post = test_panel.PanelTests.post

    def test_no_implicit_hosted_fees(self):
        self.login()
        for kind in ("refine", "workshop", "serial", "audition", "reconcile", "resume"):
            self.assertEqual(self.post(payload=dict(action=kind, book="渡口")).status_code, 409)
        self.backend.assert_not_called()


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "requires disposable PostgreSQL")
class Hosted(unittest.TestCase):
    setUp = test_archive.NetworkTests.setUp
    post = test_archive.NetworkTests.post
    step = test_archive.NetworkTests.step
    save = test_archive.NetworkTests.save

    def test_chained_ingest(self):
        u = self.post("upload", count=1, index=0, text=BOOK)["upload"]
        d = self.post("preview", upload=u)
        self.post("import", upload=u, digest=d["digest"], auto_outline=True)
        for _ in range(3):
            self.step()
        info = self.post("library")
        self.assertEqual(
            (info["map"]["ready"], info["map"]["chapters"], info["map"]["preface"]), (3, 2, 1)
        )
        self.assertEqual(info["map"]["dense"], 3)
        self.assertEqual(info["budget"]["used"], 0)
        page = self.post("reading", limit=2)
        self.assertEqual(page["next"], 3)
        self.assertEqual(page["items"][1]["title"], "第001章 潮尺")
        self.assertEqual(self.post("reading", query="旧票据")["items"][0]["n"], 3)
        self.assertEqual(self.post("outline")["total"], 0)

    def test_pause_and_upgrade(self):
        self.save(BOOK)
        id = self.post("outline")["job"]
        self.post("pause", job=id)
        self.post("resume", job=id)
        self.step()
        self.assertEqual(self.post("map")["dense"], 0)
        self.post("index")
        self.step()
        self.assertEqual(self.post("outline")["total"], 3)
        self.step()
        self.assertEqual(self.post("status")["outline"]["ready"], 3)
        self.assertEqual(self.post("map")["dense"], 3)

    def test_close_read_excludes_false_evidence(self):
        self.save(BOOK)
        self.post("refine", start=1, status=422)
        self.post("refine", start=1, end=51, status=422)
        self.post("refine", start=2, end=2)
        raw = dict(
            summary="没过",
            stakes="潮水",
            craft="物件暗示",
            turns=[dict(pos=2, quote="虚构引用", event="假说")],
        )
        with patch("model_router.chat", return_value=raw):
            self.step()
        self.assertEqual(self.post("map")["refined"], 0)
        failed = self.post("jobs")["jobs"][0]
        self.assertEqual(failed["status"], "failed")
        self.post("resume", job=failed["id"])
        raw["turns"][0].update(quote="林苇把铜哨", event="放下")
        with patch("model_router.chat", return_value=raw):
            self.step()
        self.assertEqual(self.post("map")["refined"], 1)
        self.assertEqual(self.post("status")["extracted"], 0)
        self.assertEqual(self.post("refine", start=2, end=2)["total"], 0)
        self.assertEqual(writing.reference_voice(self.db, self.book, {2})[0]["craft"], "物件暗示")

    def test_revision_resume(self):
        self.save(BOOK)
        job = self.post("workshop", mode="rewrite", origin=True, start=2, query="晚潮", revise=True)
        first = dict(text="潮水刚刚退下，石阶上还挂着一条鱼。", note="初稿")
        with patch("model_router.chat", side_effect=[first, ValueError("连接中断")]):
            self.step()
        initial = self.post("versions")["items"][0]
        self.assertEqual(initial["stage"], "draft")
        self.post("resume", job=job["job"])
        with patch(
            "model_router.chat",
            side_effect=[dict(keep="鱼", issues=[]), dict(text="潮水退了。", note="改")],
        ) as fake:
            self.step()
            self.assertEqual(fake.call_count, 2)
        finished = self.post("versions")["items"]
        self.assertEqual(len(finished), 2)
        got = self.post("manuscript", key=finished[0]["key"])
        self.assertEqual(got["siblings"]["draft"]["text"], first["text"])
        self.assertEqual(self.post("status")["latest"], 0)
        self.assertIn("铜哨", self.post("chapter", chapter=2)["body"])
        self.post("manuscript", status=404, key="unrelated")

    def test_manual_independent(self):
        self.save(BOOK)
        key = self.post("keep", text="手动修改。")["key"]
        other = self.post("keep", key=key, text="又改了一句。")["key"]
        self.assertEqual(self.post("manuscript", key=other)["source"], "手动修改。")
        self.assertEqual(self.post("manuscript", key=key)["data"]["text"], "手动修改。")
        self.assertEqual(self.post("status")["latest"], 0)
        self.post("workshop", mode="voice", text="上岸", query="上岸", status=422)
        self.post("project", mode="erase", status=422)

    def test_unapproved_stops_before_calls(self):
        self.save(BOOK)
        with patch("hosted.native", return_value=dict(exists=True, approved=[1], saved=[], stamp="ok")):
            self.post("serial", chapter=1, count=2, digest="ok", query="夜渡", status=422)
            self.post("audition", chapter=1, query="夜渡", digest="stale", status=422)
        self.assertEqual(self.post("jobs")["jobs"], [])
        self.assertEqual(self.post("status")["budget"]["used"], 0)
