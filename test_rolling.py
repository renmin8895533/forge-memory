"""Regression tests for approval boundaries, resume, and source isolation."""

import json
import unittest
from unittest.mock import patch

import archive_pg as pg
import autowrite
import canon
import novel
import passages
import rolling
import test_auto


def sample(phase, count=None):
    if phase == "master":
        return dict(title="清江", sections=dict.fromkeys(rolling.MASTER, "过江"))
    if phase == "frame":
        return dict(
            volumes=[
                dict(name=k, arc="渡口", chapters=1, words=2300)
                for k in ("失渡", "归来")
            ]
        )
    if phase == "detail":
        return dict(
            卷大纲="登船",
            人物弧线="成长",
            伏笔计划="路费",
            卷末转折="靠岸",
            完成条件="靠岸",
            风险="无",
            stages=[dict.fromkeys(rolling.ARC, "登船")],
            checks=dict.fromkeys(rolling.CHECKS, "通过"),
            blocked=False,
        )
    if phase == "outlines":
        return dict(
            chapters=[dict.fromkeys(rolling.CHAPTER, "登船") for _ in range(count)]
        )
    if phase == "sync":
        return dict(
            changes=[],
            结局可达性="可",
            替代路径="绕行",
            重大变更=False,
            受影响对象="路人",
        )
    if phase == "assess":
        return dict(
            report=dict.fromkeys(rolling.REVIEW, "登船"),
            differences=[
                dict(
                    计划="下船",
                    实际="登船",
                    处置="完成",
                    章序=1,
                    引文="细雪细雪",
                    影响="晚点",
                )
            ],
        )
    if phase == "options":
        return dict(
            options=[
                dict(
                    **dict.fromkeys(rolling.CHOICE, k),
                    评价=k,
                    scores=dict.fromkeys(rolling.SCORES, 8),
                )
                for k in ("开船", "走山路", "留宿")[:count]
            ]
        )
    raise AssertionError(phase)


