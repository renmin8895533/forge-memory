"""Append-only novel memory. One SQLite file per book."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path

KINDS = ('人物', '事件', '伏笔', '世界观')


def tokens(text):
    words = re.findall(r'[一-鿿]+|[a-z0-9]+', text.lower())
    return [t for w in words for t in
            ([w[i:i+2] for i in range(len(w)-1)] if '一' <= w[0] <= '鿿' and len(w)>1 else [w])]


def connect():
    db = sqlite3.connect(os.getenv('BOOK_DB', 'book.sqlite'), timeout=30)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS chapters(n INTEGER PRIMARY KEY, digest TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, n INTEGER, kind TEXT, body TEXT);
    CREATE INDEX IF NOT EXISTS chapter_docs ON docs(n,kind,id);
    CREATE TABLE IF NOT EXISTS receipts(n INTEGER PRIMARY KEY, payload TEXT);
    CREATE VIRTUAL TABLE IF NOT EXISTS idx USING fts5(words);
    """)
    return db


def latest(db):
    return db.execute('SELECT coalesce(max(n),0) FROM chapters').fetchone()[0]


def add(db, n, kind, body):
    key = db.execute('INSERT INTO docs(n,kind,body) VALUES(?,?,?)', (n, kind, body)).lastrowid
    db.execute('INSERT INTO idx(rowid,words) VALUES(?,?)', (key, ' '.join(tokens(body))))


def append(db, n, body, notes):
    body = body.strip()
    if not body or n != latest(db)+1:
        raise ValueError('章节为空或章序错误，应写入第%d章' % (latest(db)+1))
    digest = hashlib.sha256(''.join(body.split()).encode()).hexdigest()
    db.execute('INSERT INTO chapters VALUES(?,?)', (n, digest))
    for start in range(0, len(body), 550):
        add(db, n, '正文', body[start:start+600])
    for kind, values in notes.items():
        if kind not in KINDS or not isinstance(values, list):
            raise ValueError('记忆格式错误')
        for value in values:
            if not isinstance(value, str) or not value.strip():
                raise ValueError('记忆不能为空')
            add(db, n, kind, value.strip())


def ingest(db, text):
    pieces = re.split(r'(?m)(?=^第[零〇一二三四五六七八九十百千万两0-9]+[章回节])', text)
    with db:
        db.execute('BEGIN IMMEDIATE')
        if latest(db):
            raise ValueError('仅可导入空书库')
        for p in pieces:
            if p.strip():
                append(db, latest(db)+1, p, {})
        if not latest(db):
            raise ValueError('原文为空')
    return latest(db)


def record(db, n, body, notes):
    """A retried MCP call must match the entire original request."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        payload = json.dumps([body.strip(), notes], sort_keys=True, ensure_ascii=False)
        signature = hashlib.sha256(payload.encode()).hexdigest()
        previous = db.execute('SELECT payload FROM receipts WHERE n=?', (n,)).fetchone()
        if previous:
            if previous[0] != signature:
                raise ValueError('已有定稿与本次正文或笔记不一致，请先核对章号')
            return n
        append(db, n, body, notes)
        db.execute('INSERT INTO receipts VALUES(?,?)', (n, signature))
        return n


def tail(db, n):
    """Recover 600 trailing characters from v0.1 chunks, including short overlaps."""
    rows = db.execute("SELECT body FROM docs WHERE n=? AND kind='正文' ORDER BY id DESC LIMIT 3",
                      (n,)).fetchall()
    return ''.join(row[0][:550] for row in reversed(rows))[-600:]


def search(db, query, limit=6, hybrid=False, kind=None):
    if not 1 <= limit <= 20 or not query.strip():
        raise ValueError('请输入关键词，条数范围 1–20')
    words = list(dict.fromkeys(tokens(query)))[:64]
    if kind is not None and kind not in (*KINDS, '正文'):
        raise ValueError('未知的记忆类型')
    lists = []
    if words:
        lists.append([r[0] for r in db.execute(
            'SELECT rowid FROM idx WHERE idx MATCH ? '
            'AND (? IS NULL OR rowid IN (SELECT id FROM docs WHERE kind=?)) ORDER BY rank LIMIT 80',
            (' OR '.join('"'+w+'"' for w in words),kind,kind))])
    if len(query.strip()) == 1:
        lists.append([r[0] for r in db.execute(
            'SELECT id FROM docs WHERE instr(body,?) AND (? IS NULL OR kind=?) ORDER BY id DESC LIMIT 80', (query.strip(),kind,kind))])
    if hybrid:
        from vectors import nearest
        hits = nearest(db, query)
        if kind:
            hits = [key for key in hits if db.execute(
                'SELECT 1 FROM docs WHERE id=? AND kind=?', (key,kind)).fetchone()]
        lists.append(hits)
    scores = {}
    for hits in lists:
        for rank, key in enumerate(hits, 1):
            scores[key] = scores.get(key, 0) + 1/(60+rank)
    return [db.execute('SELECT n,kind,body FROM docs WHERE id=?', (key,)).fetchone()
            for key in sorted(scores, key=scores.get, reverse=True)[:limit]]


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('action', choices=['import','search','sync','status'])
    cli.add_argument('value', nargs='?', default='')
    cli.add_argument('--kind', choices=(*KINDS,'正文'))
    cli.add_argument('--hybrid', action='store_true')
    args = cli.parse_args()
    db = connect()
    if args.action == 'import':
        print(ingest(db, Path(args.value).read_text(encoding='utf-8-sig')))
    elif args.action == 'search':
        print(json.dumps(search(db, args.value, hybrid=args.hybrid, kind=args.kind), ensure_ascii=False, indent=2))
    elif args.action == 'sync':
        from vectors import sync
        sync(db)
    else:
        print(latest(db))
