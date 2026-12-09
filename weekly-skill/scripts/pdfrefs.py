#!/usr/bin/env python3
"""Reference-list extraction from a PDF, used when the seed's provenance is only a PDF.

The goal is not perfect bibliographic parsing. It is to surface each reference with a
locator (page / entry index) and whatever identifiers the text actually contains, and to
say plainly when a field could not be recovered. A reference with a DOI is a strong edge;
one without is still an honest, checkable entry marked `metadata_confidence=low`.

Text extraction tries, in order: the ``pdftotext`` CLI, ``pypdf``, ``pdfminer``. Anything
unavailable is skipped without failing the run.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>,;]+)", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(references|reference list|bibliography|literature cited|参考文献|參照文献)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
ENTRY_START_RE = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[.)]\s)")


def extract_text(path: str) -> tuple[str | None, str]:
    """Return (text, method). method is 'none' when nothing worked."""
    binary = shutil.which("pdftotext")
    if binary:
        try:
            proc = subprocess.run(
                [binary, "-layout", "-enc", "UTF-8", path, "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
            )
            if proc.returncode == 0 and proc.stdout and len(proc.stdout.strip()) > 200:
                return proc.stdout, "pdftotext"
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(path)
        chunks = []
        for page in reader.pages:
            chunks.append(page.extract_text() or "")
        text = "\n".join(chunks)
        if text.strip():
            return text, "pypdf"
    except Exception:  # noqa: BLE001 - optional dependency
        pass
    try:
        from pdfminer.high_level import extract_text as pdfminer_extract  # type: ignore

        text = pdfminer_extract(path)
        if text.strip():
            return text, "pdfminer"
    except Exception:  # noqa: BLE001 - optional dependency
        pass
    return None, "none"


def references_block(text: str) -> tuple[str, int]:
    """Return (block, char_offset) for the last References-like heading."""
    matches = list(HEADING_RE.finditer(text))
    if not matches:
        return "", 0
    last = matches[-1]
    return text[last.end():], last.end()


def split_entries(block: str) -> list[str]:
    """Split a references block into entries, preferring explicit numbering."""
    lines = block.splitlines()
    numbered: list[list[str]] = []
    current: list[str] = []
    saw_number = False
    for line in lines:
        if ENTRY_START_RE.match(line):
            saw_number = True
            if current:
                numbered.append(current)
            current = [line]
        elif current:
            current.append(line)
    if current:
        numbered.append(current)

    if saw_number and len(numbered) >= 3:
        return [" ".join(" ".join(item).split()) for item in numbered if len(" ".join(item).split()) > 20]

    # Fallback: blank-line separated paragraphs after the heading.
    paragraphs = [p.strip().replace("\n", " ") for p in re.split(r"\n\s*\n", block) if p.strip()]
    entries = [p for p in paragraphs if len(p.split()) > 15]
    return entries[:400]


def parse_entry(entry: str, index: int) -> dict:
    """Recover what the text supports; never invent a missing field."""
    doi_match = DOI_RE.search(entry)
    doi = doi_match.group(1).rstrip(".,;)").lower() if doi_match else None
    year_match = YEAR_RE.search(entry)
    year = int(year_match.group(1)) if year_match else None

    text = entry
    text = re.sub(r"^\s*(?:\[\d+\]|\d+[.)])\s*", "", text)
    if doi:
        text = text.replace(doi_match.group(1), "").strip()

    title = _guess_title(text)
    authors = _guess_authors(text)
    confidence = "medium" if doi else ("low" if title else "none")
    return {
        "index": index,
        "raw": entry[:600],
        "title": title,
        "doi": doi,
        "year": year,
        "authors": authors,
        "metadata_confidence": confidence,
    }


def _guess_title(text: str) -> str:
    """Recover the title for the bibliographic layouts PDFs actually use.

    A: Author, A. (2019). The title. Venue, 3(2), 1-10.
    B: Author Names. 2019. The title. Venue.
    D: Author Names. The title. Venue, year.   (NIPS style, year at the end)

    The year is a useful anchor but not a reliable one: page footers and trailing page
    ranges also look like years, so a clause is only accepted when it carries enough
    letters to be prose. Otherwise the whole entry is searched.
    """
    cleaned = " ".join(text.split())
    cleaned = re.sub(r"\s+\d{1,3}$", "", cleaned)  # trailing page number from the layout

    def usable(clause: str) -> bool:
        letters = sum(ch.isalpha() for ch in clause)
        return letters >= 12 and clause.count(",") <= 4 and not re.match(
            r"^(In|Proceedings of|Journal|arXiv|http|doi)", clause, re.I)

    candidates: list[str] = []
    year = YEAR_RE.search(cleaned)
    if year:
        tail = re.sub(r"^[\s.,;:)\]]+", "", cleaned[year.end():])
        candidates.extend(c for c in re.split(r"(?<=[.!?])\s+", tail) if c.strip() and usable(c))

    if not candidates:
        whole = [c.strip() for c in re.split(r"(?<=[.!?])\s+", cleaned) if c.strip()]
        candidates.extend(c for c in whole if usable(c))

    if candidates:
        best = max(candidates, key=lambda c: (sum(ch.isalpha() for ch in c) - 0.8 * c.count(",")))
        return best.strip(" .;,")[:240]

    # Last resort: the raw entry, so the reviewer sees exactly what the PDF said.
    return cleaned[:240].strip(" .;,")


def _guess_authors(text: str) -> str:
    """The author block is the first sentence in every style seen; the year is not reliable.

    NIPS-style entries read "Authors. Title. Venue, year.", so anchoring on the year pulls
    the title into the author field. The first sentence boundary is the better anchor.
    """
    cleaned = " ".join(text.split())
    first = re.split(r"(?<=[.!?])\s+", cleaned)[0] if cleaned else ""
    looks_like_names = (
        3 <= len(first) <= 170
        and ("," in first or " and " in first.lower() or len(first.split()) <= 8)
        and not first.lower().startswith(("the ", "a ", "an ", "we ", "this "))
    )
    if looks_like_names:
        return re.sub(r"^[\s.,;:]+", "", first).strip(" .;,").casefold()
    year = YEAR_RE.search(cleaned)
    head = cleaned[: year.start()] if year else cleaned[:160]
    return re.sub(r"^[\s.,;:]+", "", head).strip(" .;,").casefold()[:160]


def extract_references(path: str) -> dict:
    """Full pipeline for one PDF. Returns a dict with entries plus extraction evidence."""
    text, method = extract_text(path)
    if text is None:
        return {"file": os.path.basename(path), "method": "none", "entries": [],
                "problem": "no PDF text extractor available or the file is not text-bearing"}
    block, offset = references_block(text)
    if not block:
        return {"file": os.path.basename(path), "method": method, "entries": [],
                "problem": "no References/Bibliography heading found"}
    entries = [parse_entry(item, i) for i, item in enumerate(split_entries(block)) if item]
    return {
        "file": os.path.basename(path),
        "method": method,
        "heading_offset": offset,
        "entries": entries,
        "problem": "" if entries else "references heading found but no entry could be split",
    }

def extract_seed_hint(path: str) -> dict:
    """Seed identity from a PDF front matter, limited to a printed DOI.

    The title is deliberately NOT guessed: PDF headers carry licence and journal boilerplate
    that is indistinguishable from a title line, and a wrong title would poison identity
    matching. Without a DOI the caller keeps whatever case.json declared.
    """
    text, method = extract_text(path)
    if not text:
        return {"doi": None, "method": method}
    doi_match = DOI_RE.search(text[:2500])
    return {"doi": doi_match.group(1).rstrip(".,;)").lower() if doi_match else None, "method": method}
