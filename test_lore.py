"""Pure tests for extraction semantics and story continuity. No external models."""

import tempfile
import unittest
from pathlib import Path

import lore
import model_router as models
from manuscript import preview, read_book, split_chapters
from story import parts
from writing import checks, clean, deviation, profile


def fact(kind, subject, detail, quote=None, **extras):
    quote = quote or detail
    return lore.validated(dict(kind=kind, subject=subject, detail=detail, quote=quote, **extras), quote)


def at(item, chapter=1, origin=True):
    return dict(item, origin=origin, chapter=chapter)


class ManuscriptTests(unittest.TestCase):
    def test_gutenberg_heading(self):
        s = "\ufeff 第一回：相遇\r\n起风了\r\n  ## 第二回 雨\r\n桥断了\r\n第一二○回：结局\r\n全文终"
        p = preview(s)
        self.assertEqual(p["chapters"], 3)
        self.assertEqual(p["headings"][2]["title"], "第一二○回：结局")
        self.assertEqual(preview(s.replace("\r\n", "\n")), p)

    def test_prelude_and_no_heading(self):
        self.assertEqual(len(split_chapters("序\n第一章 故事\n第二章 续")), 3)
        self.assertEqual(split_chapters("只是一封信"), ["只是一封信"])
        self.assertEqual(len(split_chapters("Chapter I\nText\nchapter 2\nText")), 2)
        for empty in ("", "\t\n", "abc\0def"):
            with self.assertRaises(ValueError):
                split_chapters(empty)

    def test_encodings(self):
        with tempfile.TemporaryDirectory() as tmp:
            for encoding in ("utf8", "utf-16", "gb18030"):
                f = Path(tmp) / "book.txt"
                f.write_bytes("第一章\n城门".encode(encoding))
                self.assertEqual(read_book(f), "第一章\n城门")

    def test_long_paragraph_preserved(self):
        text = ("落雨\n" + "水" * 25 + "。" + "雾" * 27) * 600
        chunks = list(parts(text))
        self.assertEqual("".join(chunks), text)
        self.assertLessEqual(max(map(len, chunks)), 7600)


