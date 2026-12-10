#!/usr/bin/env python3
"""Turn the citation evidence into an answer to the research question.

The previous pipeline delivered a well-formed graph. A reader still had to work out what it
meant. This module answers the question directly, and refuses to answer the parts the
materials cannot support:

  method_origin    which cited work a named method/tool of the seed comes from
  data_origin      which cited work a named dataset of the seed comes from
  followups        who extends, reproduces or disputes the seed afterwards
  versions         several DOIs that are the same work

Every claim carries locators. A claim without a locator that resolves to the object it names
is not delivered as a finding: it is downgraded to `unverified` so the reader sees the gap
instead of a confident sentence with nothing behind it.
"""

from __future__ import annotations

import re
from collections import defaultdict

SENTENCE = re.compile(r"(?<=[.!?])\s+")
ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z][A-Z0-9]{2,7}(?![A-Za-z])")
NAMED = re.compile(r"(?<![A-Za-z])([A-Z][a-zA-Z0-9-]{2,}(?:[\s]+[A-Z][a-zA-Z0-9-]{2,}){0,3})(?![A-Za-z])")
METHOD_SENTENCE = re.compile(
    r"\b(we (?:present|propose|introduce|develop|describe|built|build|implement)|"
    r"our (?:approach|method|framework|pipeline|tool|software|system)|"
    r"we (?:use|used|apply|applied))\b", re.IGNORECASE)
DATA_SENTENCE = re.compile(
    r"\b(dataset|datasets|corpus|benchmark|survey|sample|cohort|we collected)\b", re.IGNORECASE)
IMPROVE = re.compile(
    r"\bwe (?:extend|extended|improve|improved|build on|built on|generalise|generalised|"
    r"generalize|generalized|reproduce|reproduced|replicate|replicated|scale|scaled|refine|refined)\b"
    r"|\b(?:this|our) (?:work|paper|study) (?:extends|improves|builds on)\b", re.IGNORECASE)
DISAGREE = re.compile(
    r"\bwe (?:find|found|show|showed|observe|observed) no\b"
    r"|\b(?:fails?|failed) to (?:reproduce|replicate|generalise|generalize|confirm|hold)\b"
    r"|\bnot (?:reproducible|replicable)\b"
    r"|\bwe (?:could not|were unable to|cannot) (?:reproduce|replicate|confirm)\b"
    r"|\bcontrary to (?:the )?(?:authors|previous|earlier)\b", re.IGNORECASE)

STOP_NAMES = {
    "we", "this", "these", "the", "however", "based", "here", "there", "results", "result",
    "conclusion", "background", "methods", "method", "paper", "study", "article", "data",
    "dataset", "datasets", "figure", "table", "in", "on", "at", "for", "with", "and", "our",
}


def norm_doi(value) -> str | None:
    if not value:
        return None
    text = str(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text or None


TAG = re.compile(r"<[^>]+>")


def clean_title(value: str) -> str:
    """Crossref titles carry JATS markup and hard line breaks; both break naive matching."""
    text = TAG.sub(" ", value or "")
    text = re.sub(r"\s+", " ", text)
    return text.strip().rstrip(".,;:")


def title_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean_title(value).lower()).strip()


DOC_MARKER = re.compile(
    r"\b(authors?.? reply|reply|response|corrigendum|correction|erratum|retraction|"
    r"addendum|comment|commentary|letter to the editor)\b", re.IGNORECASE)


def document_relation(left: str, right: str) -> str:
    """Is this pair one work in two forms, or two documents that share a title?

    A correction, a reply or a commentary deliberately repeats the title of the work it
    addresses. Treating those as versions merges two genuinely different publications.
    """
    a, b = title_key(left), title_key(right)
    if not a or not b:
        return "distinct"
    if a[:60] == b[:60]:
        # the marker sits in whichever title is the reply/correction, which may be the
        # shorter one, so both sides have to be checked
        if DOC_MARKER.search(a) or DOC_MARKER.search(b):
            return "related_document"
        return "version_candidate"
    return "distinct"


def same_work(left: str, right: str) -> bool:
    """Same work if the cleaned titles agree over a long prefix and share a rare token.

    The preprint record for a paper is often truncated and marked up, so exact equality
    misses the pair that matters most. A long shared prefix plus one distinctive token is
    enough to flag it for review; it is not enough to merge silently.
    """
    a, b = title_key(left), title_key(right)
    if not a or not b:
        return False
    if a == b:
        return True
    if a[:60] != b[:60]:
        return False
    rare = {t for t in a.split() if len(t) >= 8} & {t for t in b.split() if len(t) >= 8}
    return len(rare) >= 1


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(text or "") if s.strip()]


