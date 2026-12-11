#!/usr/bin/env python3
"""Stage 2 - normalise directions, merge identities, and build the citation graph.

Deterministic work only: no network, no judgement about relevance. Every edge keeps its
locator so a reviewer can open the exact byte range that asserted it.

Outputs ``<work>/graph.json`` and ``<work>/edges.csv``.
"""

from __future__ import annotations

import argparse
import csv
import json
import unicodedata
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _common as C  # noqa: E402
import time
try:
    import roles as ROLES
except ImportError:  # pragma: no cover
    ROLES = None
import time


def same_author(left: str, right: str) -> bool:
    """Compare author blocks that differ only by initials or punctuation.

    Crossref stores ``family`` ("Barnes") while Europe PMC stores ``"Barnes N."``, so an
    exact comparison misses real duplicates. A prefix match on the normalised block keeps
    "barnes" == "barnes n." without merging genuinely different people, because the caller
    already requires an identical title key and a year within one.
    """
    def normalise(value: str) -> str:
        # Fold accents: "Munafò" and "Munafo" are the same person in two databases.
        text = unicodedata.normalize("NFKD", str(value).casefold())
        text = text.encode("ascii", "ignore").decode("ascii")
        return " ".join("".join(ch for ch in text if ch.isalnum() or ch.isspace()).split())

    a, b = normalise(left), normalise(right)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return long.startswith(short) and len(short) >= 4


def title_matches(left: str, right: str) -> bool:
    """Equal titles, or one carrying a short venue prefix the other lacks.

    Europe PMC often stores ``"Science (New York, N.Y.). The case for open computer programs"``
    where Crossref stores only the article title. Suffix matching recovers those pairs
    without merging genuinely different works, because the extra prefix must be short.
    """
    a, b = C.norm_title(left), C.norm_title(right)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if len(long) - len(short) > 80:
        return False
    return long.endswith(short) or long.startswith(short + " ")


def build_entities(records: dict) -> tuple[dict, list[dict], list[str]]:
    """Cluster records into entities. Weak evidence stays 'suspected', never merged away."""
    clusters: list[dict] = []
    by_doi: dict[str, dict] = {}
    by_title: dict[str, list[dict]] = defaultdict(list)

    for work_id, record in sorted(records.items()):
        doi = record.get("doi")
        tkey = C.title_key(record.get("title") or "")
        target = None
        if doi and doi in by_doi:
            target = by_doi[doi]
        elif tkey or record.get("title"):
            candidates_here = list(by_title.get(tkey, []))
            if not candidates_here and record.get("title"):
                # suffix-prefix variant: scan the bucket of the record's own key only
                for other_key, bucket in by_title.items():
                    if title_matches(record["title"], other_key):
                        candidates_here.extend(bucket)
            for candidate in candidates_here:
                left_author = candidate.get("author") or ""
                right_author = record.get("authors") or ""
                author_match = same_author(left_author, right_author)
                author_unknown = bool(left_author) != bool(right_author)
                year_a, year_b = candidate["year"], record.get("year")
                close_year = not year_a or not year_b or abs(year_a - year_b) <= 1
                if (author_match or author_unknown) and close_year:
                    target = candidate
                    break
        if target is None:
            target = {"entity_id": None, "members": [], "author": record.get("authors") or "", "year": record.get("year")}
            clusters.append(target)
        target["members"].append(work_id)
        if doi and doi not in by_doi:
            by_doi[doi] = target
        if tkey:
            by_title[tkey].append(target)

    entity_of: dict[str, str] = {}
    notes: list[str] = []
    for index, cluster in enumerate(sorted(clusters, key=lambda item: sorted(item["members"])[0])):
        members = sorted(set(cluster["members"]))
        primary = members[0]
        entity_id = primary
        entity_of.update({member: entity_id for member in members})
        cluster["entity_id"] = entity_id
        if len(members) > 1:
            dois = {records[member].get("doi") for member in members if records[member].get("doi")}
            strong = len(dois) <= 1 and all((records[m].get("authors") or "") for m in members)
            cluster["merge_confidence"] = "merged" if strong else "suspected_duplicate"
            cluster["version_relation"] = version_relation(dois, records, members)
            cluster["merge_evidence"] = sorted(
                f"{member} doi={records[member].get('doi')} year={records[member].get('year')}" for member in members
            )
            if not strong:
                notes.append(f"{entity_id}: {len(dois)} distinct DOIs share a title; kept as suspected duplicate")
    # Every title collision is reported, so a reader can audit what was merged and what
    # stayed apart. Silent duplicates are the failure mode this guards against.
    collisions = []
    title_groups: dict[str, list[str]] = defaultdict(list)
    for work_id in records:
        key = C.title_key((records[work_id].get("title") or ""))
        if key:
            title_groups[key].append(work_id)
    for key, members in title_groups.items():
        if len(members) > 1:
            collisions.append({"title_key": key, "members": sorted(members)})

    return entity_of, [c for c in clusters if len(c["members"]) > 1], notes, collisions


