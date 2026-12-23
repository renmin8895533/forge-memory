import os
import tempfile
import unittest
from unittest.mock import patch

import memory as m
import server


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, BOOK_DB=tmp.name+'/book.sqlite', HYBRID='0'))
        self.db = m.connect()
        self.addCleanup(self.db.close)

    def test_tail(self):
        for n, length in enumerate([1,550,551,599,600,601,1099,1101,5600],1):
            body = ''.join(str(i%10) for i in range(length))
            m.record(self.db,n,body,{})
            self.assertEqual(m.tail(self.db,n),body[-600:])

    def test_retry(self):
        for _ in range(2):
            server.forge_record(1,'远航',{'人物':['青莲']})
            server.forge_note(1,'事件','靠岸')
        self.assertEqual(self.db.execute('SELECT count(*) FROM docs').fetchone()[0],3)
        with self.assertRaises(ValueError):
            server.forge_record(1,'远航',{})
        with self.assertRaises(ValueError):
            server.forge_record(1,'不同正文',{'人物':['青莲']})

    def test_filter(self):
        m.record(self.db,1,'铜铃响起',{'伏笔':['铜铃失踪'],'事件':['铜铃响了']})
        for query in ['铜铃','铃']:
            self.assertEqual(m.search(self.db,query,kind='伏笔'),[(1,'伏笔','铜铃失踪')])
        with self.assertRaises(ValueError):
            m.search(self.db,'铜铃',kind='其他')

    def test_offline(self):
        m.record(self.db,1,'铜铃响起',{})
        os.environ['HYBRID']='1'
        with patch('vectors.sync',side_effect=RuntimeError('secret')):
            result = server.forge_recall('铜铃')
        self.assertIn('BM25',result['warning'])
        self.assertNotIn('secret',result['warning'])
        self.assertEqual(result['hits'][0][0],1)
