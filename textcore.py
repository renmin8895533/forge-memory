"""Optional Rust text kernels. Retain the Python paths for portability."""

import logging
import os
import subprocess
from pathlib import Path

BINARY = Path(__file__).with_name("forge-text")
ENABLED = os.getenv("FORGE_TEXT_ENGINE", "auto") != "python" and BINARY.is_file()
FIELDS = (
    "chars",
    "paragraphs",
    "sentences",
    "short",
    "dialogue",
    "questions",
    "ellipses",
)


def _run(op, data, *args):
    global ENABLED
    if not ENABLED:
        return None
    try:
        return subprocess.run(
            [str(BINARY), op, *args],
            input=data.encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
            env={},
        ).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        ENABLED = False
        logging.warning("Rust text fallback (%s)", type(exc).__name__)
        return None


def index(parts):
    if not ENABLED or not parts or any("\0" in line for line in parts):
        return None
    data = _run("index", "\0".join(p.lower() for p in parts) + "\0")
    if not data:
        return None
    records = data.split(b"\0")
    if len(records) != len(parts) + 1 or records[-1]:
        return None
    result = []
    for record in records[:-1]:
        size, sep, words = record.partition(b"\n")
        if not sep or not size.isdigit():
            return None
        result.append((int(size), words))
    return result


def style(lines):
    if not ENABLED or not lines or any("\0" in line for line in lines):
        return None
    data = _run("style", "\0".join(lines) + "\0")
    if data and len(data.split()) == len(FIELDS):
        return dict(zip(FIELDS, map(int, data.split()), strict=True))
    return None


def overlap(a, b, width):
    if not ENABLED or width <= 0:
        return None
    data = _run("overlap", a + "\0" + b, str(width))
    if data:
        count, *fragments = data.decode().splitlines()
        return dict(percent=round(int(count) * 100 / len(a), 1), fragments=fragments)
    return None
