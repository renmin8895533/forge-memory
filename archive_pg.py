"""PostgreSQL source of truth for the network service."""

import hashlib
import json
import os
import re
from collections import Counter
from time import perf_counter

import psycopg

import speed
import textcore
from manuscript import read_book, split_chapters
from memory import tokens


def connect():
    return psycopg.connect(os.environ["PG_DSN"], connect_timeout=5)


def init(db):
    db.execute("""
    CREATE EXTENSION IF NOT EXISTS vector;
    CREATE TABLE IF NOT EXISTS fm_chapter(
      id bigserial PRIMARY KEY, book text NOT NULL, origin boolean NOT NULL,
      n integer NOT NULL CHECK(n>0), body text NOT NULL, facts jsonb,
      UNIQUE(book,origin,n));
    ALTER TABLE fm_chapter ADD COLUMN IF NOT EXISTS compact_digest text;
    CREATE INDEX IF NOT EXISTS fm_saved_text ON fm_chapter(book,compact_digest) WHERE NOT origin;
    CREATE TABLE IF NOT EXISTS fm_para(
      id bigserial PRIMARY KEY, chapter bigint REFERENCES fm_chapter ON DELETE CASCADE,
      pos integer NOT NULL, body text NOT NULL, size integer NOT NULL,
      embedding halfvec(1024), UNIQUE(chapter,pos));
    CREATE TABLE IF NOT EXISTS fm_text_size(
      chapter bigint PRIMARY KEY REFERENCES fm_chapter(id) ON DELETE CASCADE,
      chars int NOT NULL, compact int NOT NULL, paragraphs int NOT NULL, terms bigint NOT NULL);
    CREATE TABLE IF NOT EXISTS fm_word(
      term text, para bigint REFERENCES fm_para ON DELETE CASCADE,
      freq integer NOT NULL, PRIMARY KEY(term,para));
    CREATE INDEX IF NOT EXISTS fm_word_doc ON fm_word(para);
    CREATE INDEX IF NOT EXISTS fm_missing_vectors ON fm_para(chapter,id) WHERE embedding IS NULL;
    CREATE TABLE IF NOT EXISTS fm_vector_epoch(
      book text PRIMARY KEY, revision bigserial NOT NULL);
    CREATE TABLE IF NOT EXISTS fm_source(
      book text PRIMARY KEY, digest text NOT NULL, chapters integer NOT NULL,
      chars integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
    """)
    import atelier
    import canon
    import citations
    import continuity
    import jobs
    import hub
    import lore
    import model_router
    fill_sizes(db)
    import reading
    import writing

    for module in (jobs, lore, model_router, writing, continuity, reading, atelier, hub, canon, citations):
        module.init(db)
    import passages
    passages.init(db)
    import entity
    entity.init(db)
    import evolution
    evolution.init(db)


def fill_sizes(db):
    """Backfill immutable chapter statistics once, including after an older restore."""
    db.execute("""insert into fm_text_size(chapter,chars,compact,paragraphs,terms)
      select c.id,length(c.body),length(regexp_replace(c.body,'[[:space:]]','','g')),
             s.paragraphs,s.terms
        from (select id,body from fm_chapter c
              where not exists (select from fm_text_size where chapter=c.id)) c
        cross join lateral (select count(*) as paragraphs,coalesce(sum(size),0) as terms
                            from fm_para where chapter=c.id) s
      on conflict do nothing""")


def latest(db, book):
    return db.execute(
        "SELECT coalesce(max(n),0) FROM fm_chapter WHERE book=%s AND NOT origin",
        (book,),
    ).fetchone()[0]


