"""Refuse a commit that would put a private address, hostname or token in the shipped tree.

Success criterion 8: the public repo contains no address, hostname or token of the deployer's.
Patterns that are anyone's (private IPv4 ranges, long high-entropy strings) live here. Names that
are one deployer's (hosts, domains) live in `.sweep-names`, gitignored, one per line, matched as
whole words without regard to case. `.sweep-allow` (committed) lists literal phrases that are
removed before matching, for legitimate text that contains a listed name.

Usage: python scripts/sweep.py FILE...   (pre-commit passes the staged files)
"""

import re
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS: dict[str, re.Pattern[str]] = {
    "private address": re.compile(
        r"\b(?:10(?:\.\d{1,3}){3}"
        r"|192\.168(?:\.\d{1,3}){2}"
        r"|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}"
        r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])(?:\.\d{1,3}){2})\b"
    ),
    # 32 or more token characters with at least one digit and one letter, so long
    # snake_case identifiers pass and keys and hashes do not. A run made of whole words and
    # whole numbers joined by - or _ (`numeric-9-plus-box-multiple-outline`, `printer-3d-nozzle`)
    # is an identifier; a key, hash or UUID mixes letters and digits inside a longer segment
    # and is still caught.
    "token-shaped string": re.compile(
        r"(?<![\w-])"
        r"(?!(?:[A-Za-z]+|\d+|\w{1,2})(?:[-_](?:[A-Za-z]+|\d+|\w{1,2}))*(?![\w-]))"
        r"(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{32,}(?![\w-])"
    ),
}


def read_lines(path: Path) -> list[str]:
    """Non-empty, non-comment lines of an optional list file."""
    if not path.exists():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def name_pattern(names: Iterable[str]) -> re.Pattern[str] | None:
    """One case-insensitive whole-word pattern for every listed name."""
    escaped = [re.escape(n) for n in names]
    if not escaped:
        return None
    return re.compile(r"(?<![\w-])(?:" + "|".join(escaped) + r")(?![\w-])", re.IGNORECASE)


def findings(text: str, names: re.Pattern[str] | None, allow: list[str]) -> list[tuple[int, str]]:
    """(line number, what matched) for every hit in text."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        for phrase in allow:
            line = line.replace(phrase, "")
        checks = dict(PATTERNS)
        if names is not None:
            checks["listed name"] = names
        for label, pattern in checks.items():
            for match in pattern.finditer(line):
                hits.append((number, f"{label}: {match.group(0)}"))
    return hits


def main(argv: list[str]) -> int:
    """Check each file; print every hit; exit 1 if there was one."""
    names = name_pattern(read_lines(ROOT / ".sweep-names"))
    allow = read_lines(ROOT / ".sweep-allow")
    if names is None:
        print("sweep: no .sweep-names; checking addresses and tokens only", file=sys.stderr)
    failed = False
    for arg in argv:
        path = Path(arg)
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for number, what in findings(text, names, allow):
            print(f"{arg}:{number}: {what}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
