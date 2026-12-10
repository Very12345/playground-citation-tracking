#!/usr/bin/env python3
"""Stage 1 - read the case, ingest every material file, and resolve the seed identity.

Outputs ``<work>/corpus.json``: normalised records, backward/forward edge seeds with a
JSON-pointer locator per edge, and the seed candidates with confidence and conflicts.

Nothing is fetched from the network here. Every statement traces to a file and a pointer.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _common as C  # noqa: E402
import time

try:
    import pdfrefs
except ImportError:  # pragma: no cover - helper is shipped alongside
    pdfrefs = None


def locate_materials(input_dir: str, case: dict | None) -> list[str]:
    """Prefer the case's own material list; otherwise discover JSON/text files."""
    found: list[str] = []
    if case:
        for entry in case.get("materials") or []:
            if not isinstance(entry, str):
                continue
            path = entry if os.path.isabs(entry) else os.path.join(input_dir, entry)
            if os.path.isdir(path):
                for root, _dirs, files in os.walk(path):
                    found.extend(os.path.join(root, name) for name in sorted(files))
            elif os.path.isfile(path):
                found.append(path)
    if found:
        return found
    for root, _dirs, files in os.walk(input_dir):
        for name in sorted(files):
            if name.lower().endswith((".json", ".bib", ".ris", ".csv", ".xml", ".pdf", ".txt", ".md")):
                found.append(os.path.join(root, name))
    return found


def sniff(payload) -> str:
    """Classify a parsed material file by its shape, not by its name."""
    node = payload
    if isinstance(node, dict):
        for wrapper in ("response", "work", "message"):
            if isinstance(node.get(wrapper), dict):
                node = node[wrapper]
                break
    if not isinstance(node, dict):
        return "unknown"
    if "works" in node and isinstance(node.get("works"), dict):
        return "abstract_bundle"
    if "referenceList" in node:
        return "europepmc_references"
    if "resultList" in node:
        return "europepmc_results"
    if "reference" in node and ("DOI" in node or "title" in node):
        return "crossref_work"
    return "unknown"


def pointer(file_label: str, suffix: str) -> str:
    return f"{file_label}#{suffix}"


