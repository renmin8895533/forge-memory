"""Sync trusted DSH metadata and API routes over an already verified SSH connection.
Only credential-backed HTTPS endpoints can run directly. Never export OAuth sessions.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import yaml


def export(home):
    settings = yaml.safe_load((home / "profiles/desktop/cordis.patch.yml").read_text("utf-8"))
    providers = next(p["config"]["providers"] for p in settings if p.get("id") == "llm-pi-ai")
    keys = yaml.safe_load((home / ".credentials.yaml").read_text("utf-8"))
    routes, catalog = {}, {}
    for prefix, p in providers.items():
        protocol = p.get("api", "desktop")
        base = p.get("baseURL", "").rstrip("/")
        url = urlsplit(base)
        name = p.get("apiKeyEnv")
        candidates = [v[name] for v in keys.values() if name and isinstance(v, dict) and v.get(name)]
        suffix = {"openai-completions": "/chat/completions", "openai-responses": "/responses"}.get(protocol)
        for model in p.get("models", []):
            key = prefix + "/" + model["id"]
            if not re.fullmatch(r"[\w.:-]+/[\w./:-]+", key) or len(key) > 160 or key in catalog:
                raise ValueError("模型别名不合法或重复")
            efforts = model.get("reasoningEfforts") or {}
            meta = dict(
                provider=prefix,
                display=str(p.get("displayName") or prefix)[:80],
                label=str(model.get("name") or model["id"])[:120],
                protocol=protocol,
                context=model.get("contextWindow"),
                output=model.get("maxTokens"),
                efforts=[
                    ("off" if k is False else k)
                    for k in efforts
                    if k is False or k in ("off", "none", "minimal", "low", "medium", "high", "xhigh", "max")
                ],
            )
            catalog[key] = meta
            if (
                suffix
                and len(candidates) == 1
                and url.scheme == "https"
                and url.hostname
                and not any((url.username, url.password, url.query, url.fragment))
                and isinstance(candidates[0], str)
                and not re.search(r"\s", candidates[0])
            ):
                routes[key] = dict(url=base + suffix, key=candidates[0], model=model["id"])
    return dict(routes=routes, catalog=catalog)


# Store a single versioned bundle. Read the existing file separately for legacy aliases.
INSTALL = """import sys,json,os,tempfile
x=json.load(sys.stdin)
assert x['catalog']
os.umask(0o077)
with tempfile.NamedTemporaryFile('w',dir='.',delete=False) as f:
    json.dump(x,f,ensure_ascii=False)
    f.flush()
    os.fsync(f.fileno())
os.replace(f.name,'dsh.json')
"""


if __name__ == "__main__":
    import shlex

    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=Path.home() / ".dsh")
    parser.add_argument(
        "--update-bridge", action="store_true", help="Add DSH-only aliases to local connection.json"
    )
    parser.add_argument("--target")
    parser.add_argument("--identity")
    parser.add_argument("--port", type=int, default=32)
    args = parser.parse_args()
    result = export(args.home)
    print(
        "providers",
        len({v["provider"] for v in result["catalog"].values()}),
        "models",
        len(result["catalog"]),
        "direct",
        len(result["routes"]),
    )
    if args.target:
        if not re.fullmatch(r"[\w.-]+@[\w.-]+", args.target):
            parser.error("expected user@host")
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-p", str(args.port)]
        if args.identity:
            cmd += ["-i", args.identity]
        remote = (
            "cd -P /opt/forge-memory && docker run --rm -i --network none --read-only "
            "--user 10001:10001 --cap-drop ALL --security-opt no-new-privileges "
            '-v "$PWD/../forge-state/secrets:/data" -w /data forge-memory-api:latest python -c '
            + shlex.quote(INSTALL)
        )
        subprocess.run(cmd + [args.target, remote], input=json.dumps(result).encode(), check=True)
    if args.update_bridge:
        import os, tempfile, shutil

        target = Path.home() / ".forge-memory" / "connection.json"
        data = json.loads(target.read_text("utf-8-sig"))
        before = data.get("models", [])
        aliases = [m for m in result["catalog"] if m not in result["routes"]]
        after = list(dict.fromkeys(before + aliases))
        if len(after) > 30:
            raise ValueError("本机桥接通道数量超过 30")
        if before != after:
            backup = target.with_suffix(".pre-1.4.bak")
            if not backup.exists():
                shutil.copy2(target, backup)
            with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False, encoding="utf8") as f:
                json.dump({**data, "models": after}, f, ensure_ascii=False, indent=2)
            os.replace(f.name, target)
        print("bridge aliases added", len(after) - len(before))