def save(db, book, n, text, origin=False):
    if not book.strip() or not text.strip():
        raise ValueError("empty chapter or book")
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    old = db.execute(
        "SELECT id,body FROM fm_chapter WHERE book=%s AND origin=%s AND n=%s",
        (book, origin, n),
    ).fetchone()
    if old:
        if old[1] != text:
            raise ValueError("chapter changed; automatic replacement disabled")
        return old[0]
    if not origin and n != latest(db, book) + 1:
        raise ValueError("non-sequential chapter")
    digest = None
    if not origin:

        def fingerprint(value):
            return hashlib.sha256(re.sub(r"\s+", "", value).encode()).hexdigest()

        # Backfill old rows once under the book lock, using the same Unicode
        # whitespace rules used on new submissions.
        for old_id, old_body in db.execute(
            "SELECT id,body FROM fm_chapter WHERE book=%s AND NOT origin AND compact_digest IS NULL",
            (book,),
        ).fetchall():
            db.execute(
                "UPDATE fm_chapter SET compact_digest=%s WHERE id=%s",
                (fingerprint(old_body), old_id),
            )
        digest = fingerprint(text)
        if db.execute(
            "SELECT 1 FROM fm_chapter WHERE book=%s AND NOT origin AND compact_digest=%s",
            (book, digest),
        ).fetchone():
            raise ValueError("duplicate continuation")
    cid = db.execute(
        "INSERT INTO fm_chapter(book,origin,n,body,compact_digest) VALUES(%s,%s,%s,%s,%s) RETURNING id",
        (book, origin, n, text, digest),
    ).fetchone()[0]
    term_count = 0
    parts = [
        part
        for line in text.splitlines()
        for start in range(0, len(line), 480)
        if (part := line[start : start + 480].strip())
    ]
    for offset in range(0, len(parts), 512):
        chunk = parts[offset : offset + 512]
        native = textcore.index(chunk)
        if native is None:
            counts = [Counter(tokens(part)) for part in chunk]
            sizes = [sum(terms.values()) for terms in counts]
        else:
            sizes = [size for size, _ in native]
        term_count += sum(sizes)
        inserted = db.execute(
            """INSERT INTO fm_para(chapter,pos,body,size)
               SELECT %s, ord + %s, body, size
               FROM unnest(%s::text[],%s::integer[]) WITH ORDINALITY AS t(body,size,ord)
               ORDER BY ord RETURNING pos,id""",
            (cid, offset, chunk, sizes),
        ).fetchall()
        with db.cursor().copy("COPY fm_word(term,para,freq) FROM STDIN") as copy:
            for pos, pid in inserted:
                idx = pos - offset - 1
                if native is not None:
                    words = native[idx][1]
                    if words:
                        copy.write(words.replace(b"\t#\t", b"\t%d\t" % pid))
                else:
                    for word, freq in counts[idx].items():
                        copy.write_row((word, pid, freq))
    db.execute("""insert into fm_text_size(chapter,chars,compact,paragraphs,terms)
        select id,length(body),length(regexp_replace(body,'[[:space:]]','','g')),%s,%s
        from fm_chapter where id=%s""", (len(parts), term_count, cid))
    return cid


def ingest(db, book, text):
    chapters = split_chapters(text)
    digest = hashlib.sha256("".join(chapters).encode()).hexdigest()
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (book,))
    source = db.execute("SELECT digest,chapters FROM fm_source WHERE book=%s", (book,)).fetchone()
    existing = db.execute("SELECT count(*) FROM fm_chapter WHERE book=%s AND origin", (book,)).fetchone()[0]
    if source and source != (digest, len(chapters)) or existing and existing != len(chapters):
        raise ValueError("原著已存在且版本不同，请改用新的书名")
    if not existing and latest(db, book):
        raise ValueError("已有续作，不能在其前面插入原著")
    for n, body in enumerate(chapters, 1):
        save(db, book, n, body, True)
    db.execute(
        "INSERT INTO fm_source(book,digest,chapters,chars) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
        (book, digest, len(chapters), sum(map(len, chapters))),
    )
    return len(chapters)


def encode(texts):
    if os.getenv("BGE_DIR"):
        from bge import encode_array

        return speed.pack(encode_array(texts))
    from vectors import embed

    return embed(texts)


def sync(db, book, progress=None, *, continuation=None):
    """Batch similar lengths to avoid padding short paragraphs to 480 tokens on CPU."""
    done = 0
    while True:
        rows = db.execute(
            """SELECT p.id,p.body FROM fm_para p JOIN fm_chapter c ON p.chapter=c.id
          WHERE c.book=%s AND p.embedding IS NULL
          AND (%s::int IS NULL OR (NOT c.origin AND c.n=%s))
          ORDER BY p.size,p.id LIMIT 512""",
            (book, continuation, continuation),
        ).fetchall()
        db.commit()
        if not rows:
            return done
        if os.getenv("BGE_DIR") and os.getenv("BGE_BUCKET", "1") == "1" and len(rows) > 8:
            from bge import bucket

            rows = bucket(rows)
        for start in range(0, len(rows), 8):
            batch = rows[start : start + 8]
            if progress:
                progress(done)
            vec = encode([x[1] for x in batch])
            speed.bind(db, vec[0])
            with db.cursor() as cur:
                cur.executemany(
                    "UPDATE fm_para SET embedding=%s::vector WHERE id=%s AND embedding IS NULL",
                    [(v, pid) for (pid, _), v in zip(batch, vec, strict=True)],
                )
                changed = cur.rowcount
            if changed:
                # Publish the generation in the same commit as its vectors.
                db.execute(
                    """INSERT INTO fm_vector_epoch(book) VALUES(%s)
                    ON CONFLICT(book) DO UPDATE SET revision=excluded.revision""",
                    (book,),
                )
                done += changed
            db.commit()