def iter_records(kind: str, node: dict, file_label: str):
    """Yield (work_id, record, locator, role, parent).

    ``parent`` is the work that asserted the reference (None means the case's own seed).
    This is what makes a two-layer traversal possible: layer-2 references keep the DOI of
    the work they came from, so the edge is (parent -> referenced), not (seed -> referenced).
    """
    if kind == "crossref_work":
        doi = C.norm_doi(node.get("DOI"))
        title = (node.get("title") or [""])[0] if isinstance(node.get("title"), list) else node.get("title", "")
        year = _year(node.get("issued"))
        yield (
            "doi:" + doi if doi else "title:" + C.title_key(title),
            {"title": title, "year": year, "doi": doi, "authors": C.surname(node.get("author"))},
            pointer(file_label, "/work"),
            "seed",
            None,
        )
        parent_doi = C.norm_doi(node.get("DOI")) or file_label
        for index, ref in enumerate(node.get("reference") or []):
            ref_doi = C.norm_doi(ref.get("DOI"))
            ref_title = (ref.get("article-title") or ref.get("volume-title")
                         or ref.get("unstructured") or "")
            ref_year = _year(ref.get("year"))
            native = ref_doi or C.title_key(ref_title) or (ref.get("key") or f"idx{index}")
            # An entry with no DOI and no title still exists in the reference list. Give it
            # an id scoped to its parent so it neither collapses into other bare entries
            # nor silently disappears from the graph.
            anon = not ref_doi and not C.title_key(ref_title)
            work = (("doi:" + ref_doi) if ref_doi
                    else ("anon:" + str(parent_doi) + "#" + str(ref.get("key") or index)) if anon
                    else ("title:" + C.title_key(ref_title)))
            yield (
                work,
                {
                    "title": ref_title[:400],
                    "year": ref_year,
                    "doi": ref_doi,
                    "authors": C.surname(ref.get("author")),
                    "unstructured": bool(ref.get("unstructured")),
                    "native": native,
                },
                pointer(file_label, f"/work/reference/{index}"),
                "backward",
                ("doi:" + doi) if doi else None,
            )

    elif kind == "abstract_bundle":
        for doi, item in (node.get("works") or {}).items():
            norm = C.norm_doi(doi)
            if not norm or not isinstance(item, dict):
                continue
            yield (
                "doi:" + norm,
                {
                    "title": (item.get("title") or "")[:400],
                    "abstract": (item.get("abstract") or "")[:6000],
                    "doi": norm,
                    "native": norm,
                },
                pointer(file_label, f"/works/{doi}"),
                "abstract",
                None,
            )

    elif kind == "europepmc_references":
        for index, ref in enumerate((node.get("referenceList") or {}).get("reference") or []):
            ref_doi = C.norm_doi(ref.get("doi"))
            title = ref.get("title") or ""
            native = ref_doi or ref.get("id") or C.title_key(title) or f"idx{index}"
            yield (
                ("doi:" + ref_doi) if ref_doi else (f"epmc:{ref.get('source')}:{ref.get('id')}" if ref.get("id") else "title:" + C.title_key(title)),
                {
                    "title": title[:400],
                    "year": _year(ref.get("pubYear")),
                    "doi": ref_doi,
                    "authors": C.surname(ref.get("authorString")),
                    "native": native,
                },
                pointer(file_label, f"/response/referenceList/reference/{index}"),
                "backward",
                None,
            )

    elif kind == "europepmc_results":
        for index, hit in enumerate((node.get("resultList") or {}).get("result") or []):
            hit_doi = C.norm_doi(hit.get("doi"))
            title = hit.get("title") or ""
            pmid = hit.get("pmid") or hit.get("id")
            work = ("doi:" + hit_doi) if hit_doi else (f"epmc:{hit.get('source')}:{pmid}" if pmid else "title:" + C.title_key(title))
            yield (
                work,
                {
                    "title": title[:400],
                    "year": _year(hit.get("pubYear")),
                    "doi": hit_doi,
                    "authors": C.surname(hit.get("authorString")),
                    "pmid": pmid,
                    "native": hit_doi or pmid,
                },
                pointer(file_label, f"/response/resultList/result/{index}"),
                "self_or_forward",
                None,
            )


def _year(value):
    if value is None or value == "":
        return None
    if isinstance(value, list):
        value = value[0] if value else None
        if isinstance(value, list):
            value = value[0] if value else None
    try:
        return int(str(value)[:4])
    except (TypeError, ValueError):
        return None


def _add_record(work, record, locator, role, source_kind, records, roles, seed_records, forward) -> None:
    """Fold one parsed record into the corpus, keeping every source and locator."""
    # A record with neither an identifier nor a title cannot be a node: it would create an
    # unnamed entry ("title:") that no reviewer can resolve.
    if not work or work in ("title:", "doi:None", "doi:"):
        return
    # Merge rather than replace: the same work arrives from several files (bibliographic
    # record, abstract bundle, citation list), and each carries a different field. Losing
    # the abstract because a later file has no abstractText is a silent data loss.
    existing = dict(records.get(work) or {})
    merged = dict(existing)
    for key, value in record.items():
        if value not in (None, "", [], {}):
            merged[key] = value
        elif key not in merged:
            merged[key] = value
    merged["work_id"] = work
    merged["sources"] = sorted(set(existing.get("sources", []) + [source_kind]))
    merged["locators"] = sorted(set(existing.get("locators", []) + [locator]))
    records[work] = merged
    roles.setdefault(work, role)
    if role == "seed":
        seed_records.append(merged)
    elif role == "self_or_forward":
        forward.append({"citing": work, "locator": locator, "source": source_kind})


