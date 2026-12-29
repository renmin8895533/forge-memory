"""Restore a trusted v1.4 snapshot only to an empty, isolated recovery database."""

import argparse
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import psycopg
from psycopg import sql

import archive_pg as pg
import speed


def restore(manifest, projects, dsn):
    data = json.loads(manifest.read_bytes())
    if data.get("version") != "1.4.0":
        raise ValueError("snapshot version mismatch")
    if projects.exists() or projects.is_symlink():
        raise ValueError("choose a new projects directory")

    def blocks(keys):
        for key in keys:
            if not re.fullmatch("[0-9a-f]{64}", key):
                raise ValueError("bad block identifier")
            with gzip.open(manifest.parent / "blocks" / key, "rb") as f:
                raw = f.read(32 * 1024 * 1024 + 1)
            if hashlib.sha256(raw).hexdigest() != key or len(raw) > 32 * 1024 * 1024:
                raise ValueError("invalid snapshot block")
            yield raw

    with TemporaryDirectory(dir=projects.parent) as tmp, psycopg.connect(dsn) as db:
        database = db.execute("select current_database()").fetchone()[0]
        if (
            not re.fullmatch("forge_restore_[a-z0-9_]+", database)
            or db.execute("select 1 from pg_tables where schemaname='public' limit 1").fetchone()
        ):
            raise ValueError("use a new empty forge_restore_* database")
        pg.init(db)
        speed.init(db)
        tables = {
            name
            for (name,) in db.execute(
                "select tablename from pg_tables where schemaname='public' and left(tablename,3)='fm_'"
            )
        }
        saved = set(data["tables"])
        # The 1.4 container format predates projections and per-chapter checkpoints.
        additions = {"fm_canon", "fm_projection", "fm_ruling", "fm_risk", "fm_unit"}
        v210=tables-{"fm_text_size"}
        v181=v210-{"fm_anchor","fm_anchor_policy","fm_review_basis","fm_call_trace","fm_pending_answer"}
        old=v181-{"fm_identity_log","fm_identity_passage","fm_quality","fm_skill_version","fm_style_profile","fm_skill_audit"}
        if saved not in (tables,v210,v181,old,old-{"fm_passage"},old-additions-{"fm_passage"}):
            raise ValueError("snapshot and schema do not match")
        tables = saved
        edges = db.execute("""select c.relname,p.relname from pg_constraint k
            join pg_class c on c.oid=k.conrelid join pg_class p on p.oid=k.confrelid
            where k.contype='f' and c.relnamespace='public'::regnamespace""").fetchall()
        while tables:
            ready = tables - {name for name, parent in edges if parent in tables}
            if not ready:
                raise ValueError("cyclic schema")
            for name in sorted(ready):
                meta = data["tables"][name]
                cols = db.execute(
                    """select column_name,pg_get_serial_sequence(quote_ident(table_name),column_name)
                  from information_schema.columns where table_schema='public' and table_name=%s order by ordinal_position""",
                    (name,),
                ).fetchall()
                expected = {k for k, _ in cols}
                names = set(meta["columns"])
                old_calls = name == "fm_calls" and names == expected - {
                    "cache_hits",
                    "tariff_band",
                    "notice",
                }
                if len(names) != len(meta["columns"]) or (names != expected and not old_calls):
                    raise ValueError("column mismatch")
                table = sql.Identifier("public", name)
                stmt = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT BINARY)").format(
                    table, sql.SQL(",").join(map(sql.Identifier, meta["columns"]))
                )
                with db.cursor().copy(stmt) as writer:
                    for chunk in blocks(meta["blocks"]):
                        writer.write(chunk)
                for col, seq in cols:
                    if seq:
                        db.execute(
                            sql.SQL(
                                "select setval(%s::regclass,coalesce(max({}),1),count(*)>0) from {}"
                            ).format(sql.Identifier(col), table),
                            (seq,),
                        )
            tables -= ready
        pg.fill_sizes(db)
        import usage_rollup
        usage_rollup.rebuild(db)
        db.execute("UPDATE fm_job SET status='paused' WHERE status IN ('queued','pausing','running')")
        db.execute("DELETE FROM fm_system WHERE name IN ('backup','attempt')")
        root = Path(tmp) / "projects"
        root.mkdir()
        for path, keys in data["projects"].items():
            dest = (root / path).resolve()
            if not dest.is_relative_to(root.resolve()) or "\\" in path or ":" in path:
                raise ValueError("unsafe project path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as out:
                for chunk in blocks(keys):
                    out.write(chunk)
        if projects.exists():
            raise ValueError("destination appeared during restore")
        db.commit()
        root.rename(projects)
    return len(data["tables"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("projects", type=Path)
    args = parser.parse_args()
    print("tables restored:", restore(args.manifest, args.projects, os.environ["FORGE_RESTORE_DSN"]))
