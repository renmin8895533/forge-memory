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


def search(db, query, limit=6, hybrid=False):
    if not 1 <= limit <= 20 or not query.strip():
        raise ValueError('请输入关键词，条数范围 1–20')
    words = list(dict.fromkeys(tokens(query)))[:64]
    lists = []
    if words:
        lists.append([r[0] for r in db.execute(
            'SELECT rowid FROM idx WHERE idx MATCH ? ORDER BY rank LIMIT 80',
            (' OR '.join('"'+w+'"' for w in words),))])
    if len(query.strip()) == 1:
        lists.append([r[0] for r in db.execute(
            'SELECT id FROM docs WHERE instr(body,?) ORDER BY id DESC LIMIT 80', (query.strip(),))])
    if hybrid:
        from vectors import nearest
        lists.append(nearest(db, query))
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
    cli.add_argument('--hybrid', action='store_true')
    args = cli.parse_args()
    db = connect()
    if args.action == 'import':
        print(ingest(db, Path(args.value).read_text(encoding='utf-8-sig')))
    elif args.action == 'search':
        print(json.dumps(search(db, args.value, hybrid=args.hybrid), ensure_ascii=False, indent=2))
    elif args.action == 'sync':
        from vectors import sync
        sync(db)
    else:
        print(latest(db))