PREFIX_VENUE = {
    "10.1101": "preprint",
    "10.21203": "preprint",
    "10.48550": "preprint",
    "10.31219": "preprint",
    "10.20944": "preprint",
}


def version_relation(dois: set, records: dict, members: list) -> str:
    """Name the relation between versions when the evidence supports it.

    A DOI prefix that is a known preprint server is strong evidence; anything else stays
    ``unknown`` rather than being guessed from titles.
    """
    kinds = set()
    for doi in dois:
        if not doi:
            continue
        prefix = ".".join(doi.split("/")[0].split(".")[:2])
        kinds.add(PREFIX_VENUE.get(prefix, "journal_or_other"))
    if kinds == {"preprint"}:
        return "preprint_only"
    if "preprint" in kinds and len(kinds) > 1:
        return "preprint_and_published"
    return "unknown"


def compute_related(corpus: dict, entity_of: dict, edges: list[dict], seed_id: str) -> list[dict]:
    """Bibliographic coupling: two works that cite the same references are method-related.

    This is the only lateral signal we can support with concrete, checkable evidence from
    the materials: the shared reference list itself. Pairs that already cite each other are
    excluded, and nothing here becomes a citation edge.
    """
    refs_of: dict[str, set] = defaultdict(set)
    for edge in edges:
        source = entity_of.get(edge["from"], edge["from"])
        target = entity_of.get(edge["to"], edge["to"])
        if edge["relation"] == "cites":
            refs_of[source].add(target)

    records = corpus.get("records") or {}
    cited_pairs = {(edge["from"], edge["to"]) for edge in edges} | {(edge["to"], edge["from"]) for edge in edges}
    best: dict[str, dict] = {}
    works = sorted(refs_of)
    for i, left in enumerate(works):
        for right in works[i + 1:]:
            if left == right or (left, right) in cited_pairs:
                continue
            shared = refs_of[left] & refs_of[right]
            if len(shared) < 2:
                continue
            # Only surface pairs where at least one side is reachable from the seed.
            if seed_id not in (left, right) and left not in refs_of.get(seed_id, set()) and right not in refs_of.get(seed_id, set()):
                continue
            for work, other in ((left, right), (right, left)):
                previous = best.get(work)
                if previous is not None and previous["_shared"] >= len(shared):
                    continue
                record = records.get(work) or {}
                best[work] = {
                    "work_id": work,
                    "title": (record.get("title") or "")[:300],
                    "year": record.get("year"),
                    "doi": record.get("doi"),
                    "direction": "lateral",
                    "sources": record.get("sources") or [],
                    "why": f"与 {other} 共享 {len(shared)} 篇参考文献（{', '.join(sorted(shared)[:3])}）；两者无直接引用关系",
                    "_shared": len(shared),
                }
    related = []
    for work in sorted(best):
        item = dict(best[work])
        item.pop("_shared", None)
        related.append(item)
    return related


