"""Offline ground truth for continuity, interaction and concurrent writes."""

import json
import os
import threading
import unittest
from datetime import datetime
from unittest.mock import patch

import archive_pg as pg
import autowrite
import canon
import chapter_work
import cn_calendar
import lore
import studio_policy
import test_archive
import test_auto


def row(k, who, detail, n=1, **other):
    r = canon.record(dict(kind=k, subject=who, detail=detail, quote=detail, **other), [detail], "original")
    return dict(r, n=n, valid_from=n, id=canon.ident(who, detail, n), seq=0, lane="")


class LegacyAnchorTests(unittest.TestCase):
    def test_contiguous_only(self):
        body = "前文😀甲\r\n  \r\n乙正文\n丙"
        anchors = canon.SourceAnchors(body, 5)
        quote = "😀甲\r\n  \r\n乙"
        found = anchors.locate(quote, 5)
        self.assertEqual(body[found["start"]:found["end"]], quote)
        self.assertEqual(found["spans"], [
            dict(pos=1, start=2, end=4), dict(pos=2, start=0, end=1)
        ])
        self.assertEqual(anchors.locate("甲丙", 5)["status"], "missing")
        self.assertEqual(anchors.locate(quote, 4)["status"], "stale")

    def test_split_and_overlap(self):
        anchors = canon.SourceAnchors("甲" * 479 + "乙丙", 1)
        self.assertEqual(anchors.locate("甲甲", 1)["status"], "multiple")
        self.assertEqual(anchors.locate("乙丙", 1)["spans"], [
            dict(pos=1, start=479, end=480), dict(pos=2, start=0, end=1)
        ])


