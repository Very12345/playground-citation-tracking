#!/usr/bin/env python3
"""Read a citation graph that lives inside case.json itself.

Not every case hands us Crossref or Europe PMC responses. A case may carry the graph
directly, under names like ``papers``/``records``/``works`` with ``edges``, ``links``,
``citation_edges`` or ``reference_graph`` beside them, and a paper may carry its own
``references``/``cited_by`` lists. Node endpoints are often internal ids (``P1``) rather than
DOIs, so both sides have to be resolved before anything can be matched.

This module only *finds and normalises*; the caller keeps ownership of how records and edges
enter the corpus.

Nothing here guesses: unknown containers are reported so the caller can list them as
unparsed rather than silently dropping the whole case.
"""

from __future__ import annotations

import re

CONTAINER_KEYS = ("papers", "records", "works", "nodes", "candidates", "documents",
                  "publications", "entries", "items", "paper_list", "bibliography")
EDGE_KEYS = ("edges", "links", "citations", "citation_edges", "reference_graph", "referencegraph",
             "citation_graph", "graph_edges", "relations", "edge_list")
NESTED_OUT = ("references", "reference_list", "reference_list_entries", "cited_works",
              "referenced_works", "cites", "bibliography")
NESTED_IN = ("cited_by", "citedby", "citing_works", "incoming_citations", "citations_in")

ID_KEYS = ("id", "paper_id", "paperid", "key", "node_id", "nodeid", "work_id", "workid",
           "record_id", "local_id")
DOI_KEYS = ("doi", "DOI", "Doi")
TITLE_KEYS = ("title", "article-title", "article_title", "name")
YEAR_KEYS = ("year", "pub_year", "publication_year", "issued", "date")
ABSTRACT_KEYS = ("abstract", "abstractText", "abstract_text", "summary")
AUTHOR_KEYS = ("authors", "author", "authorString", "author_string")

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>）,，；;]+")


def _first(node: dict, keys) -> object:
    for key in keys:
        if isinstance(node, dict) and key in node and node[key] not in (None, "", [], {}):
            return node[key]
    return None