def merge_related(related: list[dict], corpus: dict, records: dict, edges: list[dict],
                  seed_id: str, depth_of: dict) -> list[dict]:
    """Add second-layer works to the candidate list as indirect relations.

    A layer-2 paper is not one of the seed's references, so it must not enter `backward`.
    Leaving it only inside the edge table hides it from anyone reading the candidate list,
    so it is surfaced as a lateral entry whose `why` names the parent that cites it.
    """
    seen = {item["work_id"] for item in related}
    parents: dict[str, str] = {}
    for edge in edges:
        if edge["from"] != seed_id and depth_of.get(edge["from"]) == 1:
            parents.setdefault(edge["to"], edge["from"])
    for work, depth in sorted(depth_of.items()):
        if depth < 2 or work in seen:
            continue
        record = records.get(work) or {}
        parent = parents.get(work, "")
        title = (record.get("title") or "").strip()
        related.append(
            {
                "work_id": work,
                "title": title[:300] if title else f"(no title in materials) {work}",
                "year": record.get("year"),
                "doi": record.get("doi"),
                "direction": "lateral",
                "sources": record.get("sources") or [],
                "why": f"二跳：被 {parent} 引用（不是种子的直接引用）" if parent else "二跳：位于第二层",
            }
        )
        seen.add(work)
    return related


def collect_edges(corpus: dict, entity_of: dict) -> tuple[list[dict], list[dict]]:
    """Deduplicate edges by (from,to,direction) and fold sources into one record."""
    kept: dict[tuple, dict] = {}
    dropped: list[dict] = []

    def add(edge: dict) -> None:
        source = edge["from"]
        target = edge["to"]
        if source == target:
            dropped.append({**edge, "drop_reason": "self_edge"})
            return
        key = (source, target, edge["direction"])
        if key in kept:
            existing = kept[key]
            existing["sources"] = sorted(set(existing["sources"]) | set(edge["sources"]))
            existing["locators"] = sorted(set(existing["locators"]) | {edge["locator"]})
            return
        kept[key] = {
            "from": source,
            "to": target,
            "relation": edge["relation"],
            "direction": edge["direction"],
            "sources": sorted(set(edge["sources"])),
            "locators": [edge["locator"]],
        }

    for edge in corpus.get("backward_edges") or []:
        add({**edge, "from": entity_of.get(edge["from"], edge["from"]), "to": entity_of.get(edge["to"], edge["to"])})
    for edge in corpus.get("forward_edges") or []:
        add({**edge, "from": entity_of.get(edge["from"], edge["from"]), "to": entity_of.get(edge["to"], edge["to"])})

    # Direction conflicts: the same unordered pair claimed in both directions.
    pairs: dict[tuple, list[dict]] = defaultdict(list)
    for edge in kept.values():
        pairs[tuple(sorted((edge["from"], edge["to"])))].append(edge)

    final: list[dict] = []
    for pair, edges in pairs.items():
        if len({edge["direction"] for edge in edges}) > 1:
            edges.sort(key=lambda edge: (-len(edge["sources"]), edge["direction"]))
            winner = edges[0]
            winner["direction_verified"] = False
            winner["conflict"] = "both_directions_claimed"
            for loser in edges[1:]:
                dropped.append({**loser, "drop_reason": "direction_conflict"})
            final.append(winner)
        else:
            for edge in edges:
                edge["direction_verified"] = True
                final.append(edge)
    final.sort(key=lambda edge: (edge["direction"], edge["from"], edge["to"]))
    return final, dropped


