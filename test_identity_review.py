import unittest
from unittest.mock import patch

import entity
import identity_review as review


class IdentityReview(unittest.TestCase):
    def setUp(self):
        self.pair = dict(
            type="人物", left="方明", right="明哥", evidence=[], against=[]
        )
        self.source = {
            (1, 1): "方明来到街头。",
            (1, 2): "明哥，信到了。",
            (1, 3): "方明收下了信。",
            (502, 2): "明哥回到了街头。",
        }
        self.hits = review.index(self.source, [self.pair])
        self.p = review.packet(self.source, self.hits, self.pair, 1)
        self.v = dict(
            verdict="same",
            confidence=0.97,
            risk=False,
            refs=[1, 2, 3],
            reason="互相印证",
        )

    def test_review(self):
        self.assertEqual(self.p["时间线首章末章出现段数"]["明哥"], [1, 502, 2])
        self.assertEqual(review.decide(self.p, [self.v, self.v])[0], "same")
        for invalid in (
            dict(verdict="different"),
            dict(risk=True),
            dict(confidence=0.8),
            dict(refs=[1, 99]),
            dict(refs=[1, 1]),
            dict(refs=[1, 4]),
        ):
            self.assertEqual(
                review.decide(self.p, [self.v, self.v | invalid])[0], "unsure"
            )
        self.source[1, 2] = "明哥是假扮的。"
        p = review.packet(self.source, self.hits, self.pair, 1)
        self.assertEqual(review.decide(p, [self.v, self.v])[0], "unsure")

    def test_priority(self):
        rows = [
            dict(
                n=1,
                subject="方明",
                kind="别名",
                target="明哥",
                detail="可能别名",
                lane="",
            )
        ]
        rec = dict(
            self.pair,
            op="review",
            models=["A", "B"],
            verdict="same",
            reviews=["same"] * 2,
            notes=["ok"] * 2,
            expanded=False,
            reason="原文",
        )

        def status(*events):
            return entity.evaluate("书", rows, [], events)["decisions"][0]["status"]

        self.assertEqual(status(), "待核")
        self.assertEqual(status(rec), "关联")
        self.assertEqual(status(rec, dict(rec, op="split")), "分离")
        self.assertEqual(status(dict(rec, verdict="different")), "分离")

    def test_mixed_response(self):
        with patch.object(
            review.models, "chat", return_value={"items": [{"id": 1}, {"id": 1}]}
        ):
            with self.assertRaises(ValueError):
                review.ask("a", [self.p, dict(self.p, id=2)])

    def test_context_is_not_identity_evidence(self):
        # An indirect remark is set aside, while the speaker's written name
        # and the immediate question and answer remain independently grounded.
        source = {
            (1, 1): "明哥，我以为那封信丢了。",
            (2, 2): "收件人是方明。",
            (2, 3): "明哥，你本名是方明吗？",
            (2, 4): "方明点头。",
        }

        def packet():
            return review.packet(
                source, review.index(source, [self.pair]), self.pair, 1
            )

        vote = dict(self.v, refs=[1, 2, 3, 4])
        label, why, context = review.judge(packet(), [vote, vote])
        self.assertEqual(label, "same")
        self.assertEqual([x["quote"] for x in context], [source[1, 1]])
        # One usable paragraph, a low-confidence second reading or an
        # explicit impersonation cannot be rescued by discarding a sentence.
        for bad in (dict(refs=[1, 3]), dict(confidence=0.92), dict(risk=True)):
            self.assertEqual(review.judge(packet(), [vote, vote | bad])[0], "unsure")
        source[1, 1] = "方明假扮明哥。"
        self.assertEqual(review.judge(packet(), [vote, vote])[0], "unsure")
        source[1, 1] = "方明与明哥不是同一个人。"
        self.assertEqual(review.judge(packet(), [vote, vote])[0], "unsure")

    def test_name_correction_must_be_explicit_and_corroborated(self):
        src = {(1, 1): "阿原站了起来。", (1, 2): "“我本名是秦沅，大家都以为我叫阿原。”"}
        pair = dict(self.pair, left="阿原", right="秦沅")
        vote = dict(self.v, refs=[1, 2])

        def decide():
            p = review.packet(src, review.index(src, [pair]), pair, 1)
            return review.judge(p, [vote, vote])[0]

        self.assertEqual(decide(), "same")
        src[1, 2] = "我以为阿原就是秦沅。"
        self.assertEqual(decide(), "unsure")
        src[1, 2] = "“我本名是秦沅，大家都以为我叫小陶。”"
        self.assertEqual(decide(), "unsure")
        src[1, 2] = "“我本名是秦沅，大家都以为我叫阿原。”说话的竟是替身。"
        self.assertEqual(decide(), "unsure")

    def test_shared_title_is_released_only_after_independent_proof(self):
        def claim(a, b):
            return dict(
                n=1, subject=a, target=b, kind="别名", lane="", detail="别称待证"
            )

        def approved(a, b):
            return dict(
                self.pair,
                op="review",
                left=a,
                right=b,
                models=["a", "b"],
                verdict="same",
                notes=["a", "b"],
                reviews=["same", "same"],
                expanded=False,
                reason="核对",
            )

        rows = [claim("乙先生", "一号"), claim("甲方", "一号"), claim("甲方", "乙先生")]
        reviews = [approved("乙先生", "一号"), approved("甲方", "一号")]

        def resolve(events):
            return entity.evaluate("书", rows, [], events)

        r = resolve(reviews)
        self.assertFalse(any(x["status"] == "关联" for x in r["decisions"]))
        r = resolve(reviews + [approved("甲方", "乙先生")])
        self.assertTrue(all(x["status"] == "关联" for x in r["decisions"]))
        self.assertEqual(len(r["profiles"]), 1)
        r = resolve(
            reviews
            + [approved("甲方", "乙先生"), dict(approved("甲方", "乙先生"), op="split")]
        )
        self.assertFalse(any(x["status"] == "关联" for x in r["decisions"]))

    def test_shared_owner_rejection_preserves_review(self):
        rows = [
            dict(
                kind="别名",
                subject=name,
                target="掌柜",
                n=n,
                pos=1,
                detail="店中称谓",
                lane="",
                quote=f"{name}又称掌柜。",
            )
            for n, name in enumerate(["方明", "顾川"], 1)
        ]
        rows.append(
            dict(
                kind="人物",
                subject="掌柜",
                n=3,
                pos=1,
                lane="",
                detail="开门",
                quote="掌柜打开了店门。",
            )
        )
        audit = dict(
            type="人物",
            op="review",
            left="方明",
            right="掌柜",
            verdict="unsure",
            models=["a", "b"],
            notes=["共同使用", "不可合并"],
            reviews=["unsure", "unsure"],
            expanded=True,
            evidence=[],
            reason="同名风险",
        )
        result = entity.evaluate("书", rows, [], [audit])
        d = next(d for d in result["decisions"] if "方明" in (d["left"], d["right"]))
        self.assertEqual(d["status"], "待核")
        self.assertEqual(d["review"]["notes"], audit["notes"])

    def test_quoted_words_are_never_replaced_by_model_text(self):
        v = dict(self.v, quote="模型生成的段落", refs=[2, 2, 3])
        self.assertEqual(
            [r["quote"] for r in review.evidence(self.p, v)],
            [self.source[1, 2], self.source[1, 3]],
        )
        self.assertFalse(review.evidence(self.p, dict(v, refs=[False, 2])))
        self.assertFalse(review.evidence(self.p, dict(v, refs=[2, 99])))