class GroundTruth(unittest.TestCase):
    def test_adversarial_pairs(self):
        # Positive + minimally different negative examples for each risk class.
        for r, bad, safe in [
            (row("状态", "陆桥", "陆桥已死。"), "陆桥走进茶楼。", "她想起陆桥走进茶楼的那天。"),
            (row("伏笔", "铜鱼", "铜鱼谜题已废弃。"), "众人解开铜鱼之谜。", "铜鱼一直躺在柜里。"),
            (row("回收", "雨印", "雨印的秘密已揭晓。"), "他们再次揭晓雨印。", "他们提到了雨印。"),
            (
                row("知情", "桑怀", "桑怀尚不知暗号。", target="青花", scope="未知"),
                "桑怀说出暗号青花。",
                "桑怀不知道青花。",
            ),
            (
                row("关系", "罗苹", "罗苹与顾寒决裂。", target="顾寒"),
                "罗苹依然信任顾寒。",
                "罗苹躲开顾寒。",
            ),
            (row("物品", "玉尺", "玉尺已被销毁。"), "他拿起玉尺。", "他想起了玉尺。"),
            (row("物品", "长枪", "长枪转交金山。", owner="金山"), "林墨拔出长枪。", "金山拿起长枪。"),
            (row("能力", "听雷", "听雷已经失效。"), "她施展听雷。", "她不能施展听雷。"),
            (row("债务", "旧约", "旧约已经兑现。"), "两人再次履行旧约。", "他收起旧约。"),
            (row("状态", "桑怀", "桑怀以假死脱身。"), "桑怀走进正厅。", "桑怀的假死只是一场计谋。"),
            (row("地点", "北栈", "北栈已被封锁。"), "北栈畅通无阻。", "北栈的木门紧锁。"),
        ]:
            with self.subTest(case=bad):
                view = canon.project([r])
                found = canon.inspect(view, bad)
                self.assertTrue(found, bad)
                self.assertEqual(found[0]["reference"]["pos"], 1)
                self.assertEqual(found[0]["quote"], bad)
                self.assertFalse(canon.inspect(view, safe))

    def test_clock_alias_and_knowledge(self):
        first = row("事件", "罗苹", "罗苹在西坊。", time="子时", location="西坊", tick=14)
        view = canon.project([first])
        for t, l in [(13, "西坊"), (14, "东门")]:
            new = "罗苹到了" + l + "。"
            claims = [
                dict(kind="事件", subject="罗苹", time="子时", location=l, tick=t, detail=new, quote=new)
            ]
            self.assertTrue(canon.inspect(view, new, claims))
            claims[0]["perspective"] = "回忆"
            self.assertFalse(canon.inspect(view, new, claims))
        v = canon.project(
            [
                row("人物", "桑怀", "桑怀又名小禾。", aliases=["小禾"]),
                row("状态", "桑怀", "桑怀已死。", 2),
                row("状态", "桑怀", "小禾出现在码头。", 3, perspective="回忆"),
            ]
        )
        self.assertTrue(canon.inspect(v, "小禾走进茶楼。"))
        v = canon.project([row("状态", "罗苹", "据说罗苹已死。")])
        self.assertEqual(v[0]["validity"], "待核")
        self.assertFalse(canon.inspect(v, "罗苹走进茶楼。"))
        hidden = canon.project([row("知情", "桑怀", "密语是青花。", target="青花", scope="未知")])
        self.assertNotIn("青花", str(canon.redact({"foo": [["青花"]]}, hidden, "桑怀")))

    def test_life_state_belongs_to_the_subject(self):
        examples = [
            "小余说起死亡公路上的往事。",
            "听闻失踪的渔夫已经回家。",
            "小余说师父失踪百年。",
            "小余眼看罗青身亡。",
            "他一定要活着带信回去。",
            "小余的弟弟死于火灾。",
            "小余差点死在雨里。",
        ]
        for detail in examples:
            with self.subTest(detail=detail):
                self.assertNotEqual(row("人物", "小余", detail)["domain"], "生命")
        for body in ("小余死于火灾。", "小余当场身亡。", "小余已经死亡。", "小余已死。"):
            x = row("人物", "小余", body)
            self.assertEqual((x["state"], x["pending"]), ("死亡", False))
        other = canon.record(
            dict(
                kind="状态",
                subject="小余",
                attribute="生死",
                value="死亡",
                detail="死亡",
                quote="小余说师父已死。",
            ),
            ["小余说师父已死。"],
            "original",
        )
        self.assertTrue(other["pending"])
        self.assertFalse(
            canon.inspect(canon.project([row("关系", "甲乙", "两人决裂。")]), "甲乙依然信任。")
        )

    def test_time_and_state(self):
        v = canon.project(
            [
                row("状态", "纪原", "纪原死于火灾。", tick=100),
                row("状态", "纪原", "纪原仍然活着。", 2, tick=99),
            ]
        )
        self.assertEqual(v[0]["validity"], "当前")
        self.assertEqual(v[1]["validity"], "历史")
        v = canon.project([row("状态", "纪原", "纪原假死。"), row("状态", "纪原", "纪原复活。", 2)])
        self.assertEqual(v[0]["state"], "假死")
        self.assertFalse(canon.inspect(v, "纪原走进茶楼。"))
        self.assertEqual(canon.classify(row("发展", "暗锁", "暗锁仅部分回收。"))[1], "部分回收")
        r = canon.record(
            dict(kind="债务", subject="赔船", detail="承诺赔船", quote="我一定赔你一条船。"),
            ["我一定赔你一条船。"],
            "draft",
        )
        self.assertFalse(r["pending"])
        self.assertEqual(r["state"], "待办")

    def test_compact_changes_and_repeated_evidence(self):
        source = ["她藏好钥匙。", "水落了。", "船头一晃，她藏好钥匙。"]
        change = dict(kind="状态", subject="钥匙", attribute="位置", value="她袖中", quote="她藏好钥匙。")
        repeated = canon.record(change, source, "draft")
        self.assertTrue(repeated["pending"])
        self.assertEqual([x["pos"] for x in repeated["candidates"]], [1, 3])
        self.assertNotIn("pos", repeated)
        self.assertEqual(canon.record(dict(change, pos=3), source, "draft")["start"], 5)
        news = canon.record(
            dict(kind="知情", subject="艄公", scope="未知", target="钥匙位置", quote="水 落了。"),
            source,
            "draft",
        )
        self.assertEqual(news["quote"], "水落了。")
        self.assertTrue(canon.private(news))
        self.assertIsNone(canon.record(dict(kind="知情", subject="艄公"), source, "draft"))
        bad = canon.record(dict(change, quote="水落了。船头一晃"), source, "draft")
        self.assertTrue(bad["pending"])
        self.assertNotIn("pos", bad)

    def test_no_cross_quote(self):
        for q in ["上游。下游", "上游。\n下游"]:
            with self.assertRaises(ValueError):
                lore.recover_quote(q, "他看上游。\n下游寂静。")
        self.assertEqual(lore.recover_quote("下游 寂静", "上游。\n下游寂静。"), "下游寂静")
        with self.assertRaises(ValueError):
            chapter_work.isolate(
                "extract",
                [dict(n=1, payload=dict(text="甲地山崩。")), dict(n=2, payload=dict(text="乙地地震。"))],
                dict(
                    chapters=[
                        dict(
                            n=n,
                            result=dict(
                                facts=[dict(kind="事件", subject="山崩", detail="震动", quote="甲地山崩。")]
                            ),
                        )
                        for n in (1, 2)
                    ]
                ),
            )

    def test_million_words(self):
        vols = [dict(name="卷" + str(i), chapters=50, arc="转折") for i in range(10)]
        v = autowrite.shape({"volumes": vols}, {"remaining": 1200000})
        for n in range(500):
            s = autowrite.segment(v, n)
            self.assertEqual(s["卷序"], 1 + n // 50)
            a, b = s["本组序号"]
            self.assertTrue(a <= n + 1 <= b and b <= s["卷章序"][1])

    def test_calendar(self):
        for d in [
            "2026-02-16",
            "2026-06-19",
            "2026-09-25",
            "2026-10-01",
            "2027-02-05",
            "2027-06-09",
            "2027-09-15",
            "2027-04-05",
            "2026-02-28",
        ]:
            self.assertEqual(
                studio_policy.band(studio_policy.PRESET, datetime.fromisoformat(d + "T10:00+08:00")),
                "低谷",
                d,
            )
        self.assertEqual(
            studio_policy.band(studio_policy.PRESET, datetime.fromisoformat("2026-12-25T10:30+08:00")),
            "高峰",
        )
        for y in range(2025, 2100):
            self.assertIn(cn_calendar.qingming(y).day, (4, 5))


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "disposable database")
class Database(unittest.TestCase):
    setUp = test_auto.Flow.setUp
    post = test_archive.NetworkTests.post
    save = test_archive.NetworkTests.save
    step = test_archive.NetworkTests.step

    def test_confirm_quote_selects_verified_occurrence(self):
        body = "水退了。\n他听见有人说，水退了。"
        canon.ingest(
            self.db,
            self.book,
            "",
            1,
            1,
            body,
            [("original", [dict(kind="事件", subject="渡口", quote="水退了。", detail="退水")])],
        )
        doc = dict(id=canon.ident(self.book, "", 1, 1, 0), op="confirm", reason="核对原段")
        for i in (-1, 2, True, None):
            with self.assertRaises(ValueError):
                canon.decide(self.db, self.book, dict(doc, citation=i))
        ruling = canon.decide(self.db, self.book, dict(doc, citation=1))
        x = canon.rows(self.db, self.book, 1)[0]
        self.assertEqual((x["pos"], x["start"], x["end"]), (2, 7, 11))
        canon.decide(self.db, self.book, dict(doc, op="undo", seq=ruling["seq"]))
        self.assertNotIn("pos", canon.rows(self.db, self.book, 1)[0])

    def test_early_and_author(self):
        for n in range(1, 136):
            body = {
                1: "北山遗下鸦青铜鱼，暗纹仍未解开。",
                121: "乙港的旅人仍在传说铜鱼。",
                135: "禁止越界。",
            }.get(n, "这一天再没有人敲门。")
            cid = pg.save(self.db, self.book, n, body, True)
            if n in (1, 121):
                self.db.execute(
                    "update fm_chapter set facts=%s where id=%s",
                    (
                        canon.Jsonb(
                            [
                                dict(
                                    kind="伏笔" if n == 1 else "发展",
                                    subject="鸦青铜鱼",
                                    quote=body,
                                    detail=body,
                                )
                            ]
                        ),
                        cid,
                    ),
                )
        self.db.commit()
        args = dict(kind="canon", query="鸦青铜鱼", end=134, hybrid=False)
        data = self.post("canvas", **args)
        self.assertTrue(any(x["n"] == 1 for x in data["report"]["sources"]))
        self.assertNotIn("禁止越界", str(data))
        ref = data["items"][-1]
        self.assertEqual(ref["n"], 1)
        doc = dict(id=ref["id"], op="abandon", reason="作者决定废弃")
        r = self.post("notebook", kind="canon", fact=doc)
        self.post("notebook", kind="canon", fact=doc, status=422)
        data = self.post("canvas", text="他解开鸦青铜鱼的谜团。", **args)
        self.assertTrue(data["conflicts"])
        self.assertEqual(data["report"]["current"][0]["state"], "已废弃")
        self.post("notebook", kind="canon", fact=dict(doc, op="undo", seq=r["seq"]))
        self.assertEqual(len(self.post("canvas", **args)["audit"]), 2)
        self.assertFalse(self.post("canvas", text="他解开鸦青铜鱼的谜团。", **args)["conflicts"])

    def test_choose_pauses_then_resumes(self):
        q = self.post(
            "create_task", kind="auto", mode="new", query="重逢", fact={"words": 4600, "flow": "choose"}
        )
        self.book = q["book"]

        def answer(role, t):
            if "备选方案" in t.system or "三个真正不同" in t.system:
                return json.dumps(
                    dict(options=[dict(title="甲", text="一条河"), dict(title="乙", text="两座山")])
                )
            if "长篇主编" in t.system:
                self.assertIn("两座山", t.prompt)
                return json.dumps(
                    dict(title="花", text="总纲", volumes=[dict(name="长卷", chapters=2, arc="失而复得")])
                )
            return test_auto.Flow.answer(self, role, t)

        with patch("model_router.endpoint", side_effect=answer):
            self.step()
            self.assertEqual(self.post("canvas", kind="auto")["items"][0]["status"], "paused")
            self.post("resume", job=q["job"], status=422)
            self.post("create_task", kind="pick", job=q["job"], index=1)
            self.step()
            self.assertEqual(len(self.post("canvas", kind="export_auto", job=q["job"])["pages"]), 2)

    def test_parallel_in_sequence(self):
        for n in range(1, 4):
            pg.save(self.db, self.book, n, f"第{n}章\n第{n}条船靠岸。", True)
        self.db.commit()
        self.post("extract", origin=True, start=1, end=3, fact=dict(parallel=9), status=422)
        self.post("extract", origin=True, start=1, end=3, fact=dict(parallel=3))
        b = threading.Barrier(3, timeout=6)

        def reply(role, task):
            b.wait()
            line = json.loads(task.prompt)["text"].splitlines()[-1]
            return json.dumps(dict(facts=[dict(kind="事件", subject="渡口", detail=line, quote=line)]))

        with patch("model_router.endpoint", side_effect=reply):
            self.step()
        self.assertEqual(self.post("jobs")["jobs"][0]["done"], 3)
        for n, f in self.db.execute("select n,facts from fm_chapter where book=%s", (self.book,)):
            self.assertIn(str(n), f[0]["quote"])
