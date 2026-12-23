import os
import random
import sqlite3
import time
import unittest
import memory as m


class TestBook(unittest.TestCase):
    def setUp(self):
        os.environ['BOOK_DB'] = ':memory:'
        self.db = m.connect()
        self.addCleanup(self.db.close)
        m.ingest(self.db,'第一章 海边\n蓝色风铃响起。\n第二章 归来\n林舟回到故乡。')

    def test_search(self):
        self.assertEqual(m.search(self.db,'蓝色风铃')[0][0],1)
        self.assertEqual(m.search(self.db,'舟')[0][0],2)

    def test_atomic(self):
        with self.assertRaises(ValueError), self.db:
            m.append(self.db,3,'月色',{'人物':['林舟'],'错误':[]})
        self.assertEqual(m.latest(self.db),2)
        self.assertFalse(m.search(self.db,'月色'))

    def test_guards(self):
        with self.assertRaises(ValueError), self.db:
            m.append(self.db,4,'跳章',{})
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            m.append(self.db,3,'第一章 海边\n蓝色风铃响起。',{})

    def test_note(self):
        with self.db:
            m.append(self.db,3,'他停下。',{'伏笔':['青铜钥匙']})
        self.assertEqual(m.search(self.db,'钥匙')[0][:2],(3,'伏笔'))

    def test_import(self):
        with self.assertRaises(ValueError):
            m.ingest(self.db,'覆盖')
        self.assertEqual(m.latest(self.db),2)


if __name__=='__main__':
    rng = random.Random(42)
    alphabet = [chr(0x4e00+i) for i in range(1500)]
    chapters = []
    for i in range(1,1001):
        prefix = f'第{i}章' + ('琉璃灯塔' if i==773 else '')
        chapters.append(prefix + ''.join(rng.choices(alphabet,k=2000-len(prefix))))
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['BOOK_DB'] = tmp+'/bench.sqlite'
        db = m.connect()
        t = time.monotonic()
        print(m.ingest(db,'\n'.join(chapters)), time.monotonic()-t)
        t = time.monotonic()
        assert m.search(db,'琉璃灯塔')[0][0] == 773
        print('search ms', (time.monotonic()-t)*1000)
        db.close()
