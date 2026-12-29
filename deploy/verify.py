"""Verify the running API from the API container, without making provider requests."""

import json
import os
import time
import urllib.error
import urllib.request

import textcore
from bge import encode
from hosted import native


def get(path, body=None, *, auth=True):
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + os.environ["FORGE_TOKEN"]
    req = urllib.request.Request(
        "http://127.0.0.1:8765/" + path, json.dumps(body).encode() if body else None, headers
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


if __name__ == "__main__":
    for i in range(25):
        try:
            info = get("health")
            break
        except OSError:
            if i == 24:
                raise
            time.sleep(2)
    if info.get("version") != "2.2.1" or not info.get("pgvector"):
        raise RuntimeError("wrong version or missing pgvector")
    try:
        get("health", auth=False)
        raise RuntimeError("authentication required")
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raise
    if "latest" not in get("memory", dict(book="health", action="status")):
        raise RuntimeError("invalid status response")
    if os.getenv("FORGE_TEXT_ENGINE") != "python":
        style = textcore.style(["雨停了。"])
        if not style or style["sentences"] != 1:
            raise RuntimeError("Rust text engine unavailable")
    if len(encode(["测试"])[0]) != 1024:
        raise RuntimeError("BGE output size")
    if not isinstance(native("scan", "Forge", text="雨停了。船还没有靠岸。")["score"], (int, float)):
        raise RuntimeError("DSH scan unavailable")
    print(f"Forge Memory {info['version']} OK: authenticated API, PostgreSQL, pgvector, BGE-M3 1024")
