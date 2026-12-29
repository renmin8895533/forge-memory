"""Derived cost groups. The call ledger remains authoritative for budgets and billing.

The two forge_* tables are disposable. Logical backups only include fm_* tables:
restoring calls and receipts through COPY enqueues their groups automatically.
"""
from psycopg.types.json import Jsonb


def init(db):
    # Roles, aliases and book names can contain punctuation. Use a JSON array,
    # with an integer day independent of DateStyle and the connection timezone.
    fresh = db.execute("""select to_regclass('forge_cost_group') is null
                              or to_regclass('forge_cost_dirty') is null""").fetchone()[0]
    db.execute("""
    create or replace function forge_cost_key(text,integer,text,text,timestamptz)
    returns jsonb language sql immutable as $$
        select jsonb_build_array($1,$2,$3,$4,
          ($5 at time zone 'Asia/Shanghai')::date - date '2000-01-01')
    $$;
    create index if not exists forge_cost_lookup on fm_calls
      (forge_cost_key(book,chapter,model,role,started));
    create table if not exists forge_cost_dirty(bucket jsonb primary key);
    create table if not exists forge_cost_group(
      bucket jsonb not null, version text, last_time timestamptz not null, last_id bigint not null,
      calls bigint not null, failures bigint not null, tokens bigint not null, unpriced bigint not null,
      amount numeric, hits bigint, cached_input bigint, reported bigint not null, paid numeric,
      subscriptions bigint not null, absent bigint not null, unknown bigint not null, waiting timestamptz[],
      unique nulls not distinct (bucket,version));
    create index if not exists forge_cost_order on forge_cost_group(last_time desc,last_id desc);
    create or replace function forge_cost_changed() returns trigger language plpgsql as $$
    declare prev jsonb; curr jsonb;
    begin
      if tg_table_name='fm_calls' then
        if tg_op<>'INSERT' then
          prev=forge_cost_key(old.book,old.chapter,old.model,old.role,old.started);
        end if;
        if tg_op<>'DELETE' then
          curr=forge_cost_key(new.book,new.chapter,new.model,new.role,new.started);
        end if;
      else
        select forge_cost_key(book,chapter,model,role,started) into curr
          from fm_calls where id=coalesce(new.id,old.id);
        if tg_op='UPDATE' and old.id<>new.id then
          select forge_cost_key(book,chapter,model,role,started) into prev from fm_calls where id=old.id;
        end if;
      end if;
      -- Lock an existing marker too. A concurrent drain must never hide a later receipt.
      insert into forge_cost_dirty(bucket)
        select distinct k from unnest(array[prev,curr]) k where k is not null order by k
        on conflict (bucket) do update set bucket=excluded.bucket;
      return null;
    end $$;
    create or replace trigger forge_cost_call after insert or update or delete on fm_calls
      for each row execute function forge_cost_changed();
    create or replace trigger forge_cost_trace after insert or update or delete on fm_call_trace
      for each row execute function forge_cost_changed();
    create or replace function forge_cost_reset() returns trigger language plpgsql as $$
    begin
      delete from forge_cost_group;
      delete from forge_cost_dirty;
      insert into forge_cost_dirty select distinct forge_cost_key(book,chapter,model,role,started) from fm_calls;
      return null;
    end $$;
    create or replace trigger forge_cost_clear after truncate on fm_calls
      for each statement execute function forge_cost_reset();
    create or replace trigger forge_cost_clear after truncate on fm_call_trace
      for each statement execute function forge_cost_reset();
    """)
    if fresh:
        rebuild(db)


_GROUP = """insert into forge_cost_group
        select forge_cost_key(c.book,c.chapter,c.model,c.role,c.started), t.version,
          max(c.started), max(c.id), count(*), count(*) filter(where outcome='failed'),
          sum(coalesce(input_tokens,0)::bigint+coalesce(output_tokens,0)), count(*) filter(where amount is null), sum(amount),
          sum(cache_hits) filter(where input_tokens>0), sum(input_tokens) filter(where cache_hits is not null),
          count(cache_hits), sum(t.paid), count(*) filter(where settlement='subscription'),
          count(*) filter(where input_tokens is null),
          count(*) filter(where outcome='unknown' and not coalesce(t.retry_ok,false)),
          array_agg(started) filter(where outcome='started' and not coalesce(t.retry_ok,false))
        from fm_calls c left join fm_call_trace t using(id)
"""


def rebuild(db):
    """One sequential pass during migration or restore, without shipping keys to Python."""
    db.execute("delete from forge_cost_dirty; delete from forge_cost_group")
    db.execute(_GROUP + " group by 1,2")


def refresh(db):
    if not db.execute("select 1 from forge_cost_dirty limit 1").fetchone():
        return 0
    # The deleting transaction holds the markers until its new groups commit.
    # An interrupted read rolls back both changes. Only one reader drains at a time.
    db.execute("select pg_advisory_xact_lock(44771, 21)")
    dirty = [Jsonb(r[0]) for r in db.execute("delete from forge_cost_dirty returning bucket")]
    if not dirty:
        return 0
    db.execute("delete from forge_cost_group where bucket=any(%s::jsonb[])", (dirty,))
    db.execute(_GROUP + """ where forge_cost_key(c.book,c.chapter,c.model,c.role,c.started)=any(%s::jsonb[])
                           group by 1,2""", (dirty,), prepare=False)
    return len(dirty)


def page(db, size, offset):
    refresh(db)
    # Age only in-flight receipts on this page. A request can cross the one-hour
    # boundary without any write to the ledger.
    return db.execute("""select bucket->>0,(bucket->>1)::int,bucket->>2,calls,failures,tokens,
            unpriced,amount,hits,cached_input,bucket->>3,(date '2000-01-01'+(bucket->>4)::int)::text,
            version,reported,paid,subscriptions,absent,
            unknown+(select count(*) from unnest(waiting) as s where s<now()-interval '1 hour'),
            (select count(*) from forge_cost_group)
        from (select * from forge_cost_group order by last_time desc,last_id desc limit %s offset %s) as groups
        order by last_time desc,last_id desc""", (size, offset)).fetchall()