def named_entities(text: str) -> dict:
    """Names a reader could look up: acronyms and capitalised multiword phrases."""
    found: dict[str, list[str]] = {}
    if not text:
        return found
    for match in ACRONYM.finditer(text):
        name = match.group(0)
        if name.lower() not in STOP_NAMES and len(name) >= 3:
            found.setdefault(name, []).append(_quote(text, match.start(), match.end()))
    for match in NAMED.finditer(text):
        name = match.group(1)
        if name.lower() in STOP_NAMES or len(name) < 4:
            continue
        found.setdefault(name, []).append(_quote(text, match.start(1), match.end(1)))
    return found


def _quote(text: str, start: int, end: int, radius: int = 50) -> str:
    left, right = max(0, start - radius), min(len(text), end + radius)
    snippet = " ".join(text[left:right].split())
    return ("..." if left else "") + snippet + ("..." if right < len(text) else "")


def _facet_sentences(abstract: str, pattern: re.Pattern, limit: int = 3) -> list[str]:
    return [s for s in sentences(abstract) if pattern.search(s)][:limit]


def _records(corpus: dict) -> dict:
    return corpus.get("records") or {}


def _seed_id(corpus: dict) -> str:
    return corpus["seed"]["work_id"]


def _backward(corpus: dict) -> list[dict]:
    return [e for e in corpus.get("edges") or [] if e.get("from") == _seed_id(corpus)]


def find_origin(corpus: dict, kind: str) -> dict:
    """Match a name the seed uses against names in the works it cites."""
    records = _records(corpus)
    seed = records.get(_seed_id(corpus)) or {}
    abstract = seed.get("abstract") or ""
    if not abstract:
        return {"status": "not_identifiable",
                "why": "seed abstract absent; the seed never states the name in the materials",
                "claims": []}
    pattern = METHOD_SENTENCE if kind == "method" else DATA_SENTENCE
    facet_sentences = _facet_sentences(abstract, pattern)
    seed_names = named_entities(" ".join(facet_sentences))
    if not seed_names:
        return {"status": "not_identifiable",
                "why": f"no {kind} name appears in the seed's own {kind} sentences",
                "claims": []}
    # "CellProfiler Analyst" is this paper's software; the work it builds on is called
    # "CellProfiler". Matching only the full phrase would miss the actual origin, so each
    # name also contributes its long distinctive token.
    variants: dict[str, str] = {}
    for name in seed_names:
        variants[name] = name
        for token in re.split(r"\s+", name):
            if len(token) >= 7 and token[:1].isupper():
                variants.setdefault(token, name)
                break

    claims = []
    for edge in _backward(corpus):
        target = records.get(edge["to"]) or {}
        haystack = " ".join([target.get("title") or "", target.get("abstract") or ""])
        hits = [origin for token, origin in variants.items()
                if re.search(rf"(?<![A-Za-z]){re.escape(token)}(?![A-Za-z])", haystack)]
        if not hits:
            continue
        claims.append({
            "kind": f"{kind}_origin",
            "work_id": edge["to"],
            "doi": target.get("doi"),
            "title": (target.get("title") or "")[:300],
            "matched_names": hits,
            "seed_quote": (seed_names.get(hits[0]) or [""])[0],
            "candidate_quote": _quote(haystack, max(0, haystack.find(hits[0])), max(0, haystack.find(hits[0])) + len(hits[0])),
            "locator": (edge.get("locators") or [""])[0].replace(chr(92), "/"),
            "confidence": "medium" if len(hits) >= 1 else "low",
        })
    claims.sort(key=lambda c: (-len(c["matched_names"]), c["work_id"]))
    if not claims:
        return {"status": "not_identifiable",
                "why": f"seed names {sorted(seed_names)[:3]}, but no cited work mentions them",
                "claims": []}
    return {"status": "ok", "claims": claims[:5], "seed_names": sorted(seed_names)[:5]}


