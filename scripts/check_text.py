"""Inspect UTF-8 text for copy/paste issues or paragraph patterns. Read only."""

import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata as ud


def inspect_line(line, number):
    scripts = set()
    start = 0
    for pos, char in enumerate(line + " ", 1):
        category = ud.category(char)
        name = ud.name(char, "CONTROL")
        if category.startswith("L"):
            if not start:
                start = pos
            script = name.split(" ", 1)[0]
            if script in ("LATIN", "CYRILLIC"):
                scripts.add(script)
        elif not category.startswith("M"):
            if len(scripts) == 2:
                yield dict(line=number, column=start, kind="mixed_alphabets",
                           length=pos - start)
            start = 0
            scripts.clear()

        if char == "\ufffd":
            kind = "replacement"
        elif char == "\u00ad":
            kind = "soft_hyphen"
        elif ud.bidirectional(char) in {
            "LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"
        } or char in "\u200e\u200f\u061c":
            kind = "direction"
        elif category == "Cf" or (category == "Cc" and char != "\t"):
            kind = "format_or_control"
        elif category == "Zs" and char not in " \u00a0\u202f\u2007":
            kind = "unusual_space"
        else:
            continue
        yield dict(line=number, column=pos, kind=kind,
                   code=f"U+{ord(char):04X}", name=name)


def inspect_structure(lines):
    """Group literal word matches. Thresholds only select passages to review."""
    groups = {}
    short = []
    start = None
    words = []
    for number, line in enumerate(lines + [""], 1):
        if line.strip():
            if start is None:
                start = number
            words.extend(re.findall(r"[^\W_]+(?:['’ʼ-][^\W_]+)*", line.casefold()))
            continue
        if start is None:
            continue

        if len(words) >= 3:
            for kind, edge in (("opening", words[:3]), ("ending", words[-3:])):
                groups.setdefault((kind, tuple(edge)), []).append(start)
        if 1 <= len(words) <= 5:
            short.append(start)
        else:
            if len(short) >= 3:
                yield dict(kind="short_run", lines=short)
            short = []
        start = None
        words = []
    if len(short) >= 3:
        yield dict(kind="short_run", lines=short)
    for (kind, _), positions in groups.items():
        if len(positions) >= 3:
            yield dict(kind=kind, lines=positions)


def read_text(path):
    data = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    if b"\x00" in data or data.startswith((b"%PDF-", b"PK\x03\x04")):
        raise ValueError("Expected plain UTF-8 text, not a binary file or container.")
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", action="store_true",
                        help="Check plain-text paragraphs instead of Unicode characters")
    parser.add_argument("file", help="UTF-8 text path or - for stdin")
    args = parser.parse_args()
    try:
        text = read_text(args.file)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    lines = text.split("\n")
    if args.structure:
        matches = sorted(inspect_structure(lines), key=lambda item: item["lines"][0])
        print(json.dumps({"mode": "structure", "count": len(matches), "findings": matches}))
        return
    findings = [hit for i, line in enumerate(lines, 1) for hit in inspect_line(line, i)]
    print(json.dumps({"count": len(findings), "findings": findings}))


if __name__ == "__main__":
    main()
