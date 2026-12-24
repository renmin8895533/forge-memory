"""Install the pinned local overlay into a DSH profile without resetting unrelated plugins.

The profile's existing settings and credentials are never copied into this repo. On
Windows a junction is used for the vendored package; pnpm also understands the link:
record on the next install. Re-run to upgrade a Forge-managed copy.
"""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

from install import install

NAME = "dsh-novel-forge"
SPEC = "link:vendor/" + NAME
VERSION = "1.15.16"
SHA512 = "ykSUD03X0HjSYTCWQMFViXdfDK7iuBEu73TLXKujiSOODh2CUb4lf6W7Mn9JJUmvFCCDkva8DutL0adplsG0jg=="
URL = f"https://registry.npmjs.org/{NAME}/-/{NAME}-{VERSION}.tgz"
MARK = ".forge-memory-package"


def fetch(dest, package=None):
    if package:
        raw = Path(package).read_bytes()
    else:
        with urlopen(URL, timeout=90) as f:
            raw = f.read(20_000_000)
    if base64.b64encode(hashlib.sha512(raw).digest()).decode() != SHA512:
        raise ValueError("npm 包校验失败，安装已取消")
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for item in archive:
            parts = item.name.split("/")
            if (
                not item.isfile()
                or len(parts) < 2
                or parts[0] != "package"
                or any(s in ("", ".", "..") or "\\" in s or ":" in s for s in parts)
            ):
                raise ValueError("npm 文件路径异常")
            output = dest.joinpath(*parts[1:])
            if not output.resolve().is_relative_to(dest.resolve()):
                raise ValueError("npm 文件路径越界")
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(item) as source, output.open("xb") as target:
                shutil.copyfileobj(source, target)
    install(dest)
    for target in (
        "client.js",
        "index.js",
        "server-api.js",
        "skill-registration.js",
        "forge-routes.js",
        "forge-memory.js",
        "forge-connection.js",
    ):
        subprocess.run(["node", "--check", str(dest / "lib" / target)], check=True)
    (dest / MARK).write_text("0.8.0\n", encoding="utf-8")


def atomic(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(raw)
    try:
        os.replace(tmp, path)
    finally:
        if tmp.is_file():
            tmp.unlink()


def update_lock(raw):
    text = raw.decode("utf-8")
    if re.search(r"(?m)^      ['\"]?dsh-novel-forge['\"]?:", text):
        if SPEC not in text:
            raise ValueError("已有不同的锻炉锁定版本，请先迁移到独立 profile")
        return raw
    newline = "\r\n" if "\r\n" in text else "\n"
    anchor = re.search(r"(?m)^importers:\s*\r?\n  \.:\s*\r?\n    dependencies:\r?\n", text)
    if not anchor:
        raise ValueError("不支持该 pnpm 锁文件格式；请用 DSH 插件管理器登记本地包")
    lines = newline.join(
        ["      " + NAME + ":", "        specifier: " + SPEC, "        version: " + SPEC, ""]
    )
    return (text[: anchor.end()] + lines + text[anchor.end() :]).encode()


def link(path, target):
    path.parent.mkdir(exist_ok=True)
    if os.name == "nt":
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "New-Item -ItemType Junction -Path $env:FM_LINK -Target $env:FM_TARGET -ErrorAction Stop | Out-Null",
            ],
            env=dict(os.environ, FM_LINK=str(path), FM_TARGET=str(target)),
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        path.symlink_to(target, target_is_directory=True)


def unlink(path, target):
    if path.resolve() != target.resolve():
        raise ValueError("无法核对插件链接目标")
    if path.is_symlink():
        path.unlink()
    elif os.name == "nt" and os.path.realpath(path) != str(path):
        path.rmdir()  # junction only; target is preserved
    else:
        raise ValueError("预期为插件链接")


@contextmanager
def changes(profile):
    pkg = profile / "package.json"
    lock = profile / "pnpm-lock.yaml"
    vendor = profile / "vendor" / NAME
    modules = profile / "node_modules" / NAME
    for p in (pkg, lock, vendor.parent, modules.parent):
        if not p.resolve().is_relative_to(profile):
            raise ValueError("profile 链接越界")
    raw = pkg.read_bytes()
    cfg = json.loads(raw.decode("utf-8-sig"))
    bundles = cfg["dsh"]["profile"]["bundles"]
    deps = cfg.setdefault("dependencies", {})
    if deps.get(NAME) not in (None, SPEC) or (vendor.exists() and not (vendor / MARK).is_file()):
        raise ValueError("检测到已有锻炉插件，请先备份并迁移原包")
    if vendor.resolve() != vendor or vendor.is_symlink():
        raise ValueError("vendor 目标不是本地目录")
    if os.path.lexists(modules) and modules.resolve() != vendor:
        raise ValueError("已有其他锻炉包占用 node_modules")
    if bundles.count(NAME) > 1:
        raise ValueError("锻炉重复注册")
    deps[NAME] = SPEC
    if NAME not in bundles:
        bundles.append(NAME)
    expected = {pkg: raw}
    updates = {pkg: (json.dumps(cfg, indent=2, ensure_ascii=False) + "\n").encode()}
    if lock.is_file():
        expected[lock] = lock.read_bytes()
        updates[lock] = update_lock(expected[lock])
    backup = profile / ".forge-memory-backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if not backup.resolve().is_relative_to(profile):
        raise ValueError("备份位置越界")
    backup.mkdir(parents=True)
    for p, content in expected.items():
        (backup / p.name).write_bytes(content)
    vendor.parent.mkdir(exist_ok=True)
    created = False
    replaced = False
    updated = []
    try:
        if vendor.is_dir():
            vendor.rename(backup / NAME)
        yield vendor, backup
        if not (vendor / MARK).is_file():
            raise ValueError("扩展构建未完成")
        replaced = True
        if not os.path.lexists(modules):
            link(modules, vendor)
            created = True
        for p, content in updates.items():
            if p.read_bytes() != expected[p]:
                raise RuntimeError("profile 正在被修改，已撤回本次安装")
            if content != expected[p]:
                atomic(p, content)
                updated.append(p)
    except BaseException:
        for p in updated:
            if p.read_bytes() == updates[p]:
                atomic(p, expected[p])
        if created:
            unlink(modules, vendor)
        if replaced and vendor.is_dir():
            vendor.rename(backup / "incomplete")
        if (backup / NAME).is_dir() and not vendor.exists():
            (backup / NAME).rename(vendor)
        raise


def configure(profile, package=None):
    profile = profile.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=profile, prefix=".forge-build-") as path:
        staged = Path(path) / NAME
        fetch(staged, package)
        with changes(profile) as (vendor, backup):
            staged.rename(vendor)
    print("DSH profile:", profile)
    print("Backup:", backup)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", type=Path, default=Path.home() / ".dsh" / "profiles" / "desktop")
    parser.add_argument("--package", type=Path, help="Local npm tarball with the pinned SHA-512")
    args = parser.parse_args()
    configure(args.profile, args.package)