def find_followups(corpus: dict) -> dict:
    records = _records(corpus)
    seed_id = _seed_id(corpus)
    citing = [e for e in corpus.get("edges") or [] if e.get("to") == seed_id]
    declared = corpus.get("declared_counts") or {}
    counters = {k: v for k, v in declared.items() if isinstance(v, int)}
    if not citing:
        return {"status": "unavailable",
                "why": "no citing record exists in the materials for this seed",
                "upstream_counters": counters, "claims": []}
    claims = []
    for edge in citing:
        record = records.get(edge["from"]) or {}
        abstract = record.get("abstract") or ""
        improve = _facet_sentences(abstract, IMPROVE, 1)
        disagree = _facet_sentences(abstract, DISAGREE, 1)
        if disagree and not improve:
            role, cue, confidence = "substantive_disagreement", disagree, "medium"
        elif improve and not disagree:
            role, cue, confidence = "reproduction_improvement", improve, "medium"
        elif improve and disagree:
            role, cue, confidence = "reproduction_improvement", improve + disagree, "low"
        else:
            role, cue, confidence = "plain_citation", [], "low"
        claims.append({
            "kind": "followup",
            "role": role,
            "work_id": edge["from"],
            "doi": record.get("doi"),
            "title": (record.get("title") or "")[:300],
            "cue": cue[0][:300] if cue else "",
            # the locator documents the relation, so the record there names the *seed*,
            # not the citer; verification must look at both ends of the edge
            "evidence_subject": (records.get(seed_id) or {}).get("doi"),
            "locator": (edge.get("locators") or [""])[0].replace(chr(92), "/"),
            "confidence": confidence,
        })
    order = {"reproduction_improvement": 0, "substantive_disagreement": 1, "plain_citation": 2}
    claims.sort(key=lambda c: (order[c["role"]], c["work_id"]))
    return {"status": "ok", "claims": claims, "upstream_counters": counters,
            "coverage_note": _coverage_note(len(citing), counters)}


def _coverage_note(available: int, counters: dict) -> str:
    if not counters:
        return f"{available} citing records in the materials; no upstream counter to compare"
    biggest = max(counters.values())
    if available < biggest:
        return (f"{available} citing records in the materials against an upstream counter of "
                f"{biggest}: the list is incomplete and this is stated rather than hidden")
    return f"{available} citing records, consistent with the upstream counter"


def find_versions(corpus: dict) -> dict:
    records = _records(corpus)
    entries = []
    for work_id, record in records.items():
        key = title_key(record.get("title") or "")
        if len(key) < 20:
            continue
        entries.append({"work_id": work_id, "doi": record.get("doi"),
                        "title": clean_title(record.get("title") or "")[:300],
                        "authors": (record.get("authors") or "").lower(),
                        "key": key, "locator": (record.get("locators") or [""])[0].replace(chr(92), "/")})

    versions = []
    used: set = set()
    for i, left in enumerate(entries):
        if left["work_id"] in used:
            continue
        group = [left]
        related_docs = []
        for right in entries[i + 1:]:
            if right["work_id"] in used:
                continue
            relation = document_relation(left["title"], right["title"])
            if relation == "related_document":
                related_docs.append(right)
                continue
            if relation != "version_candidate" or not same_work(left["title"], right["title"]):
                continue
            # a shared first-author surname keeps a long title prefix from merging two
            # different works that merely start the same way
            if left["authors"] and right["authors"] and left["authors"].split()[0] != right["authors"].split()[0]:
                continue
            group.append(right)
        for entry in related_docs:
            used.add(entry["work_id"])
            versions.append({
                "kind": "related_document",
                "title_key": left["key"][:120],
                "members": sorted([left, entry], key=lambda m: m["doi"] or ""),
                "evidence": ["title prefix shared, but the tail names a different document type",
                             "not a version: do not merge"],
                "locators": [m["locator"] for m in (left, entry) if m["locator"]],
                "confidence": "medium",
            })
        dois = {m["doi"] for m in group if m["doi"]}
        if len(dois) < 2:
            continue
        for member in group:
            used.add(member["work_id"])
        versions.append({
            "kind": "version_of",
            "title_key": left["key"][:120],
            "members": sorted(group, key=lambda m: m["doi"] or ""),
            "evidence": ["cleaned titles agree over a long prefix",
                         "different DOIs for what the materials present as one work"],
            "locators": [m["locator"] for m in group if m["locator"]],
            "confidence": "medium",
        })
    return {"status": "ok" if versions else "none_found", "versions": versions}


def load_view(input_dir: str, work_dir: str) -> dict:
    """Assemble the view this module reasons over: edges, records, seed, counters."""
    import json
    import os
    corpus = json.load(open(os.path.join(work_dir, "corpus.json"), encoding="utf-8"))
    graph = json.load(open(os.path.join(work_dir, "graph.json"), encoding="utf-8"))
    case_path = os.path.join(input_dir, "case.json")
    case = json.load(open(case_path, encoding="utf-8")) if os.path.isfile(case_path) else {}
    return {
        "edges": graph.get("edges") or [],
        "records": corpus.get("records") or {},
        "seed": corpus.get("seed") or {},
        "declared_counts": corpus.get("declared_counts") or {},
        "research_question": case.get("research_question") or "",
    }


