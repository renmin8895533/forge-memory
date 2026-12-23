"""PostgreSQL source of truth for the network service."""
import json
import os
import re
from collections import Counter
from pathlib import Path

import psycopg
from memory import tokens


def connect():
    return psycopg.connect(os.environ['PG_DSN'], connect_timeout=5)


def init(db):
    db.execute("""
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE TABLE IF NOT EXISTS fm_chapter(
      id bigserial PRIMARY KEY, book text NOT NULL, origin boolean NOT NULL,
      n integer NOT NULL CHECK(n>0), body text NOT NULL, facts jsonb,
      UNIQUE(book,origin,n));
    CREATE TABLE IF NOT EXISTS fm_para(
      id bigserial PRIMARY KEY, chapter bigint REFERENCES fm_chapter ON DELETE CASCADE,
      pos integer NOT NULL, body text NOT NULL, size integer NOT NULL,
      embedding vector(1024), UNIQUE(chapter,pos));
    CREATE TABLE IF NOT EXISTS fm_word(
      term text, para bigint REFERENCES fm_para ON DELETE CASCADE,
      freq integer NOT NULL, PRIMARY KEY(term,para));
    CREATE INDEX IF NOT EXISTS fm_word_doc ON fm_word(para);
    """)


def latest(db, book):
    return db.execute('SELECT coalesce(max(n),0) FROM fm_chapter WHERE book=%s AND NOT origin',
                      (book,)).fetchone()[0]


def save(db, book, n, text, origin=False):
    if not book.strip() or not text.strip():
        raise ValueError('empty chapter or book')
    db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (book,))
    old = db.execute('SELECT id,body FROM fm_chapter WHERE book=%s AND origin=%s AND n=%s',
                     (book,origin,n)).fetchone()
    if old:
        if old[1] != text:
            raise ValueError('chapter changed; automatic replacement disabled')
        return old[0]
    if not origin and n != latest(db,book)+1:
        raise ValueError('non-sequential chapter')
    cid = db.execute('INSERT INTO fm_chapter(book,origin,n,body) VALUES(%s,%s,%s,%s) RETURNING id',
                     (book,origin,n,text)).fetchone()[0]
    counts = []
    for pos,line in enumerate(text.splitlines(),1):
        for start in range(0,len(line),480):
            part = line[start:start+480].strip()
            if part:
                terms = Counter(tokens(part))
                pid = db.execute('INSERT INTO fm_para(chapter,pos,body,size) VALUES(%s,%s,%s,%s) RETURNING id',
                                 (cid,len(counts)+1,part,sum(terms.values()))).fetchone()[0]
                counts.append((pid,terms))
    with db.cursor().copy('COPY fm_word(term,para,freq) FROM STDIN') as copy:
        for pid,terms in counts:
            for word,freq in terms.items():
                copy.write_row((word,pid,freq))
    return cid


def ingest(db, book, text):
    parts = re.split(r'(?m)(?=^(?:#+[ \t]*)?第[零〇一二三四五六七八九十百千万两0-9]+[章回节])',text)
    chapters = [x for x in parts if x.strip()]
    if not chapters:
        raise ValueError('empty manuscript')
    for n,body in enumerate(chapters,1):
        save(db,book,n,body,True)
    return len(chapters)


def encode(texts):
    if os.getenv('BGE_DIR'):
        from bge import encode as local
        return [json.dumps(v) for v in local(texts)]
    from vectors import embed
    return embed(texts)


def sync(db,book):
    done = 0
    while True:
        rows = db.execute('''SELECT p.id,p.body FROM fm_para p JOIN fm_chapter c ON p.chapter=c.id
          WHERE c.book=%s AND p.embedding IS NULL ORDER BY p.id LIMIT 8''',(book,)).fetchall()
        db.commit()
        if not rows:
            return done
        vec = encode([x[1] for x in rows])
        for (pid,_),v in zip(rows,vec,strict=True):
            db.execute('UPDATE fm_para SET embedding=%s::vector WHERE id=%s AND embedding IS NULL',(v,pid))
        db.commit()
        done += len(rows)


def recall(db, book, query, limit=6, hybrid=True):
    if not query.strip() or not 1 <= limit <= 20:
        raise ValueError('invalid query')
    # BM25 with k1=1.2 and b=0.75, document = one paragraph.
    words = list(dict.fromkeys(tokens(query)))[:96]
    lexical = db.execute("""
      WITH corpus AS MATERIALIZED (
        SELECT p.id,p.size FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter WHERE book=%s
      ), stats AS (SELECT count(*) AS total,greatest(avg(size),1) AS av FROM corpus),
      matches AS (SELECT id,size,freq,count(*) OVER (PARTITION BY term) AS df
        FROM corpus JOIN fm_word ON para=id WHERE term=ANY(%s))
      SELECT id FROM matches CROSS JOIN stats GROUP BY id
      ORDER BY sum(ln(1+(total-df+0.5)/(df+0.5))*freq*2.2/
                    (freq+1.2*(0.25+0.75*size/av))) DESC,id LIMIT 60
      """,(book,words)).fetchall()
    semantic = []
    if hybrid:
        vec = encode([query])[0]
        semantic = db.execute('''SELECT p.id FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter
          WHERE c.book=%s AND p.embedding IS NOT NULL ORDER BY p.embedding <=> %s::vector,p.id LIMIT 60''',
                              (book,vec)).fetchall()
    scores = Counter()
    positions = {}
    for name,hits in [('bm25',lexical),('vector',semantic)]:
        for rank,(pid,) in enumerate(hits,1):
            scores[pid] += (1.6 if name=='vector' else 1.0)/(4+rank)
            positions.setdefault(pid,{})[name] = rank
    result = []
    for pid,_ in scores.most_common(limit):
        origin,n,pos,body = db.execute('''SELECT origin,n,pos,p.body FROM fm_para p
          JOIN fm_chapter c ON c.id=p.chapter WHERE p.id=%s AND book=%s''',(pid,book)).fetchone()
        result.append(dict(origin=origin,chapter=n,paragraph=pos,text=body,ranks=positions[pid]))
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('book')
    parser.add_argument('action',choices=['import','sync','search','extract','status'])
    parser.add_argument('value',nargs='?')
    a = parser.parse_args()
    with connect() as db:
        init(db)
        db.commit()
        if a.action=='import':
            print(ingest(db,a.book,Path(a.value).read_text(encoding='utf-8-sig')))
        elif a.action=='sync':
            print(sync(db,a.book))
        elif a.action=='search':
            print(json.dumps(recall(db,a.book,a.value),ensure_ascii=False,indent=2))
        elif a.action=='extract':
            from story import extract_pending
            print(extract_pending(db,a.book))
        else:
            print(db.execute('''SELECT count(distinct c.id),count(p.id),count(p.embedding),
              count(distinct c.id) FILTER(WHERE facts IS NOT NULL) FROM fm_chapter c
              JOIN fm_para p ON c.id=p.chapter WHERE book=%s''',(a.book,)).fetchone())
