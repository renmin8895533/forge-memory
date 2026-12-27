"""Authoring, identity, evidence and safety boundaries, using isolated data."""

import unittest
import os
from unittest.mock import patch
import entity
import test_archive
import evolution
import craft
import atelier


class Quality(unittest.TestCase):
    def test_grounding(self):
        dim = evolution.DIM[0]
        diag = dict(
            dimension=dim,
            score=8,
            quote="她把茶杯移到桌边。",
            issue="动作",
            cause="视线",
            advice="留白",
        )
        body = "雨声忽然停了。\n\n" + diag["quote"]
        self.assertEqual(evolution.evidence(body, [diag], [dim])[0]["pos"], 2)
        for bad in [body + body, body.replace("移到", "挪到")]:
            self.assertFalse(evolution.evidence(bad, [diag], [dim]))
        self.assertEqual(craft.choose("auto", {}, "散步")["mode"], "compact")
        self.assertEqual(
            craft.choose(
                "auto",
                dict(until=103, current=[dict(subject="师父", n=3)]),
                "师父回来了",
            )["mode"],
            "memory",
        )
        tests = [
            dict(target=i < 2, gain=1, agreement=True, damage=False, win=True)
            for i in range(4)
        ]
        self.assertEqual(evolution.grade(tests)[0], "ready")
        tests[-1]["damage"] = True
        self.assertEqual(evolution.grade(tests)[0], "rejected")

    def test_author_override_periods_and_counterevidence(self):
        def mention(n, name="馆长"):
            return dict(
                subject=name,
                n=n,
                pos=1,
                kind="人物",
                detail="值班",
                quote=name + "在值班。",
                lane="",
            )

        data = [mention(i) for i in range(1, 6)]
        rules = [
            dict(type="人物", left="馆长", right=name, at=n, op="assign")
            for n, name in ((2, "许清"), (4, "林梅"))
        ]
        r = entity.evaluate("甲", data, [], rules)
        entity.apply(data, r)
        self.assertEqual(
            [v["identity"] for v in data], ["馆长", "许清", "许清", "林梅", "林梅"]
        )
        self.assertEqual(
            data[1]["character_id"], r["index"]["人物", "许清"]["character_id"]
        )
        self.assertTrue(all(v["subject"] == "馆长" for v in data))
        pair = dict(
            mention(1, "林梅"), kind="别名", target="南舟", quote="林梅又名南舟。"
        )
        single = entity.evaluate("甲", [pair], [(1, 1, pair["quote"], "")])
        self.assertEqual(single["decisions"][0]["status"], "待核")
        evidence = [pair, mention(2, "南舟")]
        verified = entity.evaluate("甲", evidence, [])
        self.assertEqual(verified["decisions"][0]["status"], "关联")
        for bad in (
            "南舟是林梅的克隆体。",
            "林梅假扮南舟。",
            "林梅和南舟不是同一个人。",
        ):
            res = entity.evaluate("甲", evidence, [(3, 1, bad, "")])
            self.assertIsNot(res["index"]["人物", "林梅"], res["index"]["人物", "南舟"])
        r = entity.grade(verified, [dict(left="林梅", right="无名", same=False)])
        self.assertFalse(r["results"][0]["correct"])
        self.assertIsNone(r["metrics"]["错误合并率"])

    def test_alias_cannot_override_an_author_split(self):
        data = [
            dict(subject=k, n=n + 1, pos=1, kind="人物", detail=k, quote=k + "到场了。")
            for n, k in enumerate(["南舟", "小舟", "舟舟"])
        ]
        commands = [
            dict(type="人物", left=a, right=b, op=op, reason="核对")
            for a, b, op in (
                ("南舟", "小舟", "merge"),
                ("小舟", "舟舟", "merge"),
                ("南舟", "舟舟", "split"),
            )
        ]
        r = entity.evaluate("乙", data, [], commands)
        self.assertIsNot(r["index"]["人物", "南舟"], r["index"]["人物", "舟舟"])

    def test_revision_evidence(self):
        text = "她把茶杯移到桌边。"
        diag = dict(
            dimension=evolution.DIM[0],
            quote=text,
            score=8,
            issue="动作",
            cause="视线",
            advice="留白",
        )
        checked = evolution.evidence(text, [diag], evolution.DIM)
        self.assertEqual(
            evolution.final_evidence(text, checked, [], revised=False), checked
        )
        self.assertFalse(
            evolution.final_evidence("门外起了风。", checked, [], revised=True)
        )
        with self.assertRaises(ValueError):
            evolution.validate_reviewers(dict(REVIEW="r", CHIEF="r", WRITE="w"))


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "requires isolated postgres")
class Workbench(unittest.TestCase):
    post = test_archive.NetworkTests.post
    save = test_archive.NetworkTests.save
    setUp = test_archive.NetworkTests.setUp

    def test_identity(self):
        self.save("第一章 茶\n林梅拿起了杯子。\n第二章 店\n许清出了门。")

        def act(seq, op, **p):
            return self.post(
                "notebook", kind="entity", fact=dict(seq=seq, op=op, reason="核对", **p)
            )["seq"]

        names = dict(left="林梅", right="许清")
        a = act(0, "merge", **names)
        b = act(a, "split", **names)
        c = act(b, "undo", previous=b)
        r = self.post("canvas", kind="entity")
        self.assertEqual(r["seq"], c)
        self.assertEqual(r["audit_count"], 3)
        self.assertEqual(r["decisions"][0]["status"], "关联")
        self.assertEqual(self.post("canvas", kind="directory", origin=True)["total"], 2)

    def test_reread_and_routes(self):
        self.save("第一章 茶\n林梅拿起了杯子。\n第二章 店\n许清出了门。")
        self.db.execute(
            "insert into fm_close_read(chapter,data) select id,'{}'::jsonb from fm_chapter where book=%s and n=1",
            (self.book,),
        )
        self.db.commit()
        self.assertEqual(self.post("status")["pending_refine"]["first"], 2)
        self.assertIn("REFINE", self.post("models")["options"])
        self.assertEqual(len(atelier.todo(self.db, self.book, 1, 2, True, "new")), 2)
        self.assertFalse(atelier.todo(self.db, self.book, 1, 1))
        r = self.post("canvas", kind="ops")
        self.assertLessEqual(len(r["costs"]), 10)
        self.post("notebook", kind="evolution", fact=dict(op="profile", style="简短"))
        self.assertEqual(
            self.post("canvas", kind="evolution")["profile"]["style"], "简短"
        )

    def test_isolated_skill_gate_publish_and_rollback(self):
        db = self.db
        selection = evolution.dispatch(db, self.book, "追逐战斗", library={})
        scene = selection["scene"]
        dim = evolution.DIM[5]
        sk = scene + "-" + dim
        sample = dict(
            dimension=dim,
            quote="他越过最后一道栏杆。",
            score=6,
            issue="动作含混",
            cause="空间",
            advice="写清落点",
            pos=1,
            start=0,
        )

        def note(n, sel):
            evolution.record(
                db, self.book, "work", n, 1, "一", sel, [sample], dict(person="许清")
            )

        note(1, selection)
        self.assertFalse(
            db.execute(
                "select 1 from fm_skill_version where book=%s", (self.book,)
            ).fetchone()
        )
        note(2, selection)
        with self.assertRaises(ValueError):
            evolution.publish(db, self.book, sk, 1)
        self.assertFalse(evolution.current(db, self.book, sk))

        def respond(role, guide, inputs, **kwargs):
            if "案例" in inputs:
                return dict(
                    root_cause="动作关系缺少交代",
                    instructions="交代动作后物体的落点",
                    exclusions="保留必要的留白",
                    change_log="只关注动作结果",
                )
            if role == "WRITE":
                return dict(
                    text=("他落在雨棚上。" if inputs["技巧"] else "他跳了过去。")
                    + "雨声"
                    + "滴答" * 50
                )

            def vote(t):
                return dict(
                    score=9 if t.startswith("他落") else 7,
                    damage=False,
                    quote=t.split("。")[0],
                    reason="依据动作是否落地",
                )

            return {k: vote(inputs[k]) for k in ("甲", "乙")}

        with (
            patch(
                "model_router.selected",
                return_value=dict(WRITE="w", CHIEF="c", REVIEW="r"),
            ),
            patch("model_router.chat", side_effect=respond) as call,
        ):
            evolution.exercise(
                db,
                self.book,
                "trial-" + self.book,
                dict(skill_id=sk, version=1),
                lambda _: None,
            )
            self.assertEqual(call.call_count, 17)
        self.assertFalse(evolution.current(db, self.book, sk))
        evolution.publish(db, self.book, sk, 1)
        fresh = evolution.dispatch(db, self.book, "追逐战斗", library={})
        self.assertTrue(any(v["layer"] == "L4" for v in fresh["skills"]))
        self.assertFalse(
            any(
                v["layer"] == "L4"
                for v in evolution.dispatch(
                    db, self.book + "乙", "追逐战斗", library={}
                )["skills"]
            )
        )
        note(3, fresh)
        self.assertTrue(evolution.current(db, self.book, sk))
        note(4, fresh)
        self.assertFalse(evolution.current(db, self.book, sk))
        self.assertFalse(
            db.execute("select 1 from fm_canon where book=%s", (self.book,)).fetchone()
        )
