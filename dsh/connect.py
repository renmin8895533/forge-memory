"""Create a per-user DSH connection. No secrets are stored in this profile."""

import argparse
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from setup_profile import atomic


def configure(args):
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*", args.target):
        raise ValueError("expected user@host")
    if not all(1 <= port <= 65535 for port in [args.port, args.local, args.remote]):
        raise ValueError("invalid port")
    models = list(dict.fromkeys(args.model))
    if len(models) > 30 or not all(re.fullmatch(r"[\w.-]+/[\w./:-]+", m) for m in models):
        raise ValueError("expected DSH provider/model")
    ssh = dict(target=args.target, port=args.port, localPort=args.local, remotePort=args.remote)
    cmd = [
        "ssh",
        "-T",
        "-p",
        str(args.port),
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=8",
    ]
    if args.identity:
        ssh["identity"] = str(args.identity.expanduser().resolve(strict=True))
        cmd += ["-i", ssh["identity"]]
    subprocess.run([*cmd, args.target, "test -r /opt/forge-memory/.env"], check=True, timeout=15)
    dest = Path.home() / ".forge-memory" / "connection.json"
    dest.parent.mkdir(exist_ok=True)
    if dest.is_file():
        backup = dest.with_suffix(".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        shutil.copyfile(dest, backup)
        print("Backup", backup)
    data = dict(
        ssh=ssh, models=models, reasoningEfforts={m: args.effort for m in models} if args.effort else {}
    )
    atomic(dest, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())
    print("Saved", dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("--identity", type=Path)
    parser.add_argument("--port", type=int, default=32)
    parser.add_argument("--local", type=int, default=18766)
    parser.add_argument("--remote", type=int, default=8765)
    parser.add_argument("--model", action="append", default=[])
    parser.add_argument("--effort", choices=["low", "medium", "high"])
    configure(parser.parse_args())
