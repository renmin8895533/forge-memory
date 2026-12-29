"""Small deterministic checks for extraction windows, receipts and desktop isolation."""
import json
import os
import subprocess
import unittest
from threading import Thread
from unittest.mock import patch

from psycopg.types.json import Jsonb

import agy_link
import archive_pg as pg
import entity
import model_router as models
import story
import test_archive
import usage_rollup

ALIAS = "antigravity/gemini-test-high"


class Desktop(unittest.TestCase):
    def test_cli_single_event_private_input_and_limits(self):
        task = dict(model=ALIAS, system="只回复对象", prompt="一个换行\n和一句对白")
        result = dict(status="SUCCESS",num_turns=1,response='{"ok":true}',
                      usage=dict(input_tokens=40,output_tokens=6,cache_read_tokens=10))
        def run(cmd, **kwargs):
            self.assertNotIn("一个换行", str(cmd))
            self.assertNotIn("FORGE_TOKEN", kwargs["env"])
            self.assertEqual(cmd[cmd.index("--model")+1],"gemini-test-high")
            with open(cmd[cmd.index("--settings")+1], encoding="utf-8") as file:
                policy = json.load(file)
            self.assertFalse(policy["useG1Credits"])
            self.assertIn("mcp(*)", policy["permissions"]["deny"])
            events = kwargs["input"].splitlines()
            self.assertEqual(len(events),1)
            self.assertIn(task["prompt"],json.loads(events[0])["message"]["content"])
            return subprocess.CompletedProcess(cmd,0,json.dumps(dict(event="result",result=result)).encode(),b"")
        with patch("subprocess.run", side_effect=run) as mock:
            answer, error, usage = agy_link.invoke(task,[ALIAS])
            self.assertTrue(json.loads(answer)["ok"])
            self.assertEqual((error,usage["cache_hits"]),("",10))
            self.assertEqual(agy_link.invoke(dict(task,effort="low"),[ALIAS])[1],"refused")
            self.assertEqual(mock.call_count,1)
        with self.assertRaises(ValueError):
            agy_link.catalog(["antigravity/--model=bad"])

    def test_tools_and_uncertain_results_not_retried(self):
        with patch("subprocess.run",side_effect=subprocess.TimeoutExpired("agy",210)) as run:
            self.assertEqual(agy_link.invoke(dict(system="",prompt="",model=ALIAS),[ALIAS])[1],"timeout")
            self.assertEqual(run.call_count,1)
        for msg,err in [({}, "unconfirmed"), (dict(event="step_update",step_update={"step_type":"tool"}),"unexpected_tool"),
                        (dict(event="init",init={"model":"different"}),"unconfirmed")]:
            proc=subprocess.CompletedProcess([],0,json.dumps(msg).encode(),b"")
            self.assertEqual(agy_link.decode(proc,"selected")[1],err)

    def test_matches_never_reuse_old_names(self):
        scan=entity.PassageMatches()
        for names in ({"林舟","林小舟","小舟"},{"林舟","小舟"},{"林舟","林小舟"}):
            text=[(1,1,"林舟又名林小舟。",""),(2,1,"林舟又名林小舟。","")]
            fresh=list(entity.PassageMatches().read(text,{"人物":names}))
            self.assertEqual(list(scan.read(text,{"人物":names})),fresh)


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "isolated database")
class Incremental(unittest.TestCase):
    setUp=test_archive.NetworkTests.setUp
    post=test_archive.NetworkTests.post

    def add(self, n, facts, origin=True):
        body = "第%d章 "%n + " ".join(x[1] for x in facts)
        cid = pg.save(self.db,self.book,n,body,origin)
        payload = [dict(kind=k,subject=s,detail=s,quote=s,target="") for k,s in facts]
        self.db.execute("update fm_chapter set facts=%s,revision=revision+1 where id=%s",(Jsonb(payload),cid))
        return cid

    def test_rolling_versions_and_future_cut(self):
        window=story.ExtractionWindow(self.book)
        first=self.add(1,[("人物","白禾"),("伏笔","断桥")])
        self.add(2,[("人物","曲达"),("回收","断桥")])
        self.add(3,[("人物","方白"),("伏笔","断桥")])
        self.add(1,[("人物","沈青"),("回收","断桥")],False)
        def check(origin,n):
            old = story._snapshot(self.db,self.book,origin,n)
            view = window.before(self.db,origin,n)
            def profile(graph):
                return [(k,p["aliases"]) for k,p in graph["people"].items()]
            self.assertEqual(profile(view),profile(old))
            self.assertEqual(view["threads"],old["threads"])
            self.assertEqual(story.pending_threads(self.db,self.book,origin,n),
                             [x["setup"]["subject"] for x in old["threads"] if not x["resolution"]])
            return view
        for n in (1,2,3,4,2,4):
            check(True,n)
        check(False,1)
        self.assertNotIn("沈青",check(True,4)["people"])
        self.assertIn("沈青",check(False,2)["people"])
        self.db.execute("update fm_chapter set facts='[]',revision=revision+1 where id=%s",(first,))
        self.assertNotIn("白禾",check(True,4)["people"])

    def test_usage_moving_receipts_and_rollback(self):
        db = self.db
        b = self.book
        call = db.execute("""insert into fm_calls(budget,book,model,role,chapter,started,input_tokens,
            output_tokens,cache_hits,amount,outcome) values(%s,%s,'qa','WRITE',null,now()-interval '2 hours',
            12,4,6,0.1,'started') returning id""",(b,b)).fetchone()[0]
        def page():
            return next(r for r in usage_rollup.page(db,10000,0) if r[0]==b)
        self.assertEqual(page()[17],1)
        self.assertEqual(usage_rollup.refresh(db),0)
        db.execute("insert into fm_call_trace(id,version,paid,settlement) values(%s,'v',1.5,'paid')",(call,))
        row=page()
        self.assertEqual((row[5],row[8],row[9],row[12],row[14]),(16,6,12,"v",1.5))
        db.execute("update fm_call_trace set retry_ok=true where id=%s",(call,))
        self.assertEqual(page()[17],0)
        with db.transaction(force_rollback=True):
            db.execute("update fm_calls set chapter=5, model='test2',outcome='failed' where id=%s",(call,))
            self.assertEqual(page()[1:5],(5,"test2",1,1))
        self.assertEqual(page()[1:5],(None,"qa",1,0))
        db.execute("delete from fm_call_trace where id=%s",(call,))
        self.assertIsNone(page()[12])
        db.execute("delete from fm_calls where id=%s",(call,))
        self.assertFalse(any(r[0]==b for r in usage_rollup.page(db,10000,0)))

    def test_aging_without_writes(self):
        db=self.db
        b=self.book
        db.execute("""insert into fm_calls(budget,book,model,role,outcome,started)
          values(%s,%s,'qa','PLAN','started',now())""",(b,b))
        usage_rollup.refresh(db)
        db.execute("update forge_cost_group set waiting=array[now()-interval '61 minutes'] where bucket->>0=%s",(b,))
        self.assertEqual(next(x for x in usage_rollup.page(db,10000,0) if x[0]==b)[17],1)

    def test_desktop_claim_and_no_fallback(self):
        self.enterContext(patch.object(agy_link,"CATALOG",agy_link.catalog([ALIAS])))
        self.assertEqual(models.relay.claim("dsh",[ALIAS],0),{"disabled":True})
        relay=models.agy_relay
        self.assertTrue(ALIAS in self.post("models")["antigravity"])
        task=models.Task(ALIAS,"system","data",100)
        with patch.object(models,"reserve") as reserve, self.assertRaises(models.ModelError):
            models.send(self.book,"WRITE",task,False,3)
        reserve.assert_not_called()
        results=[]
        thread=Thread(target=lambda:results.append(relay.ask(task,timeout=5)))
        thread.start()
        job=relay.claim("desktop",[ALIAS],timeout=3)
        self.assertEqual(job["model"],ALIAS)
        self.assertFalse(relay.finish("wrong",task.id,"x",""))
        self.assertTrue(relay.finish("desktop",task.id,"{}","",{"input_tokens":50,"cache_hits":28}))
        self.assertFalse(relay.finish("desktop",task.id,"{}",""))
        thread.join(5)
        self.assertEqual(results,["{}"])
        self.assertEqual(task.usage["cached_input_tokens"],28)