class LoreTests(unittest.TestCase):
    def test_verbatim_recovery(self):
        f = lore.validated(
            dict(kind="事件", subject="灯", detail="熄灭", quote="灯,灭了"), "忽然灯， 灭了。"
        )
        self.assertEqual(f["quote"], "灯， 灭了")
        with self.assertRaisesRegex(ValueError, "引文"):
            lore.validated(f,"忽然灯，\n灭了。")
        with self.assertRaisesRegex(ValueError, "引文"):
            lore.validated({**f, "quote": "他点亮了灯"}, "灯，灭了")

    def test_self_reference_is_not_an_alias_conflict(self):
        a = dict(kind="人物", subject="林掌柜", identity="林掌柜")
        b = dict(kind="人物", subject="林苇", aliases=["林掌柜"])
        c = dict(kind="人物", subject="林晚", aliases=["林掌柜"])
        weak = dict(kind="别名", subject="林晚", target="林掌柜",
                    entity_type="人物", unresolved_identity=True)
        resolve, clashes = lore.identities([a,b,weak])
        self.assertEqual((resolve("林掌柜"),clashes),("林苇",[]))
        self.assertEqual(resolve("林掌柜", "林掌柜"), "林苇")
        self.assertEqual(lore.identities([a,b,c])[1][0]["candidates"],sorted(["林苇","林晚"]))
        self.assertTrue(lore.identities([dict(a,locked=True),b])[1])

    def test_names_and_homonyms(self):
        a = fact("人物", "林苇", "林苇乳名阿苇", aliases=["阿苇"])
        b = fact("关系", "阿苇", "许砚是阿苇的兄长", target="许砚")
        c = fact("状态", "阿苇", "阿苇在北闸", attribute="所在", value="北闸")
        graph = lore.build([at(a), at(b), at(c, 2)], 2, 0)
        self.assertEqual(graph["edges"][0]["subject"], "林苇")
        self.assertEqual(graph["people"]["林苇"]["states"]["所在"]["value"], "北闸")
        d = fact("人物", "周苇", "周苇也叫阿苇", aliases=["阿苇"])
        other = lore.build([at(a), at(d), at(b), at(c)], 2, 0)
        self.assertEqual(len(other["ambiguous"]), 1)
        self.assertEqual(other["edges"], [])
        self.assertEqual(len(other["flags"]), 2)
        selected = lore.build([at(a), at(d), at({**b, "identity": "林苇"})], 2, 0)
        self.assertEqual(selected["edges"][0]["subject"], "林苇")

    def test_alias_type_is_not_assumed(self):
        a = fact("别名", "古剑", "古剑又名寒霜", target="寒霜")
        self.assertEqual(lore.build([at(a)], 1, 0)["nodes"], [])
        casting = lore.build([at(a)], 1, 0)
        self.assertEqual(len(casting["flags"]), 1)
        typed = lore.build([at({**a, "entity_type": "物品"})], 1, 0)
        self.assertEqual(typed["entities"]["物品"][0]["subject"], "古剑")
        self.assertFalse(typed["nodes"])
        with self.assertRaisesRegex(ValueError, "共同引文"):
            fact("人物", "林舟", "少年归来", aliases=["小舟"])

    def test_identity_collision_and_evidence(self):
        a = fact("人物", "阿林", "阿林是商人", identity="阿林（商人）")
        b = fact("人物", "阿林", "阿林是医师", identity="阿林（医师）")
        c = fact("关系", "阿林", "阿林师从许七", target="许七", identity="阿林（医师）")
        g = lore.build([at(a), at(b), at(c)], 1, 0)
        self.assertEqual(len(g["nodes"]), 3)
        self.assertEqual(g["edges"][0]["subject"], "阿林（医师）")
        with self.assertRaisesRegex(ValueError, "对象"):
            fact("关系", "甲", "甲看见自己", target="甲")
        with self.assertRaises(ValueError):
            fact("状态", "甲", "甲从长安来", value="长安")

    def test_thread_lifecycle_and_reuse(self):
        setup = fact("伏笔", "玉扣", "玉扣不见了", due=3)
        step = fact("发展", "玉扣", "角落有碎玉")
        end = fact("回收", "玉扣", "她捡起玉扣")
        one = [at(setup), at(step, 2)]
        self.assertEqual(lore.build(one, 2, 0)["threads"][0]["status"], "发展中")
        self.assertTrue(lore.build(one, 3, 1)["threads"][0]["overdue"])
        g = lore.build([*one, at(end, 2, False), at({**setup, "due": 60}, 3, False)], 3, 3)
        self.assertEqual([t["status"] for t in g["threads"]], ["已回收", "已埋设"])
        self.assertFalse(g["threads"][0]["overdue"])
        with self.assertRaisesRegex(ValueError, "伏笔"):
            lore.validated(end, "她捡起玉扣", [])

    def test_relation_history(self):
        first = fact("关系", "孙吴", "吴蜀结盟", target="蜀汉")
        second = fact("关系", "孙吴", "吴蜀决裂", target="蜀汉")
        g = lore.build([at(first), at(second, 50)], 80, 0)
        self.assertEqual(g["edges"][0]["detail"], "吴蜀决裂")
        self.assertEqual(len(g["edges"][0]["history"]), 2)

    def test_style_and_conflict(self):
        source = profile("甲问：“去哪？”乙笑了。\n" * 200)
        self.assertGreater(source["dialogue"], 0)
        self.assertTrue(deviation(source, profile("天" * 400)))
        ctx = {
            "previous_tail": "沿着石阶往前走" * 30,
            "hits": [],
            "people": [{"name": "阿林", "states": {"生死": "已死"}}],
        }
        self.assertTrue(checks({"content": "阿林走进客栈。"}, ctx))
        self.assertFalse(checks({"content": "当年，阿林走进客栈。"}, ctx))
        self.assertTrue(checks({"content": "沿着石阶往前走" * 9}, ctx))
        out = clean(
            dict(title="河边", summary="抄本", content="她留了下来。", force=True, path="novel.json")
        )
        self.assertEqual(set(out), {"title", "summary", "content"})

    def test_parse_model(self):
        fence = chr(96) * 3
        self.assertEqual(models.parse_json(fence + 'json\n{"ok":true}\n' + fence), dict(ok=True))
        for v in ("[]", "null", "。", None):
            with self.assertRaises(models.ModelError):
                models.parse_json(v)


if __name__ == "__main__":
    unittest.main()
