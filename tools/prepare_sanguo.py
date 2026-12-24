"""Prepare the public-domain Chinese novel from Gutenberg #23950 for a reproducible benchmark.
Fetch https://www.gutenberg.org/cache/epub/23950/pg23950.txt separately.
Requires opencc-python-reimplemented. No network access or book files in the repo.
"""

import argparse
import hashlib
import re
from pathlib import Path

from opencc import OpenCC


def prepare(raw):
    text = raw.decode("utf-8-sig").replace("\r", "")
    start = text.index("第一回：")
    end = text.index("End of Project Gutenberg", start)
    lines = []
    body = re.sub(r"(?m)^(?=第.{1,6}回[：:])", "\n\n", text[start:end])
    for para in re.split(r"\n\s*\n", body.strip()):
        # Gutenberg wraps lines every ~40 characters. Preserve real paragraphs.
        lines.append("".join(line.strip() for line in para.splitlines()))
    result = OpenCC("t2s").convert("\n".join(lines)) + "\n"
    if len(re.findall(r"(?m)^第.{1,6}回[：:]", result)) != 120:
        raise ValueError("unexpected source edition, inspect chapter headings")
    return result


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("source", type=Path)
    arg.add_argument("output", type=Path)
    args = arg.parse_args()
    raw = args.source.read_bytes()
    book = prepare(raw)
    print("Source SHA256", hashlib.sha256(raw).hexdigest())
    print("Characters", len(book), "paragraphs", len(book.splitlines()))
    args.output.write_text(book, encoding="utf-8", newline="\n")
