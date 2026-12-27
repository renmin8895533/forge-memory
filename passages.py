"""Versioned manuscript paragraphs. A newer revision never shares hits with its predecessor."""

from memory import tokens


def init(db):
    db.execute("""create table if not exists fm_passage (
        lane text,n integer,rev integer,pos integer,body text not null,terms text[] not null,
        primary key(lane,n,rev,pos),
        foreign key(lane,n,rev) references fm_leaf(lane,n,rev) on delete cascade);
        create index if not exists fm_passage_terms on fm_passage using gin(terms) with (fastupdate=off);
        create index if not exists fm_passage_ledger on fm_passage(lane,n,rev) where pos=0;
        create index if not exists fm_leaf_latest on fm_leaf(lane,n,rev desc);""")


def index(db, lane, n, rev, data):
    import canon

    # Position zero is a ledger entry, including for drafts with no summary.
    lines = [data.get("memory") or "", *canon.paragraphs(data.get("text") or "")]
    with db.cursor() as cur:
        cur.executemany(
            """insert into fm_passage values(%s,%s,%s,%s,%s,%s)
            on conflict do nothing""",
            [
                (lane, n, rev, i, line, list(dict.fromkeys(tokens(line))))
                for i, line in enumerate(lines)
            ],
        )


def backfill(db, lane, upto):
    # A single indexed integer lookup per chapter suffices on subsequent reads.
    rows = db.execute(
        """with missing as materialized (select n,max(rev) rev from fm_leaf where lane=%s and n<=%s group by n
        except select n,rev from fm_passage where lane=%s and n<=%s and pos=0)
        select l.n,l.rev,l.data from missing c join fm_leaf l on l.lane=%s and l.n=c.n and l.rev=c.rev""",
        (lane, upto, lane, upto, lane),
    ).fetchall()
    for n, rev, data in rows:
        index(db, lane, n, rev, data)


def recall(db, lane, upto, signal, entities=(), ledger=False):
    if not lane or upto <= 0:
        return []
    backfill(db, lane, upto)
    names = [x for x in dict.fromkeys(entities) if len(x) >= 2][:8]
    words = list(
        dict.fromkeys(
            tokens(" ".join(names) + " " + signal[-140:] + " " + signal[:110])
        )
    )[:72]
    if not words:
        return []

    # Query complete names before common n-grams. Always recheck the text
    # because an array of bigrams alone does not establish their ordering.
    def candidates(match, params, cap=180):
        return db.execute(
            f"""select p.n,p.pos,p.body from fm_passage p
            where p.lane=%s and p.n<=%s and (p.pos=0)=%s and ({match})
              and not exists(select from fm_leaf f where f.lane=p.lane and f.n=p.n and f.rev>p.rev)
            limit %s""",
            (lane, upto, ledger, *params, cap),
        ).fetchall()

    found = []
    values = names or ([signal] if 2 <= len(signal) <= 25 else [])
    for name in values:
        keys = list(dict.fromkeys(tokens(name)))
        if keys:
            found.extend(
                candidates(
                    "terms @> %s::text[] and strpos(body,%s)>0", (keys, name), 48
                )
            )
    if not found:
        multi = [w for w in words if len(w) > 1]
        found = candidates("terms && %s::text[]", (multi or words,))
    matches = {}
    vocab = set(words)
    for n, pos, line in found:
        weight = sum(15 for x in names if x in line) + len(
            vocab.intersection(tokens(line))
        )
        if n not in matches or weight > matches[n]["score"]:
            matches[n] = dict(
                n=n,
                pos=pos,
                quote=snippet(line, names, words),
                lane=lane,
                channels=["手稿"],
                score=weight,
            )
    return sorted(matches.values(), key=lambda r: (r["score"], r["n"]), reverse=True)[
        :10
    ]


def snippet(line, names, words):
    at = next((line.find(name) for name in [*names, *words] if name in line), 0)
    first = max(0, min(at - 65, len(line) - 260))
    return line[first : first + 260]
