"""Content-addressed logical backups. Store-path configuration is never accepted from browsers."""

import os, json, hashlib, threading, secrets, gzip, shutil, datetime
from pathlib import Path
from psycopg import sql
import httpx

LOCK = threading.Lock()


def root():
    path = os.getenv("FORGE_SNAPSHOTS")
    return Path(path) if path else None


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fm_system(name text primary key,value jsonb not null);
        ALTER TABLE fm_job ADD COLUMN IF NOT EXISTS due timestamptz;
        ALTER TABLE fm_job ADD COLUMN IF NOT EXISTS priority int NOT NULL DEFAULT 0;
        CREATE INDEX IF NOT EXISTS fm_schedule ON fm_job(due,priority) WHERE status='queued'""")


def notify(kind, status):
    url = os.getenv("FORGE_NOTIFY_WEBHOOK", "")
    if not url.startswith("https://"):
        return
    try:
        httpx.post(
            url,
            json=dict(service="Forge Memory", task=kind, status=status),
            follow_redirects=False,
            trust_env=False,
            timeout=4,
        )
    except httpx.HTTPError:
        pass


def snapshot(db):
    path = root()
    if not path or not path.is_dir():
        raise ValueError("请配置专用备份目录")
    chunks = path / "blocks"
    chunks.mkdir(exist_ok=True, mode=0o700)
    name = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%SZ-") + secrets.token_hex(3)
    manifest = dict(version="1.4.0", tables={}, projects={}, created=name)

    def block(data):
        digest = hashlib.sha256(data).hexdigest()
        target = chunks / digest
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            with gzip.open(tmp, "wb", compresslevel=2) as stream:
                stream.write(data)
            os.replace(tmp, target)
        return digest

    db.commit()
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    for (table,) in db.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' AND left(tablename,3)='fm_' ORDER BY tablename"
    ).fetchall():
        columns = [
            r[0]
            for r in db.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",
                (table,),
            )
        ]
        rec = dict(columns=columns, blocks=[])
        stmt = sql.SQL("COPY {} ({}) TO STDOUT (FORMAT BINARY)").format(
            sql.Identifier("public", table), sql.SQL(",").join(map(sql.Identifier, columns))
        )
        with db.cursor().copy(stmt) as reader:
            buf = bytearray()
            while data := reader.read():
                buf.extend(data)
                if len(buf) >= 4 * 1024**2:
                    rec["blocks"].append(block(buf))
                    buf.clear()
            if buf:
                rec["blocks"].append(block(buf))
        manifest["tables"][table] = rec
    db.commit()
    projects = Path(os.getenv("FORGE_PROJECTS", "/work"))
    if projects.is_dir():
        for item in projects.rglob("*"):
            if (
                item.is_symlink()
                or not item.is_file()
                or not item.resolve().is_relative_to(projects.resolve())
            ):
                continue
            with item.open("rb") as f:
                manifest["projects"][item.relative_to(projects).as_posix()] = [
                    block(part) for part in iter(lambda: f.read(4 * 1024**2), b"")
                ]
    target = path / (name + ".json")
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest, ensure_ascii=False), "utf8")
    os.replace(temp, target)
    if mirror := os.getenv("FORGE_SNAPSHOT_MIRROR"):
        dest = Path(mirror)
        if not dest.is_dir():
            raise ValueError("异地目录未挂载，本地备份已完成")
        (dest / "blocks").mkdir(exist_ok=True)
        for src in chunks.iterdir():
            if not (dest / "blocks" / src.name).exists():
                tmp = dest / "blocks" / (src.name + ".tmp")
                shutil.copyfile(src, tmp)
                os.replace(tmp, dest / "blocks" / src.name)
        shutil.copyfile(target, dest / target.name)


def latest():
    p = root()
    return sorted([f.stem for f in p.glob("*.json")], reverse=True)[:10] if p else []


def maintain(stop):
    from archive_pg import connect

    while not stop.wait(45):
        try:
            with connect() as db:
                row = db.execute("SELECT value FROM fm_system WHERE name='backup'").fetchone()
                now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
                if not row or row[0] < 0 or row[0] != now.hour or not root():
                    continue
                day = now.date().isoformat()
                if not db.execute(
                    """INSERT INTO fm_system VALUES ('attempt',to_jsonb(%s::text))
                    ON CONFLICT(name) DO UPDATE SET value=excluded.value WHERE fm_system.value<>excluded.value RETURNING name""",
                    (day,),
                ).fetchone():
                    continue
                db.commit()
                launch(db)
        except Exception as e:
            print("backup scheduler", type(e).__name__, flush=True)


def launch(db):
    if not root():
        raise ValueError("未配置备份目录")
    if not LOCK.acquire(False):
        raise ValueError("备份正在运行")

    def work():
        from archive_pg import connect

        try:
            status = "complete"
            try:
                with connect() as c:
                    snapshot(c)
            except Exception as exc:
                status = "failed"
                print("snapshot", type(exc).__name__, flush=True)
            with connect() as c:
                c.execute(
                    """INSERT INTO fm_system VALUES('backup_status',to_jsonb(%s::text)) ON CONFLICT(name) DO UPDATE SET value=excluded.value""",
                    (status,),
                )
            notify("backup", status)
        finally:
            LOCK.release()

    threading.Thread(target=work, daemon=True, name="forge-backup").start()
    return dict(started=True)