def status(db, book):
    source, latest_n, chars, extracted, total, ready = db.execute(
        """
      WITH ch AS MATERIALIZED (SELECT id,origin,n,coalesce(sz.chars,length(body)) AS chars,facts IS NOT NULL AS known,
          coalesce(sz.paragraphs,(select count(*) from fm_para where chapter=c.id)) AS paragraphs
                              FROM fm_chapter c LEFT JOIN fm_text_size sz ON sz.chapter=c.id WHERE book=%s),
      index_counts AS (SELECT coalesce(sum(paragraphs),0)::bigint AS total FROM ch),
      missing AS (SELECT count(*) AS n FROM ch JOIN fm_para p ON ch.id=p.chapter WHERE p.embedding IS NULL)
      SELECT count(*) FILTER (WHERE origin),coalesce(max(n) FILTER (WHERE NOT origin),0),
             coalesce(sum(chars),0),count(*) FILTER (WHERE known),
             (SELECT total FROM index_counts),(SELECT total FROM index_counts)-(SELECT n FROM missing)
      FROM ch""",
        (book,),
    ).fetchone()
    # Locate holes, including imports with a preface and a non-contiguous extraction history.
    pending = {}
    for origin, first, last, count in db.execute(
        """select c.origin,min(c.n),max(c.n),count(*) from fm_chapter c
        left join fm_outline o on o.chapter=c.id where c.book=%s and c.facts is null
        and (not c.origin or not coalesce(o.preface,false)) group by c.origin""",(book,)
    ):
        pending["source" if origin else "new"]=dict(first=first,last=last,count=count)
    preface,known_preface,first,last,missing,refined=db.execute("""select
        count(*) filter(where o.preface),count(c.facts) filter(where o.preface),
        min(c.n) filter(where r.chapter is null and not coalesce(o.preface,false)),
        max(c.n) filter(where r.chapter is null and not coalesce(o.preface,false)),
        count(*) filter(where r.chapter is null and not coalesce(o.preface,false)),
        count(r.chapter) filter(where not coalesce(o.preface,false))
        from fm_chapter c left join fm_outline o on o.chapter=c.id
        left join fm_close_read r on r.chapter=c.id where c.book=%s and c.origin""",(book,)).fetchone()
    return dict(
        preface=preface,extract_total=source+latest_n-preface,extract_ready=extracted-known_preface,
        pending_refine=dict(first=first,last=last,count=missing),refined_body=refined,
        pending_extract=pending,
        source=source,
        latest=latest_n,
        characters=chars,
        extracted=extracted,
        paragraphs=total,
        indexed=ready,
        remaining=total - ready,
    )


def catalogue(db):
    return [
        dict(book=book, source=source, latest=latest_n, characters=chars)
        for book, source, latest_n, chars in db.execute("""
          SELECT book,count(*) FILTER(WHERE origin),coalesce(max(n) FILTER(WHERE NOT origin),0),
                 sum(coalesce(sz.chars,length(body))) FROM fm_chapter c LEFT JOIN fm_text_size sz ON sz.chapter=c.id GROUP BY book ORDER BY book""")
    ]


def chapter(db, book, origin, n):
    row = db.execute(
        "SELECT id,body,facts,manual,revision FROM fm_chapter WHERE book=%s AND origin=%s AND n=%s",
        (book, origin, n),
    ).fetchone()
    if not row:
        raise LookupError("章节不存在")
    paras = db.execute("SELECT pos,body FROM fm_para WHERE chapter=%s ORDER BY pos", (row[0],)).fetchall()
    changes = [
        dict(revision=v, op=op, created=ts.isoformat())
        for v, op, ts in db.execute(
            "SELECT revision,op,created FROM fm_edits WHERE chapter=%s ORDER BY revision DESC LIMIT 12",
            (row[0],),
        )
    ]
    return dict(
        origin=origin,
        chapter=n,
        body=row[1],
        changes=changes,
        paragraphs=[dict(pos=i, text=s) for i, s in paras],
        facts=[*(row[2] or []), *row[3]],
        revision=row[4],
        extracted=row[2] is not None,
    )