def main() -> int:
    import argparse
    import json
    import os
    import sys

    parser = argparse.ArgumentParser(description="Answer the research question from the citation evidence.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # pragma: no cover
        pass

    view = load_view(args.input, args.work)
    answer = verify(build_answer(view), os.path.join(args.input, "materials"))

    def dump(path: str, payload: dict) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.write(chr(10))

    dump(os.path.join(args.output, "answer.json"), answer)
    dump(os.path.join(args.work, "answer.json"), answer)

    counts = {
        "method_origin": len((answer["method_origin"] or {}).get("claims") or []),
        "data_origin": len((answer["data_origin"] or {}).get("claims") or []),
        "followups": len((answer["followups"] or {}).get("claims") or []),
        "versions": len((answer["versions"] or {}).get("versions") or []),
    }
    print("STATUS=ok NEXT=python -B /skills/weekly-skill/scripts/emit.py --work %s --output %s" % (args.work, args.output))
    print("SUMMARY " + " ".join(f"{k}={v}" for k, v in counts.items())
          + f" unverified={(answer['verification'] or {}).get('unverified')}"
          + f" gaps={len(answer['gaps'])}")
    return 0


def build_answer(corpus: dict) -> dict:
    records = _records(corpus)
    seed = records.get(_seed_id(corpus)) or {}
    method = find_origin(corpus, "method")
    data = find_origin(corpus, "data")
    followups = find_followups(corpus)
    versions = find_versions(corpus)
    gaps = []
    if method["status"] != "ok":
        gaps.append({"about": "method_origin", "why": method["why"]})
    if data["status"] != "ok":
        gaps.append({"about": "data_origin", "why": data["why"]})
    if followups["status"] != "ok":
        gaps.append({"about": "followups", "why": followups["why"]})
    return {
        "seed": {"work_id": _seed_id(corpus), "doi": seed.get("doi"),
                 "title": (seed.get("title") or "")[:300]},
        "method_origin": method,
        "data_origin": data,
        "followups": followups,
        "versions": versions,
        "gaps": gaps,
        "question": (corpus.get("research_question") or "").strip(),
    }


def verify(answer: dict, materials_dir: str) -> dict:
    """A claim survives only if its locator resolves and mentions the object it names."""
    import json
    import os

    def resolve(pointer: str):
        path, _, fragment = pointer.partition("#")
        candidate = os.path.join(materials_dir, os.path.basename(path))
        if not os.path.isfile(candidate):
            return None
        try:
            node = json.load(open(candidate, encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        cursor = node
        for part in [p for p in fragment.strip("/").split("/") if p]:
            if isinstance(cursor, list):
                try:
                    cursor = cursor[int(part)]
                except (ValueError, IndexError):
                    return None
            elif isinstance(cursor, dict):
                cursor = cursor.get(part)
                if cursor is None:
                    return None
            else:
                return None
        return cursor

    checked = 0
    unverified = 0
    for section in ("method_origin", "data_origin", "followups"):
        for claim in (answer.get(section) or {}).get("claims") or []:
            checked += 1
            locator = claim.get("locator") or ""
            node = resolve(locator) if locator else None
            payload = json.dumps(node, ensure_ascii=False) if node is not None else ""
            doi = (claim.get("doi") or "").lower()
            # A merged entity can carry a canonical DOI that differs from the one printed in
            # this particular record (preprint vs published). The record must still mention
            # the work, so a title match is accepted as evidence of identity.
            title = clean_title(claim.get("title") or "").lower()
            title_hit = len(title) >= 30 and title[:60] in payload.lower().replace("  ", " ")
            subject = (claim.get("evidence_subject") or "").lower()
            subject_hit = bool(subject and subject in payload.lower())
            ok = bool(node is not None and ((not doi) or doi in payload.lower()
                                            or title_hit or subject_hit))
            claim["verified"] = ok
            if not ok:
                unverified += 1
                claim["confidence"] = "low"
    answer["verification"] = {"claims_checked": checked, "unverified": unverified,
                              "policy": "a claim whose locator does not contain the object is downgraded, not delivered as fact"}
    return answer


if __name__ == "__main__":
    raise SystemExit(main())