def _clean_doi(value) -> str | None:
    if not value:
        return None
    text = str(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text.rstrip(".,;") or None


def _year(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, list):
        value = value[0] if value else None
        if isinstance(value, list):
            value = value[0] if value else None
    match = re.search(r"(1[89]\d{2}|20\d{2})", str(value))
    return int(match.group(1)) if match else None


def _authors(value) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        return value[:200]
    if isinstance(value, list):
        names = []
        for item in value:
            if isinstance(item, dict):
                names.append(str(item.get("family") or item.get("name") or item.get("surname") or ""))
            else:
                names.append(str(item))
        return "; ".join(n for n in names if n)[:200]
    if isinstance(value, dict):
        return str(value.get("family") or value.get("name") or "")[:200]
    return ""


def find_container(case: dict) -> tuple[list[dict], str]:
    """The list of paper objects, wherever the case happens to keep it."""
    if not isinstance(case, dict):
        return [], ""
    for key in CONTAINER_KEYS:
        block = case.get(key)
        if isinstance(block, list) and block and all(isinstance(x, dict) for x in block):
            return block, key
        if isinstance(block, dict) and block:
            values = list(block.values())
            if values and all(isinstance(x, dict) for x in values):
                return values, key
    # a single nested container, e.g. {"data": {"papers": [...]}}
    for key, value in case.items():
        if isinstance(value, dict):
            found, where = find_container(value)
            if found:
                return found, f"{key}.{where}"
    return [], ""


def work_id(paper: dict) -> str:
    """Canonical id: DOI when there is one, else a local id, else the title."""
    doi = _clean_doi(_first(paper, DOI_KEYS))
    if doi:
        return "doi:" + doi
    for key in ID_KEYS:
        value = paper.get(key)
        if isinstance(value, (str, int)) and str(value).strip():
            return "id:" + str(value).strip()
    title = str(_first(paper, TITLE_KEYS) or "")
    return "title:" + re.sub(r"[^a-z0-9]+", " ", title.lower()).strip() if title else ""


def record_of(paper: dict) -> dict:
    title = str(_first(paper, TITLE_KEYS) or "")
    if isinstance(_first(paper, TITLE_KEYS), list):
        title = str((_first(paper, TITLE_KEYS) or [""])[0])
    return {
        "title": title[:400],
        "year": _year(_first(paper, YEAR_KEYS)),
        "doi": _clean_doi(_first(paper, DOI_KEYS)),
        "authors": _authors(_first(paper, AUTHOR_KEYS)),
        "abstract": str(_first(paper, ABSTRACT_KEYS) or "")[:6000],
        "native": str(_first(paper, ID_KEYS) or ""),
    }


def _endpoint(value, by_local: dict) -> str:
    """Resolve an edge endpoint, which may be an internal id or a DOI."""
    if isinstance(value, dict):
        value = _first(value, DOI_KEYS + ID_KEYS + TITLE_KEYS)
    text = str(value or "").strip()
    if not text:
        return ""
    if text in by_local:
        return by_local[text]
    doi = _clean_doi(text) or (_clean_doi(DOI_RE.search(text).group(0)) if DOI_RE.search(text) else None)
    if doi:
        return "doi:" + doi
    return "id:" + text


def _edge_pairs(block) -> list[tuple[str, str, str]]:
    """(source, target, note) triples out of whatever edge representation is present."""
    out: list[tuple[str, str, str]] = []
    if isinstance(block, list):
        for item in block:
            if isinstance(item, dict):
                source = _first(item, ("source", "from", "citing", "citing_id", "src", "start"))
                target = _first(item, ("target", "to", "cited", "cited_id", "dst", "end"))
                if source is not None and target is not None:
                    out.append((str(source), str(target), str(item.get("direction") or "")))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                out.append((str(item[0]), str(item[1]), ""))
    elif isinstance(block, dict):
        for source, targets in block.items():
            if isinstance(targets, list):
                for target in targets:
                    out.append((str(source), str(target), ""))
            elif isinstance(targets, str):
                out.append((str(source), targets, ""))
    return out


def harvest(case: dict) -> dict:
    """Nodes and edges held inside the case, normalised and ready to register."""
    papers, where = find_container(case)
    nodes: list[dict] = []
    by_local: dict[str, str] = {}
    for paper in papers:
        wid = work_id(paper)
        if not wid:
            continue
        for key in ID_KEYS:
            local = paper.get(key)
            if isinstance(local, (str, int)) and str(local).strip():
                by_local.setdefault(str(local).strip(), wid)
        nodes.append({"work_id": wid, "record": record_of(paper), "local": paper})

    edges: list[dict] = []
    notes: list[str] = []
    for key in EDGE_KEYS:
        for source, target, note in _edge_pairs(case.get(key)):
            edges.append({"from": _endpoint(source, by_local), "to": _endpoint(target, by_local),
                          "locator": f"case.json#/{key}", "direction_hint": note})

    for node in nodes:
        paper = node["local"]
        for key in NESTED_OUT:
            for source, target, note in _edge_pairs(paper.get(key)):
                # endpoints inside a nested list are usually bare ids or DOIs
                edges.append({"from": node["work_id"], "to": _endpoint(target, by_local),
                              "locator": f"case.json#{key}", "direction_hint": "cites"})
        for key in NESTED_IN:
            for source, target, note in _edge_pairs(paper.get(key)):
                edges.append({"from": _endpoint(target, by_local), "to": node["work_id"],
                              "locator": f"case.json#{key}", "direction_hint": "cites"})

    deduped: dict[tuple, dict] = {}
    for edge in edges:
        if not edge["from"] or not edge["to"] or edge["from"] == edge["to"]:
            continue
        deduped.setdefault((edge["from"], edge["to"]), edge)

    if not nodes and case:
        notes.append("no paper container found in case.json (looked for "
                     + ", ".join(CONTAINER_KEYS) + ")")
    return {"nodes": nodes, "edges": list(deduped.values()), "container": where, "notes": notes}