def follow_terms(query, passages):
    """Look up quoted names or a shared object only for explicit identity/time questions."""
    if not passages:
        return [], False
    if re.search(r"真名|本名|何人|是谁|同名|同一人|身份|化名|别名|称呼", query):
        terms = []
        for body in passages[:2]:
            for value in re.findall(r'[“「『‘"]([一-鿿]{2,16})', body[:420]):
                terms.append(value[:2])
        return list(dict.fromkeys(terms))[:2], True
    if re.search(r"先后|时间线|按.{0,8}时间|时间顺序|按序|过程|最早", query):
        counts = Counter()
        for body in passages[:6]:
            counts.update(dict.fromkeys((v for v in tokens(body[:420]) if len(v)==2), 1))
        return [v for v,n in counts.most_common() if n >= 2 and v not in query
                and v not in {"一个","没有","又是","他们","已经","突然","自己","知道","看着","那天"}][:2], False
    return [], False


def follow_sources(db, scope, query, hits):
    """Recover at most two possible premises. Never grant identity from a word match."""
    terms, identity = follow_terms(query, [h["text"] for h in hits])
    if not terms:
        return hits
    rows = db.execute("""
        select p.id,c.origin,c.n,p.pos,p.body from fm_word w
        join fm_para p on p.id=w.para join fm_chapter c on c.id=p.chapter
        where w.term=any(%s) and c.book=%s and c.origin=coalesce(%s::boolean,c.origin)
        and c.n between %s and %s
        and (not %s or p.body ~ '叫|姓|名|称|喊|号|唤|同一人|就是|实为')
        group by p.id,c.id order by count(*) desc,c.n,p.pos,p.id limit 2
    """, (terms, *scope, identity)).fetchall()
    seen = {(h["origin"], h["chapter"], h["paragraph"]) for h in hits[:6]}
    extras = []
    for _, origin, n, pos, body in rows[:2 if identity else 1]:
        if (origin,n,pos) not in seen:
            extras.append(dict(origin=origin, chapter=n, paragraph=pos, text=body,
                               ranks={"context":len(extras)+1}, score=0.0))
    if not extras:
        return hits
    keys = {(h["origin"],h["chapter"],h["paragraph"]) for h in extras}
    rest = [h for h in hits if (h["origin"],h["chapter"],h["paragraph"]) not in keys]
    # Keep the strongest hits and surface the supplementary source inside the first six.
    offset = 6 - len(extras)
    return rest[:offset] + extras + rest[offset:]


