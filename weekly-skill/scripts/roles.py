#!/usr/bin/env python3
"""Label every citation edge with what it does for the research question.

A direction alone ("this is backward") says where an edge points, not what it is worth.
The labels here are the ones a reader acts on, and each is decided by a recorded cue, never
by recency or citation count:

  method_origin / dataset_origin   a work the seed's own abstract names as its method or data
  prior_work                       a cited work with no such name match
  improvement                      a citing work that claims to extend, reproduce or scale
  critique                         a citing work that reports a negative or failed result
  application                      a citing work with no such claim
  other                            a lateral or otherwise unlabelled relation

`basis` carries the evidence for the label: the matched name with its quote, or the sentence.
"""

from __future__ import annotations

import re

IMPROVE = re.compile(
    r"\bwe (?:extend|extended|improve|improved|build on|built on|generalise|generalised|"
    r"generalize|generalized|reproduce|reproduced|replicate|replicated|scale|scaled|refine|refined)\b"
    r"|\b(?:this|our) (?:work|paper|study|article) (?:extends|improves|builds on)\b", re.IGNORECASE)
DISAGREE = re.compile(
    r"\bwe (?:find|found|show|showed|observe|observed) no\b"
    r"|\b(?:fails?|failed) to (?:reproduce|replicate|generalise|generalize|confirm|hold)\b"
    r"|\bnot (?:reproducible|replicable)\b"
    r"|\bwe (?:could not|were unable to|cannot) (?:reproduce|replicate|confirm)\b"
    r"|\bcontrary to (?:the )?(?:authors|previous|earlier)\b", re.IGNORECASE)
METHOD_SENTENCE = re.compile(
    r"\b(we (?:present|propose|introduce|develop|describe|built|build|implement)|"
    r"our (?:approach|method|framework|pipeline|tool|software|system)|we (?:use|used|apply|applied))\b",
    re.IGNORECASE)
DATA_SENTENCE = re.compile(
    r"\b(dataset|datasets|corpus|benchmark|survey|sample|cohort|we collected)\b", re.IGNORECASE)
SENTENCE = re.compile(r"(?<=[.!?])\s+")
ACRONYM = re.compile(r"(?<![A-Za-z])[A-Z][A-Z0-9]{2,7}(?![A-Za-z])")
NAMED = re.compile(r"(?<![A-Za-z])([A-Z][a-zA-Z0-9-]{2,}(?:[\s]+[A-Z][a-zA-Z0-9-]{2,}){0,3})(?![A-Za-z])")
STOP = {"we", "this", "these", "the", "however", "based", "here", "results", "conclusion",
        "background", "methods", "method", "paper", "study", "article", "data", "dataset",
        "figure", "table", "our"}


def _quote(text: str, start: int, end: int, radius: int = 45) -> str:
    left, right = max(0, start - radius), min(len(text), end + radius)
    return " ".join(text[left:right].split())


def names(text: str) -> dict:
    """Names a reader could look up: acronyms and capitalised phrases."""
    found: dict[str, str] = {}
    if not text:
        return found
    for match in ACRONYM.finditer(text):
        value = match.group(0)
        if len(value) >= 3 and value.lower() not in STOP:
            found.setdefault(value, _quote(text, match.start(), match.end()))
    for match in NAMED.finditer(text):
        value = match.group(1)
        if len(value) >= 4 and value.lower() not in STOP:
            found.setdefault(value, _quote(text, match.start(1), match.end(1)))
    return found


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(text or "") if s.strip()]


def seed_vocabulary(seed_abstract: str) -> tuple[dict, dict]:
    """Names the seed uses when talking about its method and about its data."""
    method_text = " ".join(s for s in _sentences(seed_abstract) if METHOD_SENTENCE.search(s))
    data_text = " ".join(s for s in _sentences(seed_abstract) if DATA_SENTENCE.search(s))
    return names(method_text), names(data_text)


def label_edge(edge: dict, seed_id: str, seed_abstract: str, other_title: str,
               other_abstract: str) -> dict:
    """Return {role, basis} for one edge.

    `other_*` is always the record at the far end of the edge from the seed: the citing work
    for a forward edge, the cited work for a backward edge. Passing the seed's own record here
    would judge a citing paper by the seed's abstract.
    """
    haystack = f"{other_title or ''} {other_abstract or ''}"

    if edge.get("to") == seed_id:
        citing = other_abstract or ""
        for sentence in _sentences(citing):
            if DISAGREE.search(sentence):
                return {"role": "critique", "basis": sentence[:240]}
        for sentence in _sentences(citing):
            if IMPROVE.search(sentence):
                return {"role": "improvement", "basis": sentence[:240]}
        return {"role": "application",
                "basis": "" if citing else "no abstract in the materials, so no claim can be read"}

    if edge.get("from") == seed_id:
        # "CellProfiler Analyst" is this paper's software; the work it builds on is
        # "CellProfiler", so the long distinctive token counts as a match too
        method_names, data_names = seed_vocabulary(seed_abstract)
        for name in list(method_names) + [t for n in method_names for t in n.split() if len(t) >= 7]:
            if re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", haystack):
                return {"role": "method_origin", "basis": f"{name} | {method_names.get(name, '')}"[:240]}
        for name in list(data_names) + [t for n in data_names for t in n.split() if len(t) >= 7]:
            if re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", haystack):
                return {"role": "dataset_origin", "basis": f"{name} | {data_names.get(name, '')}"[:240]}
        return {"role": "prior_work",
                "basis": "cited by the seed; no name match with its method or data sentences"}

    return {"role": "other", "basis": "lateral relation, not a seed edge"}


def label_all(edges: list[dict], records: dict, seed_id: str) -> dict:
    seed = records.get(seed_id) or {}
    seed_abstract = seed.get("abstract") or ""
    counts: dict[str, int] = {}
    for edge in edges:
        # the far end of the edge, never the seed itself
        other_id = edge.get("from") if edge.get("to") == seed_id else edge.get("to")
        other = records.get(other_id) or {}
        result = label_edge(edge, seed_id, seed_abstract,
                            other.get("title") or "", other.get("abstract") or "")
        edge["role"] = result["role"]
        edge["role_basis"] = result["basis"]
        counts[result["role"]] = counts.get(result["role"], 0) + 1
    method_names, data_names = seed_vocabulary(seed_abstract)
    return {
        "counts": counts,
        "seed_has_abstract": bool(seed_abstract),
        "vocabulary": {"method": sorted(method_names)[:8], "data": sorted(data_names)[:8]},
        "taxonomy": ["method_origin", "dataset_origin", "prior_work", "improvement",
                     "critique", "application", "other"],
        "note": ("roles come from the seed's own wording and from claim sentences; "
                 "no role is assigned from recency or citation count"),
    }
