#!/usr/bin/env python3
"""Fail if anything identifying is readable outside the encryption.

Run on the encrypted _site/. Collects, from the sources:
  - every original post folder and file name (post-ids.tsv)
  - every post's title, subtitle, description and categories (drafts included)
  - the site title and the default author
and fails if any of them appears in a file path under _site/ or in the
unencrypted part of any file (the StatiCrypt password page, site_libs/, ...).
Also fails unless every page's <title> is exactly PAGE_TITLE.

Usage: leak-check.py _site
"""
import html
import re
import sys
from pathlib import Path

PAGE_TITLE = "Private"
FIELD_RE = re.compile(r"^[ \t]*(title|subtitle|description|categories|author):[ \t]*(.*)$", re.M)
# StatiCrypt's ciphertext: one long hex string.
CIPHERTEXT_RE = re.compile(r"[0-9a-f]{64,}")


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"')
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def front_matter(path: Path) -> str:
    parts = path.read_text(encoding="utf-8").split("---", 2)
    return parts[1] if len(parts) == 3 else ""


def variants(s: str) -> set:
    """The forms a string can take once rendered: markdown and quotes stripped, HTML-escaped."""
    out = set()
    for v in {s, s.replace("*", ""), s.replace("*", "").replace("'", "’")}:
        out |= {v, html.escape(v, quote=False), html.escape(v)}
    return {v for v in out if len(v) >= 4}


def needles(root: Path) -> tuple:
    """(case-sensitive text needles, case-insensitive name needles)"""
    names = set()
    for line in (root / "post-ids.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.split("\t")
        if len(cols) < 2:
            sys.exit(f"leak-check.py: malformed post-ids.tsv line: {line!r}")
        names.add(cols[1])
        if len(cols) > 2:
            names |= {f.strip() for f in cols[2].split(",") if f.strip()}

    texts = set()
    sources = sorted(root.glob("posts/*/index.qmd")) + [root / "posts/_metadata.yml", root / "_quarto.yml"]
    for src in sources:
        meta = src.read_text(encoding="utf-8") if src.suffix == ".yml" else front_matter(src)
        found = dict()
        for key, value in FIELD_RE.findall(meta):
            found.setdefault(key, value)
        if src.suffix == ".qmd" and not unquote(found.get("title", "")):
            sys.exit(f"leak-check.py: could not read a title from {src}")
        for key, value in found.items():
            if key == "categories":
                texts |= set(re.findall(r'"([^"]+)"', value)) | set(re.findall(r"'([^']+)'", value))
            elif unquote(value):
                texts.add(unquote(value))
    # "Title: Subtitle" can be quoted in halves, so check each half too.
    texts |= {part.strip() for t in texts for part in t.split(": ") if len(part.strip()) >= 8}
    text_needles = set().union(*(variants(t) for t in texts))
    return text_needles, {n.lower() for n in names if len(n) >= 4}


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    site = Path(sys.argv[1]).resolve()
    root = Path(__file__).resolve().parent
    text_needles, name_needles = needles(root)
    problems = []

    for path in sorted(p for p in site.rglob("*") if p.is_file()):
        rel = path.relative_to(site).as_posix()
        for n in name_needles:
            if n in rel.lower():
                problems.append(f"{rel}: path contains original name {n!r}")
        content = CIPHERTEXT_RE.sub("", path.read_text(encoding="utf-8", errors="ignore"))
        for n in text_needles:
            if n in content:
                problems.append(f"{rel}: contains {n!r}")
        lowered = content.lower()
        for n in name_needles:
            if n in lowered:
                problems.append(f"{rel}: contains original name {n!r}")
        if path.suffix == ".html":
            titles = re.findall(r"<title>(.*?)</title>", content, re.S | re.I)
            if titles != [PAGE_TITLE]:
                problems.append(f"{rel}: <title> is {titles!r}, expected [{PAGE_TITLE!r}]")

    if problems:
        print("\n".join(sorted(set(problems))), file=sys.stderr)
        sys.exit(f"leak-check.py: {len(set(problems))} problem(s); not publishing")
    print(f"leak-check.py: OK ({len(text_needles)} text and {len(name_needles)} name patterns, "
          f"{sum(1 for p in site.rglob('*') if p.is_file())} files checked)")


if __name__ == "__main__":
    main()
