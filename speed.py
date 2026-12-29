"""Bounded float32 cache. PostgreSQL remains authoritative for ranking and scopes."""

import json
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from psycopg.adapt import Dumper
from psycopg.pq import Format

import bge
import textcore


class PackedVector(bytes):
    """pgvector binary payload (dimension, reserved, big-endian float32 values)."""


class BinaryVector(Dumper):
    format = Format.BINARY

    def dump(self, obj):
        return obj


def pack(rows):
    import numpy as np

    data = np.asarray(rows, dtype=">f4", order="C")
    if data.ndim != 2 or data.shape[1] != 1024 or not np.isfinite(data).all():
        raise ValueError("invalid embedding")
    return [PackedVector(b"\x04\0\0\0" + row.tobytes()) for row in data]


def unpack(raw):
    import numpy as np

    if len(raw) != 4100 or raw[:4] != b"\x04\0\0\0":
        raise ValueError("invalid pgvector binary payload")
    return np.frombuffer(raw, dtype=">f4", count=1024, offset=4)


def bind(db, vec):
    if isinstance(vec, PackedVector) and not getattr(db, "_forge_vector", False):
        # Resolve the extension OID per connection. Text vectors from remote
        # embeddings and previous clients continue to use the regular adapter.
        class Bound(BinaryVector):
            oid = db.execute("SELECT 'vector'::regtype::oid").fetchone()[0]

        db.adapters.register_dumper(PackedVector, Bound)
        db._forge_vector = True


MODES = {"eco": (0, 120, 120), "balanced": (384, 900, 1800), "fast": (768, 0, 0)}


def settings(mode):
    if mode not in MODES:
        raise ValueError("请选择有效的性能模式")
    mb, idle, ttl = MODES[mode]
    return (
        0 if not mb else max(0, int(os.getenv("FORGE_CACHE_MB") or mb)),
        max(0, int(os.getenv("FORGE_MODEL_IDLE_SECONDS") or idle)),
        max(0, int(os.getenv("FORGE_CACHE_IDLE_SECONDS") or ttl)),
    )


DEFAULT = os.getenv("FORGE_PERF_MODE", "balanced")
MODE = DEFAULT
_mb, MODEL_IDLE, CACHE_IDLE = settings(MODE)
LIMIT = _mb * 1024**2
_guard = threading.Lock()
_loading = threading.Lock()
_cache = OrderedDict()
_hits = _loads = _errors = 0


