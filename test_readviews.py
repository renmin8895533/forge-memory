"""Latest interactive reads, chapter cutoffs and queue controls on isolated PostgreSQL."""

import os
import unittest
from unittest.mock import patch

from psycopg.types.json import Jsonb

import archive_pg as pg
import canon
import entity
import readviews
import speed
import test_archive


@unittest.skipUnless(os.getenv("FORGE_TEST_DSN"), "isolated database")
class ReadViews(unittest.TestCase):
    setUp = test_archive.NetworkTests.setUp
    post = test_archive.NetworkTests.post

    def chapter(self, n, name, book=None):
        book = book or self.book
        cid = pg.save(self.db, book, n, name + "在楼下等车。", True)
        facts = [dict(kind="人物", subject=name, detail="等车", quote=name+"在楼下等车。", target="")]
        self.db.execute("update fm_chapter set facts=%s where id=%s", (Jsonb(facts), cid))
        canon.sync(self.db, book, n)
        self.db.commit()
        return cid

    def test_shared_work_page_boundary_correction_and_history(self):
        self.chapter(1, "宁川")
        cid = self.chapter(2, "许叶")
        with patch.object(entity, "resolve", wraps=entity.resolve) as resolve:
            full = self.post("graph")
            calls = resolve.call_count
            self.assertGreater(calls, 0)
            card = self.post("graph", mode="overview")
            self.assertEqual(card["node_count"], 2)
            self.assertNotIn("people", card)
            self.assertEqual(self.post("graph", mode="people", query="宁川")["nodes"], full["nodes"])
            self.assertEqual(self.post("canvas", kind="canon", limit=1)["total"], 2)
            self.post("canvas", kind="entity")
            self.assertEqual(resolve.call_count, calls)
        self.assertEqual(self.post("graph", end=1, origin=True)["nodes"], ["宁川"])
        self.assertEqual(self.post("graph"), full)
        self.db.execute("update fm_chapter set facts='[]', revision=revision+1 where id=%s", (cid,))
        self.db.commit()
        self.assertEqual(self.post("graph")["nodes"], ["宁川"])
        self.assertEqual(self.post("canvas", kind="canon")["total"], 1)
        other = self.book + "2"
        self.chapter(1, "沈果", other)
        self.assertEqual(self.post("graph", book=other)["nodes"], ["沈果"])
        self.assertEqual(self.post("graph")["nodes"], ["宁川"])

    def test_uncommitted_projection_never_published(self):
        self.chapter(1, "何芳")
        with patch.object(readviews.lore, "state", side_effect=ValueError("cancelled")):
            with self.assertRaises(ValueError):
                readviews.snapshot(self.db, self.book, graph=True)
        self.db.rollback()
        self.assertFalse(any(k[-1] == self.book for k in readviews._pool))

    def test_size_derived_counts_and_legacy_rebuild(self):
        text = "  雨\n落\t岸边🌧。"
        cid = pg.save(self.db, self.book, 1, text, True)
        def sizes():
            return self.db.execute("select chars,compact from fm_text_size where chapter=%s", (cid,)).fetchone()
        expected = (len(text), len("雨落岸边🌧。"))
        self.assertEqual(sizes(), expected)
        self.db.execute("delete from fm_text_size where chapter=%s", (cid,))
        self.assertEqual(pg.status(self.db, self.book)["characters"], len(text))
        pg.init(self.db)
        self.assertEqual(sizes(), expected)
        self.assertTrue(self.db.execute("""select (paragraphs,terms) =
              (select count(*),sum(size) from fm_para where chapter=%s)
              from fm_text_size where chapter=%s""", (cid,cid)).fetchone()[0])
        self.db.execute("delete from fm_chapter where id=%s", (cid,))
        self.assertIsNone(sizes())

    def test_no_search_prefetch_in_eco_mode(self):
        with patch.object(speed,"MODE","eco"), patch.object(speed.bge,"prepare") as prepare:
            self.assertFalse(self.post("canvas", kind="prepare_search")["started"])
            prepare.assert_not_called()

    def test_light_queue_with_control_version(self):
        self.db.execute("""insert into fm_job(id,book,kind,params,total,status,done)
            values(%s,%s,'create','{}',5,'paused',3)""", (self.book, self.book))
        self.db.commit()
        page = self.post("canvas", kind="ops", mode="queue")
        self.assertEqual(set(page), {"queue"})
        job = next(x for x in page["queue"] if x["id"] == self.book)
        self.assertEqual(job["changed"], self.post("jobs")["jobs"][0]["changed"])