def resolve_seed(declared: dict, seed_records: list[dict], all_records: dict, roles: dict) -> tuple[dict | None, list[dict]]:
    """Match the declared seed against ingested records; keep every candidate, flag conflicts."""
    candidates: list[dict] = []
    declared_doi = C.norm_doi(declared.get("doi"))
    declared_title = C.title_key(declared.get("title") or "")
    declared_pmid = str(declared.get("pmid") or "").strip()

    # Nothing declared at all: adopt the single unambiguous seed-role record instead of
    # returning nothing. Marked as auto-detected so the reviewer knows the origin.
    if not declared_doi and not declared_title and not declared_pmid and seed_records:
        auto = seed_records[0]
        resolved = dict(all_records.get(auto["work_id"]) or auto)
        resolved["work_id"] = auto["work_id"]
        return resolved, [
            {
                "work_id": auto["work_id"],
                "title": (auto.get("title") or "")[:300],
                "confidence": 0.5,
                "conflict": "auto_detected_without_declaration",
            }
        ]

    for record in seed_records:
        confidence = 0.0
        if declared_doi and record["doi"] == declared_doi:
            confidence = 1.0
        elif declared_pmid and str(record.get("pmid")) == declared_pmid:
            confidence = 0.95
        elif declared_title and C.title_key(record["title"]) == declared_title:
            confidence = 0.75
        if confidence <= 0:
            continue
        candidates.append(
            {
                "work_id": record["work_id"],
                "title": record.get("title", "")[:300],
                "confidence": confidence,
                "conflict": "",
            }
        )

    # Same title, different DOI anywhere in the corpus => surface it, never merge silently.
    if declared_title:
        for work, record in all_records.items():
            if record.get("doi") and record["doi"] != declared_doi and C.title_key(record.get("title", "")) == declared_title:
                candidates.append(
                    {
                        "work_id": work,
                        "title": record.get("title", "")[:300],
                        "confidence": 0.4,
                        "conflict": "same_title_different_doi",
                    }
                )

    if not candidates and (declared_doi or declared_title):
        # The declaration itself is evidence: keep the seed and say it came from case.json
        # rather than from a material record, so edges can still attach to a real identity.
        work = ("doi:" + declared_doi) if declared_doi else ("title:" + declared_title)
        record = {
            "work_id": work,
            "title": declared.get("title") or "",
            "year": _year(declared.get("year")),
            "doi": declared_doi,
            "authors": "",
            "pmid": declared_pmid or None,
            "sources": ["case_json"],
            "locators": ["case.json#/seed"],
            "declared_only": True,
        }
        all_records.setdefault(work, record)
        roles.setdefault(work, "seed")
        candidates.append(
            {
                "work_id": work,
                "title": (declared.get("title") or "")[:300],
                "confidence": 0.6,
                "conflict": "declared_without_material_record",
            }
        )
        return record, candidates

    if not candidates:
        return None, []

    candidates.sort(key=lambda item: (-item["confidence"], item["work_id"]))
    best = candidates[0]
    resolved = dict(all_records.get(best["work_id"]) or {})
    resolved["work_id"] = best["work_id"]
    if not resolved.get("doi") and declared_doi:
        resolved["doi"] = declared_doi
    return resolved, candidates


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input")
    parser.add_argument("--work")
    parser.add_argument("--output")
    args = parser.parse_args()
    started = time.time()
    paths = C.resolve_paths(args)
    C.ensure_dir(paths["work"])

    case, contract, problems = C.load_case(paths["input"])
    if case is None:
        # No case.json: still deliver. The materials are evidence on their own; a missing
        # contract is recorded as a gap rather than used as a reason to return nothing.
        problems.extend([
            "case.json missing: contract unknown, emitted with the skill's default structure",
        ])
        case = {
            "case_id": os.path.basename(os.path.normpath(paths["input"])) or "unknown-case",
            "seed": {},
            "materials": [],
            "output_contract": C.DEFAULT_CONTRACT,
        }

    materials = locate_materials(paths["input"], case)
    if not materials:
        C.die("NO_INPUT", "case.json lists no readable material files")

    records: dict[str, dict] = {}
    roles: dict[str, str] = {}
    backward: list[dict] = []
    forward: list[dict] = []
    raw_backward: list[dict] = []
    seed_records: list[dict] = []
    parsed_files: list[dict] = []
    unparsed: list[str] = []
    declared_counts: dict[str, int] = {}

    def add_record(work, record, locator, role, source_kind):  # noqa: F811 - closes over run state
        return _add_record(work, record, locator, role, source_kind,
                           records, roles, seed_records, forward)

    for path in materials:
        label = os.path.relpath(path, paths["input"])

        # PDF materials: extract the reference list if any extractor is available.
        if pdfrefs is not None and path.lower().endswith(".pdf"):
            result = pdfrefs.extract_references(path)
            parsed_files.append({"file": label, "kind": "pdf_references", "method": result.get("method", "none")})
            if result.get("problem"):
                unparsed.append(f"{label}: {result['problem']}")
            for entry in result.get("entries") or []:
                work = ("doi:" + entry["doi"]) if entry.get("doi") else ("title:" + C.title_key(entry.get("title") or ""))
                add_record(
                    work,
                    {
                        "title": entry.get("title") or "",
                        "year": entry.get("year"),
                        "doi": entry.get("doi"),
                        "authors": entry.get("authors") or "",
                        "native": entry.get("raw", "")[:120],
                        "metadata_confidence": entry.get("metadata_confidence", "low"),
                    },
                    f"{label}#ref[{entry['index']}]",
                    "backward",
                    "pdf_references",
                )
                if work not in ("title:", "doi:", "doi:None"):
                    raw_backward.append({"parent": None, "to": work, "locator": f"{label}#ref[{entry['index']}]", "source": "pdf_references"})

            # A PDF whose front matter prints a DOI can supply the seed identity when
            # case.json declares none. Only used as a fallback: a declared DOI always wins.
            declared_now = C.declared_seed(case)
            if not C.norm_doi(declared_now.get("doi")) and not (declared_now.get("title") or "").strip():
                hint = pdfrefs.extract_seed_hint(path)
                hint_doi = C.norm_doi(hint.get("doi"))
                if hint_doi:
                    add_record(
                        "doi:" + hint_doi,
                        {"title": "", "year": None, "doi": hint_doi, "authors": "",
                         "native": f"{label}#front", "declared_only": True},
                        f"{label}#front",
                        "seed",
                        "pdf_frontmatter",
                    )
            continue
        try:
            payload = C.read_json(path)
        except (json.JSONDecodeError, UnicodeDecodeError):
            unparsed.append(label)
            continue
        kind = sniff(payload)
        node = payload
        for wrapper in ("response", "work", "message"):
            if isinstance(node.get(wrapper), dict):
                node = node[wrapper]
                break
        if kind == "unknown":
            unparsed.append(label)
            continue
        parsed_files.append({"file": label, "kind": kind})

        # Upstream counters are evidence about coverage gaps, never about the graph itself.
        if kind == "crossref_work":
            count = node.get("is-referenced-by-count")
            # Only the seed's own record may supply the seed's upstream counter. A
            # second-layer file carries its own cited-by count and would otherwise
            # overwrite the seed's (observed: 31 replaced by 64).
            file_doi = C.norm_doi(node.get("DOI"))
            seed_doi = C.norm_doi(C.declared_seed(case).get("doi"))
            if isinstance(count, int) and (seed_doi is None or file_doi == seed_doi or "crossref_is_referenced_by_count" not in declared_counts):
                declared_counts["crossref_is_referenced_by_count"] = count
        elif kind == "europepmc_results":
            hit_count = node.get("hitCount")
            if isinstance(hit_count, int):
                declared_counts["europepmc_citation_hits"] = hit_count
            for hit in (node.get("resultList") or {}).get("result") or []:
                cited_by = hit.get("citedByCount")
                if isinstance(cited_by, int) and C.norm_doi(hit.get("doi")) == C.norm_doi((case.get("seed") or {}).get("doi")):
                    declared_counts["europepmc_cited_by_count"] = cited_by

        for work, record, locator, role, parent in iter_records(kind, node, label):
            add_record(work, record, locator, role, kind)
            if role == "backward" and work not in ("title:", "doi:", "doi:None"):
                raw_backward.append({"parent": parent, "to": work, "locator": locator, "source": kind})

    declared = C.declared_seed(case)
    seed, candidates = resolve_seed(declared, seed_records, records, roles)

    if seed is None:
        # Last resort: a PDF with no declared identity still has a reference list worth
        # delivering. Adopt the file itself as a synthetic seed so the graph forms, and
        # mark it unresolved so nobody mistakes the filename for a verified identity.
        pdf_files = [item["file"] for item in parsed_files if item.get("kind") == "pdf_references"]
        if pdf_files:
            pseudo = "file:" + os.path.basename(pdf_files[0])
            seed = {"work_id": pseudo, "title": "", "year": None, "doi": None, "authors": "",
                    "sources": ["pdf_filename"], "locators": [pdf_files[0]], "synthetic": True}
            records.setdefault(pseudo, dict(seed))
            roles.setdefault(pseudo, "seed")
            candidates = [{
                "work_id": pseudo,
                "title": "",
                "confidence": 0.3,
                "conflict": "pdf_only_without_declared_seed",
            }]
            problems.append("seed identity could not be verified; the PDF file itself is used as the graph root")

    for item in forward:
        pass  # forward edges are materialised once the seed identity is known

    # Backward edges: seed -> referenced work. Rebuild only from reference-role locators.
    seed_work = (seed or {}).get("work_id")
    backward_edges: list[dict] = []
    seen_edges: set[tuple] = set()
    layer2 = 0
    for raw in raw_backward:
        parent = raw.get("parent") or seed_work
        if parent is None:
            continue
        target = raw["to"]
        if parent == target:
            continue
        key = (parent, target)
        if key in seen_edges:
            continue
        seen_edges.add(key)
        record = records.get(target) or {}
        if raw.get("parent"):
            layer2 += 1
        backward_edges.append(
            {
                "from": parent,
                "to": target,
                "relation": "cites",
                "direction": "backward",
                "sources": record.get("sources", [raw.get("source")]),
                "locator": raw["locator"],
            }
        )

    forward_edges: list[dict] = []
    if seed:
        for item in forward:
            if item["citing"] == seed.get("work_id"):
                continue
            record = records.get(item["citing"]) or {}
            forward_edges.append(
                {
                    "from": item["citing"],
                    "to": seed["work_id"],
                    "relation": "cites",
                    "direction": "forward",
                    "sources": record.get("sources", []),
                    "locator": item["locator"],
                }
            )

    corpus = {
        "case_id": case.get("case_id") or "unknown-case",
        "declared_seed": declared,
        "seed": seed,
        "seed_candidates": candidates,
        "records": records,
        "backward_edges": backward_edges,
        "layer2_edges": layer2,
        "forward_edges": forward_edges,
        "files": parsed_files,
        "unparsed": unparsed,
        "declared_counts": declared_counts,
        "problems": problems,
        "input_dir": paths["input"],
    }
    size = C.write_json(os.path.join(paths["work"], "corpus.json"), corpus)

    state = "ok"
    code = None
    if seed is None:
        state, code = "partial", "SEED_UNRESOLVED"
    elif unparsed:
        state, code = "partial", "PARSE_PARTIAL"

    C.record_timing(paths["work"], "ingest", time.time() - started, records=len(records),
                    backward=len(backward_edges), forward=len(forward_edges))
    C.emit_status(
        state,
        next_command=C.next_command("expand.py", work=paths["work"]),
        code=code,
        hint=(f"{len(unparsed)} unparsed file(s)" if unparsed else None),
        records=len(records),
        backward=len(backward_edges),
        forward=len(forward_edges),
        seed_candidates=len(candidates),
        bytes=size,
    )
    if seed is None:
        print("SUMMARY seed unresolved: no declared DOI/title matched any material record")
    else:
        print(f"SUMMARY seed={seed['work_id']} title={(seed.get('title') or '')[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
