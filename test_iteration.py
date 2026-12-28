"""Closed-book evidence, narrative and accounting regressions, using synthetic text."""
import os
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import archive_pg as pg
import canon
import citations
import entity
import identity_review as review
import meter
import model_router as router
import narrative
import roster
import test_auto
import test_archive


def known(i, target, scope, **extra):
    x=dict(id=str(i),n=i,valid_from=i,subject="同行者",domain="知情",kind="知情",
           detail="记录"+str(i),target=target,scope=scope,state="有效",lane="",confidence="正文")
    return dict(x,**extra)


class Memory(unittest.TestCase):
    def test_attribution_is_not_cooccurrence(self):
        cue = lambda q: entity.address_cue("陈知秋", "陈总", q)
        self.assertTrue(cue("“陈总，醒醒！”\n　“怎么了？”陈知秋抬起了头。"))
        self.assertTrue(cue("许珊对陈知秋轻声喊道：“陈总，等一下！”"))
        self.assertTrue(entity.address_cue("时川", "祭司", "时川是祭司的名字。"))
        self.assertTrue(entity.address_cue("苏华", "青石", "苏华，也就是代号青石的客人。"))
        self.assertFalse(entity.address_cue("时川", "祭司", "时川冒充祭司的名字。"))
        self.assertFalse(cue("“陈总！”“谁呀？”李东说道。陈知秋也抬头了。"))
        self.assertFalse(cue("陈知秋推开门，见陈总一个人在屋里。"))
        self.assertFalse(cue("“陈总，醒醒！”\n“怎么了？”陈知秋的司机回答道。"))
        self.assertFalse(cue("“陈总，醒醒！”\n“怎么了？”陈知秋替身抬起头。"))
        self.assertFalse(cue("“陈总，醒醒！”陈知秋抢先答道：“好。”"))
        self.assertFalse(cue("“陈总，醒醒！”\n“怎么了？”陈知秋的弟弟抬起头。"))
        self.assertFalse(cue("“陈总！”“怎么了？”陈知秋听说有人冒充他。"))
        self.assertFalse(entity.address_cue("陈知秋", "李总", "“李总！”“怎么了？”陈知秋抬头。"))

    def test_context_assignment_does_not_leak(self):
        import lore
        def name(n, person):
            return dict(id=str(n), n=n, origin=True, chapter=n, revision=1, lane="",
                       subject=person, kind="别名", entity_type="人物", target="陈总", detail="称呼",
                       quote="“陈总！”\n“什么事？”"+person+"应声抬起头。")
        rows = [name(1, "陈知秋"), name(2, "陈文俭")]
        indexed = {entity.occurrence(x):dict(n=x["n"], pos=1, lane="", quote=x["quote"], cue="呼名后本人应答")
                   for x in rows}
        view = entity.evaluate("测试", rows, [], addressed=indexed)
        resolved = entity.apply([x.copy() for x in rows], view, graph=True)
        self.assertTrue(all(x.get("context_identity") for x in resolved))
        self.assertTrue(all(x["status"] == "待核" for x in view["decisions"]))
        self.assertNotIn("陈总", lore.build(resolved, 2, 0)["people"]["陈知秋"]["aliases"])
        self.assertIsNot(view["index"]["人物", "陈知秋"], view["index"]["人物", "陈文俭"])
        stale = entity.apply([dict(rows[0], revision=2)], view)
        self.assertTrue(stale[0]["unresolved_identity"])
        veto = dict(op="split", type="人物", left="陈知秋", right="陈总", reason="两个人")
        separated = entity.evaluate("测试", rows, [], [veto], addressed=indexed)
        x = entity.apply([rows[0].copy()], separated, graph=True)[0]
        self.assertTrue(x["identity_excluded"])
        self.assertNotIn("unresolved_identity", x)
        self.assertFalse(lore.build([x], 2, 0)["people"])

    def test_inscription_numbers(self):
        verify = lambda s: narrative.inscription_checks(s, 4)
        self.assertEqual(verify("铜片上刻着两个字：东桥渡。")[0]["reference"]["n"], 4)
        self.assertFalse(verify("铜片上刻着三个字：东桥渡。"))
        self.assertFalse(verify("他说了两个字：“他不来。”"))
        self.assertFalse(verify("她以为纸上写着两个字：东桥渡。"))
        self.assertFalse(verify("木牌上写着两个字：东桥，另外还有个小点。"))

    def test_multiple_reports_and_correction(self):
        a,b,c,d,e=canon.project([known(1,"",""),known(2,"",""),known(3,"渡口封航","已知"),
                   known(4,"医师已死","误信",topic="医师生死"),known(5,"医师还活着","已纠正",topic="医师生死")])
        self.assertEqual([v["validity"] for v in (a,b,c,d,e)],["当前","当前","当前","历史","当前"])
        self.assertTrue(canon.disclosed(e,"同行者"))
        self.assertFalse(canon.disclosed(e,"旁观者"))
        self.assertNotIn("医师已死",str(canon.redact({"摘要":"医师已死"},[a,b,c,d,e],"同行者")))

    def test_separate_reader_and_character(self):
        hidden=known(1,"山洞暗号","已知",audience="保密")
        visible=known(2,"失踪者尚在","未知",audience="已揭露")
        state=canon.project([hidden,visible])
        self.assertFalse(canon.disclosed(hidden,"同行者"))
        self.assertFalse(canon.disclosed(visible,"同行者"))
        self.assertTrue(canon.disclosed(visible,"〔读者〕"))
        obj={"计划":{"细纲":["山洞暗号","失踪者尚在"]},"原文":"山洞暗号"}
        self.assertNotIn("山洞暗号",str(canon.redact(obj,state,"同行者")))
        self.assertNotIn("失踪者尚在",str(canon.redact(obj,state,"同行者")))
        known_elsewhere=known(3,"失踪者尚在","已知",subject="邻人",audience="已揭露")
        self.assertIn("失踪者尚在",str(canon.redact(obj,canon.project([visible,known_elsewhere]),"邻人")))

    def test_invalidation(self):
        r={"left":"船夫","right":"门房","context":[{"n":3}]}
        basis=dict(version=review.BASIS_VERSION,seen={"船夫":["1"],"门房":["2"]},names={"船夫":["船夫","阿舟"],"门房":["门房"]})
        self.assertTrue(review.reusable(r,basis,{"4"},{"4":"市集散了"}))
        self.assertFalse(review.reusable(r,basis,{"4"},{"4":"阿舟另有其人"}))
        for n in ("1","2","3"):
            self.assertFalse(review.reusable(r,basis,{n},{}))
        self.assertEqual(entity.assignment({("人物","掌柜",""):[(4,"乙",4),(1,"甲",99)]},"人物","掌柜",5,""),"甲")

    def test_turns_and_closed_clues(self):
        vols=[dict(chapters=3,arc="借出船票",yields=["不能过河"]),dict(chapters=2,arc="绕路",needs=["不能过河"],yields=["迟到"]),dict(chapters=3,needs=["迟到"]),dict(chapters=1)]
        r=narrative.impact(vols,2,"船票改为两人用")
        self.assertEqual(r["keep"],[4])
        master=dict(levels={"最终结局":"锁定"},sections={"最终结局":"守桥人须拆掉铜桥"})
        self.assertEqual(narrative.locked_sections(master,"铜桥必须保留"),["最终结局"])
        self.assertFalse(narrative.locked_sections(master,"补一段冬夜围炉对白"))
        self.assertEqual([v["first"] for v in r["targets"]],[3,4,6])
        self.assertFalse(narrative.unique("同一句话。同一句话。","同一句话"))
        self.assertEqual(narrative.validate_payoff([{"kind":"回收","detail":"再次提到铜铃"}])[0]["kind"],"发展")
        self.assertEqual(narrative.proof(None,"a",2,"她终于离开了。",["离开"],[dict(n=2,promise="离开",quote="她终于离开了")]),[])
        self.assertEqual(narrative.proof(None,"a",2,"她没走。",["离开"],[dict(n=3,promise="离开",quote="她终于离开了")]),["离开"])

    def test_patch_and_redaction(self):
        body="渔夫看向对岸。帐篷上的白霜还没有化，天光已经亮了。"
        self.assertEqual(narrative.patch_text(body, [dict(old="看向对岸", new="推开柴门")]),
                         body.replace("看向对岸","推开柴门"))
        for edits in ([dict(old="看向对岸",new="他起身"),dict(old="渔夫看向",new="渔夫走向")],
                      [dict(old="起身离开",new="往前走")], [dict(old=body,new="省略")]):
            with self.assertRaises(ValueError):
                narrative.patch_text(body,edits)
        record=known(1,"藏书在井底","已知",topic="井底的信",via="书在井底",audience="保密")
        self.assertNotIn("井底",str(canon.viewpoint(canon.project([record]),"同行者")))

    def test_blind_reader_trials(self):
        from tools import reader_trial as trial
        rows=[dict(id=str(n),genre=str(n//2),before=f"那么旧的树枝也要捡吗？{n}",
                   after=f"老树枝捡来还有什么用？{n}") for n in range(6)]
        key,forms=trial.prepare(rows,3)
        self.assertFalse(trial.tally(key,[])["advance"])
        for i,f in enumerate(forms):
            self.assertNotIn("candidate",f)
            pick=key[f["id"]]["candidate"]
            f["reader"]=str(i)
            for v in f["votes"].values():
                v.update(pick=pick,reason="有疑问",quote=f["text"][pick][:6])
        self.assertTrue(trial.tally(key,forms)["advance"])
        with self.assertRaises(ValueError):
            trial.tally(key,forms+[forms[0]])
        for f in forms:
            f["source"]="模型"
        with self.assertRaises(ValueError):
            trial.tally(key,forms)
        self.assertFalse(trial.tally(key,forms,"模型")["advance"])

    def test_context_budget_and_impact(self):
        rep=dict(sources=[dict(n=i,quote="短"*25) for i in range(6)],risks=[],current=[],
                 strategy={"mode":"compact"},reading=[],history=[],due=[])
        self.assertEqual(len(canon.packet(rep,"auto","WRITE")["核对原文"]),6)
        self.assertEqual(len(canon.packet(rep,"compact","WRITE")["核对原文"]),3)
        rep["sources"]=[dict(n=i,quote="长"*240) for i in range(6)]
        self.assertEqual(len(canon.packet(rep,"auto","WRITE")["核对原文"]),3)
        data=[dict(subject="甲",n=i,lane="",locked=(i==2)) for i in range(1,5)]
        seen=entity.affected(data,dict(op="assign",left="甲",right="乙",at=2,until=2),"",4)
        self.assertEqual((seen["chapters"],seen["locks"]),([2],1))
        self.assertFalse(entity.affected(data,dict(op="assign",left="甲",right="乙",at=2),"稿",4)["count"])

    def test_accounts(self):
        profile=dict(input_price=2,output_price=4,cache_price=.5)
        self.assertEqual(roster.cost(profile,100,20,80),.00016)
        self.assertIsNone(roster.cost({},100,20,0))


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "isolated database")
class Stored(unittest.TestCase):
    setUp=test_auto.Flow.setUp
    post=test_archive.NetworkTests.post

    def test_original_address_across_paragraphs(self):
        import lore
        who, title = "陈晓荷", "陈总"
        def record(n, q, body=None):
            body = body or q
            pg.save(self.db, self.book, n, body, True)
            rev = self.db.execute("select revision from fm_chapter where book=%s and n=%s",
                                  (self.book, n)).fetchone()[0]
            canon.ingest(self.db, self.book, "", n, rev, body, [("original", [
                         dict(kind="别名", entity_type="人物", subject=who, target=title, detail="称呼", quote=q)])])
        q = "“陈总！还走吗？”\n　　“等一会。”陈晓荷抬起头"
        record(1, q, q + "：“那边似乎有人。”")
        record(2, "“陈总，签收。”\n陈晓荷答道：“先放那儿。”")
        record(3, q, q+"\n"+q)
        rows = canon.rows(self.db, self.book, 3, resolve=False)
        anchors = entity.source_addresses(self.db, self.book, 2, rows)
        self.assertEqual([1, 2], sorted(v["n"] for v in anchors.values()))
        self.assertEqual(len(entity.source_addresses(self.db, self.book, 3, rows)), 2)
        self.assertFalse(entity.source_addresses(self.db, self.book, 0, rows))
        view = entity.evaluate(self.book, rows[:1], [], addressed=anchors)
        self.assertEqual(view["decisions"][0]["status"], "本处确认")
        local = entity.apply([dict(rows[0],chapter=1)], view, graph=True)
        self.assertFalse(lore.build(local, 1, 0)["flags"])
        audit = dict(op="review", type="人物", left=title, right=who, verdict="unsure",
                     models=["one","two"], reviews=["same","same"], notes=["", ""],
                     reason="置信不足", expanded=False, evidence=[])
        view = entity.evaluate(self.book, rows[:2], [], [audit], addressed=anchors)
        self.assertIs(view["index"]["人物", who], view["index"]["人物", title])
        self.assertNotIn("unresolved_identity", entity.apply([dict(rows[0])], view)[0])
        audit.update(evidence=[dict(n=2, pos=9, quote="还有另一位陈总。")])
        view = entity.evaluate(self.book, rows[:2], [], [audit], addressed=anchors)
        self.assertEqual(view["decisions"][0]["status"], "待核")

    def test_counts_use_current_revision_and_cutoff(self):
        import novel
        key = "quota-" + self.book
        self.db.execute("insert into fm_lane(id,book,name,mode,cut) values(%s,%s,'量词','new',0)", (key,self.book))
        novel.save(self.db, key, 1, 0, dict(text="青砖后藏有十三枚旧币。"))
        novel.save(self.db, key, 2, 0, dict(text="十三枚金章全在这里。"))
        novel.save(self.db, key, 2, 1, dict(text="金章不见了。"))
        novel.save(self.db, key, 4, 0, dict(text="十三枚金章又出现了。"))
        records = narrative.quantity_context(self.db, key, 3, "十三枚铜币。")
        self.assertEqual([(x["n"],x["count"]) for x in records], [(1,"十三枚")])
        self.assertFalse(narrative.quantity_context(self.db, key, 3, "风从对岸吹来。"))

    def test_job_control_requires_fresh_version(self):
        import jobs
        job = "example-"+self.book
        self.db.execute("insert into fm_job(id,book,kind,params,total) values(%s,%s,'index','{}',1)", (job,self.book))
        self.db.commit()
        prior = jobs.list_jobs(self.db,self.book)[0]["changed"]
        self.db.commit()
        jobs.control(self.db, self.book, job, "pause", expected_changed=prior)
        with self.assertRaisesRegex(ValueError,"已经变化"):
            jobs.control(self.db, self.book, job, "resume", expected_changed=prior)
        now = jobs.list_jobs(self.db,self.book)[0]["changed"]
        self.assertEqual(jobs.control(self.db, self.book, job, "resume", expected_changed=now)["status"], "queued")
        jobs.control(self.db, self.book, job, "pause")
        self.db.commit()

    def test_supplement_obeys_cut(self):
        pg.save(self.db,self.book,1,"集市管事都喊他小易。",True)
        pg.save(self.db,self.book,2,"有人说小易本名许山。",True)
        hits=[dict(origin=True,chapter=n,paragraph=1,text="信封上写着“小易亲启”。")
              for n in range(11,17)]
        res=pg.follow_sources(self.db,(self.book,True,1,1),"收信人真名是什么？",hits)
        self.assertEqual([r["chapter"] for r in res if r["chapter"]<11],[1])
        timings={}
        pg.recall(self.db,self.book,"小易",6,False,origin=True,end=1,timings=timings)
        self.assertIn("lexical_ms",timings)
        self.assertGreaterEqual(timings["retrieval_ms"],timings["fetch_ms"])

    def test_anchors_and_switch(self):
        body="问路人把纸条折起。\n雪又下了。"
        pg.save(self.db,self.book,1,body,True)
        rev=self.db.execute("select revision from fm_chapter where book=%s",(self.book,)).fetchone()[0]
        canon.ingest(self.db,self.book,"",1,rev,body,[("original",[dict(kind="事件",subject="问路人",quote=body,detail="折起纸条")])])
        self.db.commit()
        def change(op,seq,status=200):
            return self.post("notebook",kind="anchors",fact=dict(op=op,seq=seq),status=status)
        self.assertEqual(change("rebuild",0)["counts"]["unique"],1)
        change("disable",0,422)
        c=self.post("chapter",chapter=1,origin=True)
        self.assertEqual(len(c["anchors"][0]["spans"]),2)
        self.assertFalse(citations.chapter(self.db,self.book,1,rev,body+"变"))
        self.assertFalse(citations.chapter(self.db,self.book,1,rev+1,body))
        change("disable",1)
        self.assertEqual(self.post("chapter",chapter=1,origin=True)["anchors"],[])

    def test_replay_and_uncertain(self):
        job=self.book+"-trial"
        task=router.Task("test","system","fiction",256)
        token=meter.begin(job,"test")
        try:
            call=router.reserve(self.book,"PLAN","test",task)
            with self.assertRaises(ValueError):
                router.reserve(self.book,"PLAN","test",task)
            self.db.execute("update fm_calls set outcome='unknown' where id=%s",(call,))
            self.db.commit()
            other=router.Task("test","system","modified group",256)
            with self.assertRaises(meter.Unresolved):
                router.reserve(self.book,"PLAN","test",other)
            self.post("notebook",kind="receipts",fact=dict(id=call,settlement="release"),status=422)
            self.post("notebook",kind="receipts",fact=dict(id=call,settlement="release",confirm=True))
            call=router.reserve(self.book,"PLAN","test",task)
            self.db.execute("update fm_calls set outcome='ok' where id=%s",(call,))
            meter.checkpoint(self.db,call,{"text":"测试结果"})
            self.db.commit()
            meter.begin(job,"test")
            self.assertEqual(router.reserve(self.book,"PLAN","test",task),{"text":"测试结果"})
            self.assertEqual(self.post("canvas",kind="receipts")["total"],2)
        finally:
            meter.CURRENT.reset(token)