def apply_mode(mode):
    global MODE, MODEL_IDLE, CACHE_IDLE, LIMIT
    mb, idle, ttl = settings(mode)
    with _guard:
        MODE, LIMIT, MODEL_IDLE, CACHE_IDLE = mode, mb * 1024**2, idle, ttl
        while _cache and sum(e.size for e in _cache.values()) > LIMIT:
            _cache.popitem(last=False)


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS fm_performance(
        singleton boolean PRIMARY KEY CHECK(singleton),
        mode text NOT NULL CHECK(mode IN ('eco','balanced','fast')))""")
    row = db.execute("SELECT mode FROM fm_performance WHERE singleton").fetchone()
    apply_mode(row[0] if row else DEFAULT)


def configure(db, mode):
    settings(mode)
    # One process owns the local cache. Serialize a settings change with
    # loading so an in-flight load cannot repopulate an evicted entry.
    with _loading:
        db.execute(
            """INSERT INTO fm_performance(singleton,mode) VALUES(true,%s)
                    ON CONFLICT(singleton) DO UPDATE SET mode=excluded.mode""",
            (mode,),
        )
        db.commit()
        apply_mode(mode)


@dataclass
class Entry:
    epoch: int
    matrix: object
    ids: object
    origins: object
    chapters: object
    inverse: object
    used: float

    @property
    def size(self):
        return sum(
            a.nbytes for a in (self.matrix, self.ids, self.origins, self.chapters, self.inverse)
        )


def info(book):
    with _guard:
        current = any(key[-1] == book for key in _cache)
        return dict(
            mode=MODE,
            presets={key: settings(key) for key in MODES},
            text_engine="rust" if textcore.ENABLED else "python",
            cache_bytes=sum(e.size for e in _cache.values()),
            capacity_mb=LIMIT // 1024**2,
            cached=current,
            hits=_hits,
            loads=_loads,
            errors=_errors,
            model_loaded=bge.loaded(),
            model_idle_seconds=MODEL_IDLE,
            cache_idle_seconds=CACHE_IDLE,
        )


def expire():
    if CACHE_IDLE:
        with _guard:
            for key, entry in list(_cache.items()):
                if time.monotonic() - entry.used >= CACHE_IDLE:
                    del _cache[key]
    if MODEL_IDLE:
        bge.release_if_idle(MODEL_IDLE)


def maintain(stop):
    while not stop.wait(min(v for v in (15, MODEL_IDLE, CACHE_IDLE) if v)):
        expire()


def revision(db, book):
    row = db.execute("SELECT revision FROM fm_vector_epoch WHERE book=%s", (book,)).fetchone()
    return row[0] if row else 0


def _entry(db, book):
    global _hits, _loads
    import numpy as np

    key = (db.info.host, db.info.port, db.info.dbname, book)
    epoch = revision(db, book)
    with _guard:
        data = _cache.get(key)
        if data and data.epoch == epoch:
            _cache.move_to_end(key)
            data.used = time.monotonic()
            _hits += 1
            return data
        _cache.pop(key, None)
    if not _loading.acquire(False):
        return None
    try:
        count, missing = db.execute(
            """SELECT count(*), bool_or(p.embedding IS NULL)
            FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter WHERE c.book=%s""",
            (book,),
        ).fetchone()
        required = count * (4096 + 8 + 1 + 4 + 4)
        if missing or not count or required > LIMIT:
            return None
        with _guard:
            while _cache and sum(e.size for e in _cache.values()) + required > LIMIT:
                _cache.popitem(last=False)
        matrix = np.empty((count, 1024), dtype=np.float32)
        ids = np.empty(count, dtype=np.int64)
        origins = np.empty(count, dtype=np.bool_)
        chapters = np.empty(count, dtype=np.int32)
        i = 0
        with db.cursor(name="forge_load", binary=True) as cur:
            cur.execute(
                """SELECT p.id,c.origin,c.n,vector_send(p.embedding::vector)
                FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter
                WHERE c.book=%s AND p.embedding IS NOT NULL""",
                (book,),
            )
            while rows := cur.fetchmany(512):
                for pid, origin, n, raw in rows:
                    if i >= count:
                        return None
                    ids[i], origins[i], chapters[i] = pid, origin, n
                    matrix[i] = unpack(raw)
                    i += 1
        if i != count or epoch != revision(db, book):
            return None
        norm = np.sqrt(np.einsum("ij,ij->i", matrix, matrix))
        if not np.all(np.isfinite(norm) & (norm > 0)):
            return None
        data = Entry(epoch, matrix, ids, origins, chapters, 1 / norm, time.monotonic())
        with _guard:
            _cache[key] = data
            _loads += 1
        return data
    finally:
        _loading.release()


_prefetch = threading.Lock()


def prepare_search(book):
    """Overlap opening the search panel with local setup, never in economy mode."""
    if MODE == "eco" or not os.getenv("BGE_DIR"):
        return False
    started = bge.prepare()
    if not LIMIT or info(book)["cached"] or not _prefetch.acquire(blocking=False):
        return started

    def preload():
        try:
            from archive_pg import connect
            with connect() as db:
                if LIMIT:
                    _entry(db, book)
        except Exception as exc:
            logging.warning("Vector prefetch skipped (%s)", type(exc).__name__)
        finally:
            _prefetch.release()

    try:
        threading.Thread(target=preload, daemon=True, name="forge-vectors").start()
    except RuntimeError:
        _prefetch.release()
        return started
    return True


def shortlist(db, scope, vec):
    import numpy as np

    book, origin, first, last = scope
    entry = _entry(db, book)
    if entry is None:
        return None
    q = (unpack(vec) if isinstance(vec, PackedVector) else np.asarray(json.loads(vec))).astype("f4")
    norm = np.linalg.norm(q)
    if not (norm > 0 and np.isfinite(norm)):
        return None
    eligible = (entry.chapters >= first) & (entry.chapters <= last)
    if origin is not None:
        eligible &= entry.origins == origin
    if np.count_nonzero(eligible) <= 96:
        return entry.epoch, entry.ids[eligible].tolist()
    scores = (entry.matrix @ (q / norm)) * entry.inverse
    scores[~eligible] = -np.inf
    # Include ties and a float32 safety margin. PostgreSQL reranks the
    # candidates with the same cosine operator and id tie-break as a full scan.
    cutoff = np.partition(scores, -96)[-96]
    ids = entry.ids[scores >= cutoff - 0.0002]
    return (entry.epoch, ids.tolist()) if 60 <= len(ids) <= 1024 else None


def semantic(db, scope, vec):
    global _errors
    bind(db, vec)
    select = """SELECT p.id FROM fm_para p JOIN fm_chapter c ON c.id=p.chapter
        WHERE c.book=%s AND origin=coalesce(%s::boolean,origin) AND n BETWEEN %s AND %s
        AND p.embedding IS NOT NULL """
    order = " ORDER BY p.embedding::vector <=> %s::vector,p.id LIMIT 60"
    if LIMIT:
        try:
            with db.transaction():
                candidates = shortlist(db, scope, vec)
                if candidates is not None:
                    epoch, ids = candidates
                    result = db.execute(
                        select + " AND p.id=ANY(%s::bigint[])" + order,
                        (*scope, ids, vec),
                    ).fetchall()
                    if len(result) == min(len(ids), 60) and epoch == revision(db, scope[0]):
                        return result
        except Exception as exc:
            _errors += 1
            logging.warning("Vector cache fallback (%s)", type(exc).__name__)
    return db.execute(select + order, (*scope, vec)).fetchall()