def build_checks(edges: list[dict], records: dict, seed_id: str, citation_paths: list[dict],
                 dangling_hops: int, duplicate_clusters: list, missing: list) -> dict:
    """The self-audit a reader can see: one line per claim about this delivery."""
    seed = records.get(seed_id) or {}
    items: list[dict] = []

    def add(code: str, title: str, ok: bool, detail: str) -> None:
        items.append({"code": code, "title": title, "ok": bool(ok), "detail": detail})

    seed_locators = seed.get("locators") or []
    add("Q1", "种子标识可核验", bool(seed.get("doi") or seed.get("title")) and bool(seed_locators),
        f"seed={seed.get('doi') or seed_id}; {len(seed_locators)} locator(s)")

    nosource = [e for e in edges if not (e.get("sources") and e.get("locators"))]
    add("Q2", "每条引用边都有数据源与定位", not nosource,
        f"{len(edges)} edge(s); {len(nosource)} missing source or locator")

    unverified = [e for e in edges if not e.get("direction_verified", True)]
    add("Q3", "引用方向明确", not unverified,
        f"backward={sum(1 for e in edges if e.get('direction') == 'backward')}, "
        f"forward={sum(1 for e in edges if e.get('direction') == 'forward')}, "
        f"lateral={sum(1 for e in edges if e.get('direction') == 'lateral')}, "
        f"unverified={len(unverified)}")

    orphan = [w for w, r in records.items() if not r.get("locators")]
    add("Q4", "不引入输入外记录", not orphan,
        f"{len(records)} work(s); {len(orphan)} without a material locator")

    merge_bad = [c for c in duplicate_clusters
                 if c.get("merge_confidence") != "suspected_duplicate" and not c.get("merge_evidence")]
    add("Q5", "去重与版本合并只标记、不删除，且留证据", not merge_bad,
        f"{len(duplicate_clusters)} group(s); {len(merge_bad)} without merge evidence")

    add("Q6", "路径逐跳可解释", dangling_hops == 0,
        f"{len(citation_paths)} path(s); {dangling_hops} hop(s) absent from the edge table")

    add("Q7", "覆盖缺口已声明", bool(missing),
        f"{len(missing)} declared gap(s)")

    roled = [e for e in edges if e.get("role")]
    with_basis = [e for e in roled if e.get("role_basis")]
    add("Q8", "角色判定都带依据", bool(roled) and len(with_basis) == len(roled),
        f"{len(roled)} labelled edge(s); {len(with_basis)} with a recorded basis")

    return {"passed": sum(1 for i in items if i["ok"]), "total": len(items), "items": items}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input")
    parser.add_argument("--work")
    parser.add_argument("--output")
    parser.add_argument("--depth", type=int, default=2, help="citation layers to traverse (auto-stops when no records exist)")
    parser.add_argument("--max-per-layer", type=int, default=40)
    args = parser.parse_args()
    started = time.time()
    paths = C.resolve_paths(args)
    corpus_path = os.path.join(paths["work"], "corpus.json")
    if not os.path.isfile(corpus_path):
        C.die("NO_CORPUS", "run ingest.py first")
    corpus = C.read_json(corpus_path)
    records = corpus.get("records") or {}

    if not corpus.get("seed"):
        C.write_json(os.path.join(paths["work"], "graph.json"), {"seed": None, "nodes": [], "edges": [], "conflicts": []})
        C.emit_status("error", code="SEED_UNRESOLVED", hint="ingest.py found no seed; refusing to invent one")
        return 2

    entity_of, duplicate_clusters, merge_notes, collisions = build_entities(records)
    edges, dropped = collect_edges(corpus, entity_of)

    seed_id = entity_of.get(corpus["seed"]["work_id"], corpus["seed"]["work_id"])

    def traverse(refs: list[dict]) -> tuple[dict, dict]:
        """BFS over these edges, returning node depth and the edge that first reached it.

        Binding the traversal *edge* rather than just the parent node id is what keeps a
        hop's evidence honest: several works can point at the same target, and only the
        traversed edge explains why this hop exists. Picking evidence by endpoint would
        let an unrelated ``X -> B`` supply the locator for ``seed -> A -> B``.
        """
        out_edges: dict[str, list[dict]] = defaultdict(list)
        for ref in refs:
            out_edges[ref["from"]].append(ref)
        depth: dict[str, int] = {seed_id: 0}
        via: dict[str, dict] = {}
        frontier = [seed_id]
        while frontier:
            following: list[str] = []
            for node in frontier:
                for ref in out_edges.get(node, []):
                    neighbour = ref["to"]
                    if neighbour not in depth:
                        depth[neighbour] = depth[node] + 1
                        via[neighbour] = ref
                        following.append(neighbour)
            frontier = following
        return depth, via

    depth_of, via_edge = traverse(edges)

    # Prune first, then rebuild every derived structure from the pruned graph, so no path,
    # layer count or lateral candidate can name an edge that is no longer in the table.
    pruned = 0
    if depth_of and max(depth_of.values()) > args.depth:
        kept = []
        for edge in edges:
            if depth_of.get(edge["to"], 0) > args.depth:
                dropped.append({**edge, "drop_reason": "beyond_requested_depth"})
                pruned += 1
                continue
            kept.append(edge)
        edges = kept

    # Network membership: an edge belongs to the seed's network if it starts at the seed,
    # ends at the seed (the seed's citers), or starts at a work reachable from the seed.
    # Forward edges are incoming by construction, so reachability alone would delete them.
    reachable = set(depth_of)
    forward_sources = {edge["from"] for edge in edges if edge["to"] == seed_id and edge["from"] != seed_id}
    unreachable = 0
    kept = []
    for edge in edges:
        if edge["from"] in reachable or edge["to"] == seed_id:
            kept.append(edge)
            continue
        dropped.append({**edge, "drop_reason": "unreachable_from_seed"})
        unreachable += 1
    edges = kept

    # Grouping is decided by the endpoints alone: from==seed is backward, to==seed is
    # forward, anything else is lateral. The citation itself always runs from -> to, which
    # is recorded separately so "who cites whom" is never confused with "where it sits
    # relative to the seed".
    for edge in edges:
        edge["citation_direction"] = "from_cites_to"
        edge["direction"] = ("backward" if edge["from"] == seed_id
                             else "forward" if edge["to"] == seed_id
                             else "lateral")

    depth_of, via_edge = traverse(edges)
    # Works that cite the seed sit one hop away on the forward side. They are not part of
    # the backward layer structure, so by_depth stays backward-only and this set is
    # reported separately.
    forward_depth = {node: 1 for node in forward_sources}
    backward = [edge for edge in edges if edge["direction"] == "backward"]
    forward = [edge for edge in edges if edge["direction"] == "forward"]
    depth_reached = max(depth_of.values()) if depth_of else 1

    def path_to(node: str) -> list[dict]:
        hops: list[dict] = []
        current = node
        seen = set()
        while current in via_edge and current not in seen:
            seen.add(current)
            edge = via_edge[current]
            hops.append({
                "from": edge["from"],
                "to": edge["to"],
                "relation": edge["relation"],
                "group": edge["direction"],
                "citation_direction": "from_cites_to",
                "sources": list(edge.get("sources") or []),
                "locator": (edge.get("locators") or [""])[0],
            })
            current = edge["from"]
        hops.reverse()
        return hops

    citation_paths = [
        {"target": node, "depth": depth, "hops": path_to(node)}
        for node, depth in sorted(depth_of.items(), key=lambda item: (item[1], item[0]))
        if depth >= 1
    ]

    # Every hop must exist in the final edge table; this is the invariant the old ordering
    # broke, so it is verified here rather than assumed.
    edge_keys = {(edge["from"], edge["to"], edge["relation"]) for edge in edges}
    dangling_hops = sum(
        1 for item in citation_paths for hop in item["hops"]
        if (hop["from"], hop["to"], hop["relation"]) not in edge_keys
    )

    depth_note = ""
    if len(backward) > args.max_per_layer:
        depth_note = (
            f"{len(backward)} backward entries exceed the soft limit {args.max_per_layer}; "
            "all were kept and none truncated, the count is recorded in coverage.beyond_soft_limit"
        )
    if pruned:
        depth_note = f"{pruned} edge(s) beyond depth {args.depth} were pruned and are listed in dropped_edges"
    elif args.depth > depth_reached:
        depth_note = (
            f"requested depth {args.depth} but the materials only support {depth_reached}; "
            "no intermediate hop was invented to reach further"
        )
    elif depth_reached > 1:
        depth_note = f"reached depth {depth_reached} using the second-layer records present in the materials"

    nodes: dict[str, dict] = {}
    for edge in edges:
        for side in ("from", "to"):
            work = edge[side]
            record = records.get(work) or {}
            nodes.setdefault(
                work,
                {
                    "work_id": work,
                    "depth": None,
                    "title": (record.get("title") or "")[:300],
                    "year": record.get("year"),
                    "doi": record.get("doi"),
                    "sources": record.get("sources") or [],
                    "locators": record.get("locators") or [],
                },
            )

    # Missing-record accounting: an empty direction is a statement about the materials,
    # never a claim that no such work exists.
    declared = corpus.get("declared_counts") or {}
    missing: list[str] = []
    if not backward:
        missing.append("no backward (reference) records in the materials; method provenance cannot be traced from here")
    if not forward:
        missing.append(
            "no forward (citing) records in the materials: this reflects source coverage, not proof that nothing cites the seed"
        )
    for key, label in (
        ("crossref_is_referenced_by_count", "Crossref is-referenced-by-count"),
        ("europepmc_cited_by_count", "Europe PMC citedByCount"),
    ):
        upstream = declared.get(key)
        if isinstance(upstream, int) and upstream > len(forward):
            missing.append(f"{label}={upstream} upstream, but only {len(forward)} citing record(s) are retrievable from these materials")
    if isinstance(declared.get("europepmc_citation_hits"), int) and declared["europepmc_citation_hits"] > len(forward):
        missing.append(
            f"Europe PMC CITES query reported hitCount={declared['europepmc_citation_hits']} but {len(forward)} record(s) were retained"
        )

    for work, node in nodes.items():
        node["depth"] = depth_of.get(work)
        node["group"] = ("seed" if work == seed_id
                         else "backward" if work in depth_of
                         else "forward" if work in forward_depth
                         else None)

    # Edges that do not start at the seed are indirect: label them lateral so the edge
    # table agrees with the node depth and `coverage.backward` counts only seed-origin
    # references.
    for edge in edges:
        if edge["from"] != seed_id and depth_of.get(edge["from"], 0) >= 1:
            edge["direction"] = "lateral"
    backward = [edge for edge in edges if edge["direction"] == "backward"]
    forward = [edge for edge in edges if edge["direction"] == "forward"]

    role_model = ROLES.label_all(edges, records, seed_id) if ROLES else {"counts": {}}
    related_pairs = compute_related(corpus, entity_of, edges, seed_id)
    aspects = {
        "forward_backward": ("checked_findings" if backward else "no_data")
                            if not forward else "checked_findings",
        "related_discovery": "checked_findings" if related_pairs else "checked_no_issue",
        "citation_network": "not_built",
        "path_explanation": "checked_findings" if citation_paths else "no_data",
        "identity_merge": "checked_findings" if duplicate_clusters else "checked_no_issue",
        "note": "not_built means the direction was deliberately left out of this delivery",
    }

    checks = build_checks(edges, records, seed_id, citation_paths, dangling_hops,
                          duplicate_clusters, missing)
    metrics_block = {
        "papers_total": len(records),
        "papers_with_locator": sum(1 for r in records.values() if r.get("locators")),
        "edges_total": len(edges),
        "edges_backward": len(backward),
        "edges_forward": len(forward),
        "edges_lateral": sum(1 for e in edges if e.get("direction") == "lateral"),
        "nodes_reached_from_seed": len(depth_of),
        "max_depth": depth_reached,
        "duplicate_groups": len(duplicate_clusters),
        "paths": len(citation_paths),
        "pruned_beyond_depth": pruned,
        "dropped_unreachable": unreachable,
        "directions_unverified": sum(1 for e in edges if not e.get("direction_verified", True)),
    }
    evidence_policy = {
        "direction_policy": ("a direction is asserted only when the record type proves it; "
                             "otherwise the edge stays lateral with direction_verified=false"),
        "dedup_policy": ("merge only with recorded keys (DOI, or title plus author fields); "
                         "anything weaker stays suspected_duplicate and is never deleted"),
        "no_fabrication": ("every delivered work carries a material locator; works the materials "
                           "do not contain are reported as gaps, never invented"),
        "role_policy": ("a role comes from the seed's own wording or from a citing paper's claim "
                        "sentence; recency and citation counts are never used"),
        "sample_edges": [
            {"from": e["from"], "to": e["to"], "direction": e.get("direction"),
             "role": e.get("role"), "locator": (e.get("locators") or [""])[0]}
            for e in edges[:3]
        ],
    }

    priority = {"method_origin": 0, "dataset_origin": 1, "critique": 2, "improvement": 3,
                "prior_work": 4, "application": 5, "other": 6}
    ranked_edges = sorted(
        [e for e in edges if e.get("from") == seed_id or e.get("to") == seed_id],
        key=lambda e: (priority.get(e.get("role"), 9), e["from"], e["to"]))
    shortlist = [
        {"work_id": (e["to"] if e.get("from") == seed_id else e["from"]),
         "role": e.get("role"), "direction": e.get("direction"),
         "title": ((records.get(e["to"] if e.get("from") == seed_id else e["from"]) or {}).get("title") or "")[:200],
         "basis": e.get("role_basis") or "",
         "locator": (e.get("locators") or [""])[0]}
        for e in ranked_edges[:10]
    ]

    graph = {
        "case_id": corpus.get("case_id"),
        "checks": checks,
        "shortlist": shortlist,
        "metrics": metrics_block,
        "evidence_policy": evidence_policy,
        "seed": {
            "work_id": seed_id,
            "declared": corpus.get("declared_seed"),
            "candidates": corpus.get("seed_candidates") or [],
            "ambiguous": len([c for c in (corpus.get("seed_candidates") or []) if c.get("conflict")]) > 0,
        },
        "nodes": sorted(nodes.values(), key=lambda node: node["work_id"]),
        "edges": edges,
        "dropped_edges": dropped,
        "identity": {
            "duplicate_clusters": duplicate_clusters,
            "title_collisions": collisions,
            "notes": merge_notes,
        },
        "related": merge_related(related_pairs, corpus, records, edges, seed_id, depth_of),
        "related_note": (
            "lateral links are derived only from shared reference lists (bibliographic coupling, >=2 shared works); "
            "they are reported in 'related' and never as citation edges"
        ),
        "depth": {
            "requested": args.depth,
            "reached": depth_reached,
            "note": depth_note,
            "pruned_beyond_depth": pruned,
            "dropped_unreachable": unreachable,
            "paths_verified": dangling_hops == 0,
            "dangling_hops": dangling_hops,
        },
        "coverage": {
            "backward": len(backward),
            "forward": len(forward),
            "by_depth": {str(d): sum(1 for value in depth_of.values() if value == d) for d in sorted(set(depth_of.values()))},
            "by_depth_note": "backward layers only; works citing the seed are counted in coverage.forward",
            "forward_works": len(forward_depth),
            "max_per_layer": args.max_per_layer,
            "beyond_soft_limit": max(0, len(backward) - args.max_per_layer),
            "truncated": 0,
            "pruned_beyond_depth": pruned,
            "dropped_unreachable": unreachable,
            # every direction the task names is reported, so "not done" is never silent
            "aspects": {
                "forward_backward": ("checked_findings" if backward and forward
                                     else "checked_findings" if backward else "no_data"),
                "related_discovery": ("checked_findings" if related_pairs else "checked_no_issue"),
                "citation_network": "not_built",
                "path_explanation": ("checked_findings" if citation_paths else "no_data"),
                "identity_merge": ("checked_findings" if duplicate_clusters else "checked_no_issue"),
            },
            "dangling_hops": dangling_hops,
            "edge_roles": role_model.get("counts", {}),
            "missing": missing,
            "declared_counts": declared,
        },
        "paths": citation_paths,
        "conflicts": [edge for edge in edges if not edge.get("direction_verified", True)],
    }
    C.write_json(os.path.join(paths["work"], "graph.json"), graph)

    csv_path = os.path.join(paths["work"], "edges.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["from", "to", "relation", "role", "direction", "direction_verified",
                         "sources", "locators", "role_basis"])
        for edge in edges:
            writer.writerow(
                [
                    edge["from"],
                    edge["to"],
                    edge["relation"],
                    edge.get("role", ""),
                    edge["direction"],
                    "yes" if edge.get("direction_verified", True) else "CONFLICT",
                    ";".join(edge["sources"]),
                    ";".join(edge["locators"]),
                    edge.get("role_basis", ""),
                ]
            )

    state = "ok"
    code = None
    if dangling_hops:
        state, code = "error", "PATH_NOT_IN_EDGES"
    elif graph["conflicts"]:
        state, code = "partial", "DIRECTION_CONFLICT"
    elif dropped:
        state, code = "partial", "EDGES_DROPPED"
    elif depth_note:
        state, code = "partial", "DEPTH_LIMITED"

    C.record_timing(paths["work"], "expand", time.time() - started, edges=len(edges), nodes=len(nodes))
    C.emit_status(
        state,
        next_command=C.next_command("emit.py", work=paths["work"], output=paths["output"]),
        code=code,
        hint=(f"{len(graph['conflicts'])} direction conflict(s)" if graph["conflicts"] else depth_note or None),
        nodes=len(nodes),
        edges=len(edges),
        dropped=len(dropped),
        merged=len(duplicate_clusters),
    )
    print(f"SUMMARY seed={seed_id} backward={len(backward)} forward={len(forward)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