class Planning(unittest.TestCase):
    setUp = test_auto.Flow.setUp
    post = test_auto.Flow.post
    step = test_auto.Flow.step
    answer = test_auto.Flow.answer

    def test_opening_and_guarded_delegation(self):
        parent = self.book
        for opening in ("pick","delegate"):
            self.book = parent
            data = self.post("create_task",kind="auto",mode="new",query="渡口",
                             fact=dict(words=4600,flow="rolling",evolve="off",
                                       controls=dict(opening=opening,review="key")))
            self.book = data["book"]
            job = data["job"]
            seen=[]
            def planner(role,task):
                if autowrite.INSTRUCTIONS["ideas"] in task.system:
                    return json.dumps(dict(options=[dict(title=t,text=t) for t in
                        ("到山里修桥","在城中卖药","坐船寻找失散的亲属")],recommend=3,why="代价明确"))
                for phase, text in rolling.PROMPTS.items():
                    if text in task.system:
                        payload=json.loads(task.prompt)
                        if phase=="master":
                            seen.append(payload["已选创作方向"]["title"])
                        return json.dumps(sample(phase,payload.get("请求数量")),ensure_ascii=False)
                return self.answer(role,task)
            with patch("model_router.endpoint",side_effect=planner):
                self.step()
                if opening=="pick":
                    self.assertFalse(seen)
                    self.post("resume",job=job,status=422)
                    self.post("create_task",kind="pick",job=job,index=1)
                    self.step()
            self.assertEqual(seen,["在城中卖药" if opening=="pick" else "坐船寻找失散的亲属"])
            state=self.post("canvas",kind="rolling",job=job)["state"]
            self.assertEqual((state["phase"],state["waiting"]),("assess",True))

    def test_author_path(self):
        result = self.post(
            "create_task",
            kind="auto",
            mode="new",
            query="过江",
            fact=dict(
                words=4600, flow="rolling", controls=dict(each=True, manualNext=True)
            ),
        )
        self.book = result["book"]
        job = result["job"]

        def state():
            return self.post("canvas", kind="rolling", job=job)["state"]

        def send(phase, status=200, **extra):
            s = state()
            self.assertEqual((s["phase"], s["waiting"]), (phase, True))
            out = self.post(
                "create_task",
                kind="rolling",
                job=job,
                status=status,
                fact=dict(seq=s["seq"], **extra),
            )
            if out.get("status") == "queued":
                self.step()

        def planner(role, t):
            for k, v in rolling.PROMPTS.items():
                if v in t.system:
                    return json.dumps(
                        sample(k, json.loads(t.prompt).get("请求数量")),
                        ensure_ascii=False,
                    )
            return self.answer(role, t)

        with patch("model_router.endpoint", side_effect=planner):
            self.step()
            draft = state()["draft"]
            draft["sections"]["最终结局"] = "还乡"
            send("master", status=422, draft=draft)
            send("master", draft=draft, confirmImpact=True, note="改为还乡")
            send("frame", action="edit", target="master")
            send("master", action="restore", target="master", version=2)
            send("master")
            send("frame")
            send("detail")
            send("sync")
            send("chapter", action="revise", text="暮雨" * 1150)
            send("chapter")
            self.assertIsNone(state()["draft"]["differences"][0]["段号"])
            send("assess")
            send("next")
            send("options", picks={"主线": 0, "人物": 1, "卷末": 2})
            self.assertEqual(state()["selection"]["方案"]["卷末转折"], "留宿")
            send("detail")
            send("sync")
            send("chapter")
            send("assess")
            self.assertEqual(state()["phase"], "complete")
            self.assertEqual(
                self.post("canvas", kind="auto")["items"][0]["status"], "complete"
            )
            key = self.db.execute(
                "select params->>'key' from fm_job where id=%s", (job,)
            ).fetchone()[0]
            self.assertEqual(novel.leaf(self.db, key, 1)["rev"], 2)
            pages = self.post("canvas", kind="export_auto", job=job)["pages"]
            self.assertEqual(len(pages), 2)
            self.assertEqual(pages[0]["text"], "暮雨" * 1150)
            self.assertNotEqual(
                novel.leaf(self.db, key, 1, 1)["text"],
                novel.leaf(self.db, key, 1)["text"],
            )
            self.assertTrue(passages.recall(self.db, key, 1, "暮雨", ["暮雨"]))
            self.assertFalse(passages.recall(self.db, key, 1, "细雪", ["细雪"]))

    def test_reuse_aligned_units_and_first_hole(self):
        lines = ["渡口边的杏树开花了。", "老车站里传来钟声。", "木桥上蹲着一只猫。"]
        for n, line in enumerate(lines, 1):
            pg.save(self.db, self.book, n, f"第{n}章\n" + line, True)
        self.db.commit()
        calls = []

        def facts(n):
            return dict(
                facts=[
                    dict(
                        kind="事件",
                        subject="小镇",
                        detail=lines[n - 1],
                        quote=lines[n - 1],
                    )
                ]
            )

        def reply(role, task):
            data = json.loads(task.prompt)
            calls.append(data)
            if "chapters" in data:
                return json.dumps(
                    dict(
                        chapters=[
                            dict(n=i, result=facts(1 if i == 2 else i))
                            for i in (1, 2, 3)
                        ]
                    )
                )
            self.assertIn(lines[1], data["text"])
            return json.dumps(facts(2))

        self.post("extract", origin=True, start=1, end=3, fact=dict(parallel=1, pack=3))
        with patch("model_router.endpoint", side_effect=reply):
            self.step()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.post("jobs")["jobs"][0]["params"]["split_calls"], 1)
        self.db.execute(
            "update fm_chapter set facts=null where book=%s and n=2", (self.book,)
        )
        self.db.commit()
        self.assertEqual(
            self.post("status")["pending_extract"]["source"],
            dict(first=2, last=2, count=1),
        )

    def test_interrupt_and_replan_only_unsaved_work(self):
        import jobs
        from threading import Event

        cid = pg.save(self.db, self.book, 1, "第一章 渔火\n陆桥已死。", True)
        self.db.execute(
            "update fm_chapter set facts=%s where id=%s",
            (
                canon.Jsonb(
                    [
                        dict(
                            kind="状态",
                            subject="陆桥",
                            detail="陆桥已死。",
                            quote="陆桥已死。",
                        )
                    ]
                ),
                cid,
            ),
        )
        self.db.commit()
        ref = self.post("canvas", kind="canon", query="陆桥", hybrid=False)["items"][0]
        words = 4600 + len("第一章渔火陆桥已死。")
        j = self.post(
            "create_task",
            kind="auto",
            mode="continue",
            query="过江",
            fact=dict(words=words, cut=1),
        )["job"]
        key = self.db.execute(
            "select params->>'key' from fm_job where id=%s", (j,)
        ).fetchone()[0]
        stop = Event()

        def answer(role, t):
            raw = self.answer(role, t)
            if self.seen[-1] == "project":
                return json.dumps(
                    dict(text="渡河", volumes=[dict(name="一", arc="河口", chapters=2)])
                )
            if role == "WRITE" and self.seen.count("text") == 1:
                stop.set()
            return raw

        def run():
            claimed = jobs.claim(self.db, True)
            self.assertEqual(claimed[0], j)
            jobs.execute(self.db, claimed, stop)

        with patch("model_router.endpoint", side_effect=answer):
            run()
            self.assertEqual(
                self.db.execute(
                    "select done,status from fm_job where id=%s", (j,)
                ).fetchone(),
                (0, "paused"),
            )
            self.assertTrue(rolling.read(self.db, j, "state"))
            stop.clear()
            self.post("resume", job=j)
            original = novel.save

            def save(*args):
                v = original(*args)
                stop.set()
                return v

            with patch.object(novel, "save", side_effect=save):
                run()
            old = novel.leaf(self.db, key, 2)
            self.assertEqual(
                old["rev"],
                1,
                (
                    self.seen,
                    self.db.execute(
                        "select status,error from fm_job where id=%s", (j,)
                    ).fetchone(),
                ),
            )
            self.assertEqual(self.seen.count("text"), 1)
            self.assertEqual(
                self.db.execute(
                    "select done,status from fm_job where id=%s", (j,)
                ).fetchone(),
                (1, "paused"),
            )
            self.post(
                "notebook",
                kind="canon",
                fact=dict(id=ref["id"], op="lock", reason="锁定死亡"),
            )
            self.post("resume", job=j)
            stop.clear()
            run()
            self.assertEqual(novel.leaf(self.db, key, 2), old)
            self.assertEqual(self.seen.count("text"), 2)
            self.assertEqual(self.seen.count("project"), 2)
            self.assertEqual(self.seen.count("volume"), 2)
            self.assertEqual(
                self.db.execute(
                    "select done,status from fm_job where id=%s", (j,)
                ).fetchone(),
                (2, "complete"),
            )

    def test_life_identity_and_evidence_matrix(self):
        from test_canon import row

        dead = row("状态", "陆桥", "陆桥已死。", identity="父", aliases=["陆老爷"])
        names = canon.project(
            [
                dead,
                row(
                    "人物",
                    "陆桥",
                    "陆桥是他的同名儿子。",
                    identity="子",
                    aliases=["小陆"],
                ),
            ]
        )
        tests = [
            (names, "陆老爷走进茶楼。", True),
            (names, "小陆走进茶楼。", False),
            (names, "陆桥走进茶楼。", False),
            (names, "梦见陆老爷走进茶楼。", False),
        ]
        for kind, detail, expected in [
            ("状态", "陆桥已死。", True),
            ("状态", "陆桥当场身亡。", True),
            ("人物", "陆桥看见死亡公路的牌子。", False),
            ("人物", "陆桥假死脱身。", True),
            ("状态", "听说陆桥已死。", False),
            ("人物", "陆桥说起师父身亡。", False),
        ]:
            tests.append(
                (canon.project([row(kind, "陆桥", detail)]), "陆桥推门进来。", expected)
            )
        tests.append(
            (
                canon.project([row("人物", "陆桥", "陆桥假死脱身。")]),
                "假死真相已公开，陆桥走进茶楼。",
                False,
            )
        )
        thread = canon.project([row("伏笔", "镇纸", "镇纸之谜已废弃。")])
        tests.extend(
            [(thread, "众人解开镇纸之谜。", True), (thread, "堂上还摆着镇纸。", False)]
        )
        for facts, line, flag in tests:
            with self.subTest(line=line, state=facts[0]["state"]):
                self.assertEqual(bool(canon.inspect(facts, line)), flag)
        for paras, unique in [
            (["别走。", "别走。"], False),
            (["别走。别走。"], False),
            (["快走。", "别走。"], True),
            (["别", "走。"], False),
        ]:
            r = canon.record(
                dict(kind="事件", subject="渡客", detail="渡客留人", quote="别走。"),
                paras,
                "original",
            )
            self.assertEqual(bool(r.get("pos")), unique)

    def test_review_quotes(self):
        rows=[{"章序":1,"引文":q,"处置":"完成"} for q in ("“桥头落雪”","“桥头落雪渡口风急”","“渡口风急”")]
        rolling.cite(dict(differences=rows),{1:"桥头落雪\n渡口风急\n渡口风急"})
        self.assertEqual([r["段号"] for r in rows],[1,None,None])
        self.assertEqual(rows[0]["引文"],"桥头落雪")

    def test_context_width(self):
        rep = dict(
            risks=[],
            current=[dict(domain="人物", subject=str(i)) for i in range(40)],
            sources=list(range(15)),
            history=[],
            reading=["全书精读"],
            due=[],
        )
        for mode, width in [("excerpt", 0), ("auto", 12), ("memory", 35)]:
            out = canon.packet(rep, mode, "WRITE")
            self.assertEqual(len(out.get("有效事实", [])), width)
        self.assertIn("关联精读", canon.packet(rep, "auto", "PLAN"))
        self.assertNotIn("关联精读", canon.packet(rep, "auto", "REVISE"))