def recall(
    db,
    book,
    query,
    limit=6,
    hybrid=True,
    *,
    origin=None,
    start=1,
    end=None,
    warnings=None,
    trace=None,
    timings=None,
):
    wall = perf_counter()
    def mark(key, start):
        end = perf_counter()
        if timings is not None:
            timings[key] = round(timings.get(key, 0) + (end - start) * 1000, 3)
        return end

    if not query.strip() or not 1 <= limit <= 20:
        raise ValueError("invalid query")
    if start < 1 or end is not None and end < start:
        raise ValueError("章节范围无效")
    scope = (book, origin, start, end or 2147483647)
    query = query.strip()
    # BM25 with k1=1.2 and b=0.75, document = one paragraph.
    words = list(dict.fromkeys(tokens(query)))[:96]
    # Cutoff and term frequencies vary drastically across chapters. Reusing a generic
    # prepared plan can turn the posting-list join into a full scan on long books.
    lexical = db.execute(
        """
      WITH chapters AS MATERIALIZED (
        SELECT c.id,coalesce(sz.paragraphs,(select count(*) from fm_para where chapter=c.id)) AS paragraphs,
               coalesce(sz.terms,(select sum(size) from fm_para where chapter=c.id),0) AS terms
        FROM fm_chapter c LEFT JOIN fm_text_size sz ON sz.chapter=c.id
        WHERE book=%s AND origin=coalesce(%s::boolean,origin) AND n BETWEEN %s AND %s
      ), stats AS MATERIALIZED (
        SELECT sum(paragraphs)::bigint AS total,greatest(sum(terms)/nullif(sum(paragraphs),0),1) AS av
        FROM chapters
      ), matches AS (SELECT p.id,p.size,w.freq,count(*) OVER (PARTITION BY w.term) AS df
        FROM fm_word w JOIN fm_para p ON p.id=w.para JOIN chapters c ON c.id=p.chapter
        WHERE w.term=ANY(%s))
      SELECT id FROM matches CROSS JOIN stats GROUP BY id
      ORDER BY sum(ln(1+(total-df+0.5)/(df+0.5))*freq*2.2/
                    (freq+1.2*(0.25+0.75*size/av))) DESC,id LIMIT 60
      """,
        (*scope, words),
        prepare=False,
    ).fetchall()
    # An exact name or sentence is useful even when it is a single CJK character.
    exact = []
    if len(query) <= 480:
        # Han-only queries have no case variants. Keep the existing locale-aware
        # comparison for mixed scripts, names in Latin letters and punctuation.
        match = ("strpos(p.body,%s)>0" if re.fullmatch(r"[\u3400-\u9fff]+", query)
                 else "strpos(lower(p.body),lower(%s))>0")
        exact = db.execute(
            """SELECT p.id FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter
            WHERE book=%s AND origin=coalesce(%s::boolean,origin) AND n BETWEEN %s AND %s
            AND """ + match + " ORDER BY length(p.body),p.id LIMIT 60",
            (*scope, query),
            prepare=False,
        ).fetchall()
    phase = mark("lexical_ms", wall)
    semantic = []
    if hybrid:
        try:
            vec = encode([query])[0]
            phase = mark("encode_ms", phase)
            with db.transaction():
                semantic = speed.semantic(db, scope, vec)
            if not semantic and warnings is not None:
                warnings.append("此范围暂无可用向量，使用关键词检索")
        except Exception:
            if warnings is None:
                raise
            warnings.append("向量服务暂不可用，已回退到关键词检索")
    phase = mark("vector_db_ms" if hybrid and semantic else "fallback_ms", phase)
    scores = Counter()
    positions = {}
    for name, hits in [("bm25", lexical), ("vector", semantic), ("exact", exact)]:
        for rank, (pid,) in enumerate(hits, 1):
            scores[pid] += {"bm25": 1.0, "vector": 1.6, "exact": 2.8}[name] / (4 + rank)
            positions.setdefault(pid, {})[name] = rank
    phase = mark("rerank_ms", phase)
    if trace is not None:
        ids = list(positions)
        chapters = dict(
            db.execute(
                """SELECT p.id,c.n FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter
                                WHERE p.id=ANY(%s) AND c.book=%s""",
                (ids, book),
            ).fetchall()
        )
        trace["bm25"] = [chapters[pid] for (pid,) in lexical]
        trace["vector"] = [chapters[pid] for (pid,) in semantic]
    result = []
    top = scores.most_common(limit)
    details = (
        {
            row[0]: row[1:]
            for row in db.execute(
                """SELECT p.id,origin,n,pos,p.body FROM fm_para p
           JOIN fm_chapter c ON c.id=p.chapter WHERE p.id=ANY(%s::bigint[]) AND book=%s""",
                ([pid for pid, _ in top], book),
            )
        }
        if top
        else {}
    )
    for pid, _ in top:
        origin, n, pos, body = details[pid]
        result.append(
            dict(
                origin=origin,
                chapter=n,
                paragraph=pos,
                text=body,
                ranks=positions[pid],
                score=round(scores[pid], 6),
            )
        )
    phase = mark("fetch_ms", phase)
    if origin is True and limit >= 6 and len(result) >= 6:
        result = follow_sources(db, scope, query, result)[:limit]
    mark("follow_ms", phase)
    mark("retrieval_ms", wall)
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("book")
    parser.add_argument("action", choices=["import", "sync", "search", "extract", "status"])
    parser.add_argument("value", nargs="?")
    a = parser.parse_args()
    with connect() as db:
        init(db)
        db.commit()
        if a.action == "import":
            print(ingest(db, a.book, read_book(a.value)))
        elif a.action == "sync":
            print(sync(db, a.book))
        elif a.action == "search":
            print(json.dumps(recall(db, a.book, a.value), ensure_ascii=False, indent=2))
        elif a.action == "extract":
            from story import extract_pending

            print(extract_pending(db, a.book))
        else:
            print(
                db.execute(
                    """SELECT count(distinct c.id),count(p.id),count(p.embedding),
              count(distinct c.id) FILTER(WHERE facts IS NOT NULL) FROM fm_chapter c
              JOIN fm_para p ON c.id=p.chapter WHERE book=%s""",
                    (a.book,),
                ).fetchone()
            )
