"""Check live Markdown docs: balanced fenced code blocks, language tags, relative file links.

Usage:
    .\\.venv\\Scripts\\python.exe -X utf8 -m tools.check_docs [files ...]

With no arguments it checks the live docs list below. Checks:
1. Fenced code blocks are balanced and every opening fence has a language tag.
2. Relative Markdown links point to an existing regular file (directory links fail).
   http(s), mailto and pure-anchor links are ignored.
3. Square-bracketed plain text that is not a Markdown link target is ignored.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS = (
    "AGENTS.md",
    "README.md",
    "docs/plan/README.md",
    "docs/plan/20270102_printed_digits_recognizer_plan.md",
    "tools/training/printed_digits/README.md",
    "tools/training/printed_digits/labels/README.md",
)

FENCE_RE = re.compile(r"^\s*(```+|~~~+)(.*)$")
INLINE_CODE_RE = re.compile(r"`+[^`]*`+")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def _strip_link_target(raw: str) -> str:
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    # Drop an optional Markdown link title: (path "title")
    match = re.match(r"^(\S+)(?:\s+[\"'].*[\"'])?$", target)
    if match:
        target = match.group(1)
    return target


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    fence_char = ""
    fence_len = 0
    fence_line = 0
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        fence = FENCE_RE.match(line)
        if fence:
            marker, info = fence.group(1), fence.group(2).strip()
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                fence_line = lineno
                if not info:
                    errors.append(f"{path}:{lineno}: code fence is missing a language tag")
            elif marker[0] == fence_char and len(marker) >= fence_len and not info:
                in_fence = False
            continue
        if in_fence:
            continue
        stripped = INLINE_CODE_RE.sub("", line)
        for match in LINK_RE.finditer(stripped):
            target = _strip_link_target(match.group(1))
            if not target or target.startswith("#") or SCHEME_RE.match(target):
                continue
            if target.startswith("//"):
                continue
            clean = target.split("#", 1)[0].split("?", 1)[0]
            if not clean:
                continue
            resolved = (path.parent / clean).resolve()
            if not resolved.exists():
                errors.append(f"{path}:{lineno}: broken relative link: {target}")
            elif not resolved.is_file():
                errors.append(f"{path}:{lineno}: link points to a directory, not a file: {target}")
    if in_fence:
        errors.append(f"{path}:{fence_line}: unclosed code fence")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files",
        nargs="*",
        help="Markdown files to check (default: the live docs list)",
    )
    args = parser.parse_args(argv)
    if args.files:
        targets = [Path(p) if Path(p).is_absolute() else (REPO_ROOT / p) for p in args.files]
    else:
        targets = [REPO_ROOT / p for p in DEFAULT_DOCS]
    errors: list[str] = []
    for path in targets:
        if not path.is_file():
            errors.append(f"{path}: file not found")
            continue
        errors.extend(check_file(path))
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1
    print(f"check_docs ok ({len(targets)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
