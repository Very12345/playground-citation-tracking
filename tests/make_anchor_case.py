#!/usr/bin/env python3
"""Build the minimal reproduction for the two expand.py defects.

Case shape (synthetic identifiers, no real bibliographic claim):

    S (seed)
      -> F (frontier)          S cites F            [backward, depth 1]
    F -> T (shared target)     F cites T            [depth 2]
    P -> T                     unrelated P cites T  [P unreachable from S]
    Q -> T                     unrelated Q cites T  [Q unreachable from S]

    S -> C1, S -> C2           two works cite S     [forward, depth 1]

Defect 1 (locator by endpoint): T is reached only through F->T, but T also has
incoming edges P->T and Q->T. Because the old code picks the first edge that ends
at T, the path S->F->T can carry P->T's locator instead of F->T's.

Defect 2 (depth ordering): path/by-depth accounting is computed before edges are
pruned, so `--depth 1` still reports a depth-2 path and a layer-2 count.

Defect 3 (grouping): P and Q are unreachable from S, so P->T and Q->T are not
"backward" relative to the seed, yet the old code labels every non-seed edge so.

Usage:
    python tools/make_anchor_case.py --out fixtures/anchor-case
"""

from __future__ import annotations

import argparse
import json
import os


def crossref_work(doi: str, title: str, year: int, refs: list[dict]) -> dict:
    return {
        "DOI": doi,
        "title": [title],
        "issued": {"date-parts": [[year]]},
        "author": [{"family": "Anchortest"}],
        "is-referenced-by-count": 2,
        "reference": refs,
    }


def material(file_label: str, work: dict) -> dict:
    return {"retrieved_at": "2026-12-10T00:00:00+00:00", "request": f"synthetic://{file_label}", "work": work}


CONTRACT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["case_id", "status", "seed", "backward", "forward", "related", "edges", "coverage", "uncertainty", "paths"],
    "properties": {
        "case_id": {"type": "string"},
        "status": {"type": "string", "enum": ["success", "partial", "failed"]},
        "seed": {"type": "object"},
        "backward": {"type": "array"},
        "forward": {"type": "array"},
        "related": {"type": "array"},
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": True,
                "required": ["from", "to", "relation", "direction", "sources"],
                "properties": {
                    "from": {"type": "string"},
                    "to": {"type": "string"},
                    "relation": {"type": "string"},
                    "direction": {"type": "string"},
                    "sources": {"type": "array"},
                    "evidence": {"type": "string"},
                },
            },
        },
        "coverage": {"type": "object"},
        "uncertainty": {"type": "string"},
        "paths": {"type": "array"},
    },
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="fixtures/anchor-case")
    args = parser.parse_args()

    out = args.out
    os.makedirs(os.path.join(out, "materials"), exist_ok=True)

    seed = crossref_work(
        "10.5555/anchor.seed",
        "Anchor case seed: a paper that builds on F",
        2020,
        [{"key": "ref-1", "DOI": "10.5555/anchor.frontier", "article-title": "The frontier method", "author": "Frontier F", "year": "2015"}],
    )
    frontier = crossref_work(
        "10.5555/anchor.frontier",
        "The frontier method",
        2015,
        [
            {"key": "ref-1", "DOI": "10.5555/anchor.sharedtarget", "article-title": "A shared evaluation benchmark", "author": "Target T", "year": "2012"},
            {"key": "ref-2", "DOI": "10.5555/anchor.frontier.own", "article-title": "Frontier's own follow-up", "author": "Frontier F", "year": "2016"},
        ],
    )
    # Two unrelated works that also cite the same target T. They are NOT reachable from S.
    # Their DOI prefixes deliberately sort before the frontier's, because the old code
    # binds a node's evidence to the first edge that ends there: order decides the locator.
    unrelated_p = crossref_work(
        "10.5555/anchor.aa.unrelated.p",
        "An unrelated paper P",
        2021,
        [{"key": "ref-1", "DOI": "10.5555/anchor.sharedtarget", "article-title": "A shared evaluation benchmark", "author": "Target T", "year": "2012"}],
    )
    unrelated_q = crossref_work(
        "10.5555/anchor.ab.unrelated.q",
        "An unrelated paper Q",
        2022,
        [{"key": "ref-1", "DOI": "10.5555/anchor.sharedtarget", "article-title": "A shared evaluation benchmark", "author": "Target T", "year": "2012"}],
    )

    citing = {
        "response": {
            "hitCount": 2,
            "resultList": {
                "result": [
                    {"id": "90000001", "source": "MED", "doi": "10.5555/anchor.citing.one", "title": "A later work citing the seed", "authorString": "Citer C", "pubYear": "2023", "citedByCount": 3},
                    {"id": "90000002", "source": "MED", "doi": "10.5555/anchor.citing.two", "title": "Another later work citing the seed", "authorString": "Citer D", "pubYear": "2024", "citedByCount": 1},
                ]
            },
        }
    }

    files = {
        "materials/seed.json": material("seed", seed),
        "materials/frontier.json": material("frontier", frontier),
        "materials/unrelated_p.json": material("unrelated_p", unrelated_p),
        "materials/unrelated_q.json": material("unrelated_q", unrelated_q),
        "materials/citing.json": citing,
    }
    for rel, payload in files.items():
        with open(os.path.join(out, rel), "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1, sort_keys=True)
            handle.write("\n")

    case = {
        "case_id": "anchor-case",
        "task": "最小回归：验证二跳出处绑定到实际遍历边、限深不越界、方向分组正确。",
        "seed": {"doi": "10.5555/anchor.seed", "title": "Anchor case seed: a paper that builds on F", "year": 2020},
        "materials": list(files.keys()) + ["materials/citing.json"],
        "output_contract": CONTRACT,
        "notes": ["全部标识符为合成值，用于复现缺陷，不构成任何真实文献结论。"],
    }
    case["materials"] = list(files.keys())
    with open(os.path.join(out, "case.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(case, handle, ensure_ascii=False, indent=1, sort_keys=True)
        handle.write("\n")

    print(json.dumps({"out": out, "materials": len(files),
                      "expected": {"backward": 1, "forward": 2, "layer2": 1,
                                   "trap_edges": ["10.5555/anchor.aa.unrelated.p -> 10.5555/anchor.sharedtarget",
                                                  "10.5555/anchor.ab.unrelated.q -> 10.5555/anchor.sharedtarget"]}},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
