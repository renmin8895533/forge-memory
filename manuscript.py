"""Deterministic chapter boundaries. Preserve the manuscript between headings."""

import hashlib
import re
from pathlib import Path

NUM = r"零〇○Ｏ一二三四五六七八九十百千万萬两兩壹贰叁肆伍陆柒捌玖拾佰仟廿卅0-9０-９"
HEADING = re.compile(
    rf"(?im)^[\t \u3000]*(?:#{{1,6}}[\t \u3000]*)?"
    rf"(?:(?:第[{NUM}]+[卷部][\t \u3000]+)?第[\t \u3000]*[{NUM}]+[\t \u3000]*[章回节節篇]"
    r"|chapter\s+[0-9ivxlcdm]+(?:\b|[：:]))[^\n]{0,150}$"
)
MAX_CHARS = 12_000_000


def read_book(path):
    path = Path(path)
    if path.stat().st_size > MAX_CHARS * 4:
        raise ValueError("稿件过大，请分册导入")
    data = path.read_bytes()
    encodings = ("utf-16",) if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ("utf-8-sig", "gb18030")
    for codec in encodings:
        try:
            return data.decode(codec)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别稿件编码，请转换为 UTF-8")


def split_chapters(text):
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip() or "\x00" in text:
        raise ValueError("稿件为空或包含二进制数据")
    if len(text) > MAX_CHARS:
        raise ValueError("稿件过大，请分册导入")
    cuts = [0, *(m.start() for m in HEADING.finditer(text)), len(text)]
    return [text[a:b] for a, b in zip(cuts, cuts[1:], strict=False) if text[a:b].strip()]


def preview(text):
    parts = split_chapters(text)
    return {
        "chapters": len(parts),
        "chars": sum(map(len, parts)),
        "digest": hashlib.sha256("".join(parts).encode()).hexdigest(),
        "headings": [
            {"chapter": i, "title": body.strip().split("\n", 1)[0][:100], "chars": len(body)}
            for i, body in enumerate(parts, 1)
        ],
    }
