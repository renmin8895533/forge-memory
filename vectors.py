"""Optional BGE-M3 endpoint and pgvector cache."""
import json
import os
import math
import urllib.request
import psycopg


def embed(texts):
    headers = {'Content-Type':'application/json'}
    if os.getenv('EMBED_KEY'):
        headers['Authorization'] = 'Bearer '+os.environ['EMBED_KEY']
    payload = {'input':texts, 'model':'BAAI/bge-m3'}
    req = urllib.request.Request(os.environ['EMBED_URL'], json.dumps(payload).encode(), headers)
    with urllib.request.urlopen(req, timeout=120) as r:
        rows = sorted(json.load(r)['data'], key=lambda v:v['index'])
    if [r['index'] for r in rows] != list(range(len(texts))):
        raise ValueError('向量数量或顺序错误')
    for r in rows:
        v = r['embedding']
        if len(v)!=1024 or not all(map(math.isfinite,v)) or not any(v):
            raise ValueError('向量异常')
    return [json.dumps(r['embedding']) for r in rows]


def book(db):
    db.execute('CREATE TABLE IF NOT EXISTS identity_book(id INTEGER PRIMARY KEY, uuid TEXT)')
    db.execute('INSERT OR IGNORE INTO identity_book VALUES(1,hex(randomblob(16)))')
    return db.execute('SELECT uuid FROM identity_book').fetchone()[0]


def sync(db):
    uid = book(db)
    db.commit()
    with psycopg.connect(os.environ['PG_DSN'], connect_timeout=5) as pg:
        pg.execute('CREATE EXTENSION IF NOT EXISTS vector')
        pg.execute('CREATE TABLE IF NOT EXISTS forge_vec(book text, doc bigint, v vector(1024), PRIMARY KEY(book,doc))')
        start = pg.execute('SELECT coalesce(max(doc),0) FROM forge_vec WHERE book=%s',(uid,)).fetchone()[0]
        cur = db.execute('SELECT id,body FROM docs WHERE id>? ORDER BY id',(start,))
        while rows := cur.fetchmany(16):
            vectors = embed([r[1] for r in rows])
            with pg.cursor() as out:
                out.executemany('INSERT INTO forge_vec VALUES(%s,%s,%s::vector) ON CONFLICT DO NOTHING',
                                [(uid,r[0],v) for r,v in zip(rows,vectors)])
            pg.commit()


def nearest(db, query):
    uid = db.execute("SELECT uuid FROM identity_book").fetchone()[0]
    with psycopg.connect(os.environ['PG_DSN'], connect_timeout=5) as pg:
        return [r[0] for r in pg.execute(
            'SELECT doc FROM forge_vec WHERE book=%s ORDER BY v <=> %s::vector LIMIT 80',
            (uid,embed([query])[0]))]
