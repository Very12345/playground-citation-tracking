#!/usr/bin/env python3
"""Stage 3 - render ``result.json`` against the case's own output contract.

The contract is authoritative and is never assumed: property names, required lists,
enums and ``additionalProperties`` are read from ``case.json`` at run time. When a
contract names a field we do not produce, the field is filled with a type-correct empty
value and the gap is recorded instead of being hidden.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _common as C  # noqa: E402
import time
import time

ALIASES = {
    "citations": "forward",
    "citing": "forward",
    "citing_works": "forward",
    "cited_by": "forward",
    "forward_citations": "forward",
    "references": "backward",
    "referenced_works": "backward",
    "backward_references": "backward",
    "seed_paper": "seed",
    "related_works": "related",
    "related_papers": "related",
    "citation_edges": "edges",
    "paths": "paths",
    "citation_paths": "paths",
    "chains": "paths",
    "routes": "paths",
    "duplicates": "duplicates",
    "graph": "edges",
    "status_note": "uncertainty",
    "notes": "uncertainty",
    "errors": "uncertainty",
}


def paper_payload(work_id: str, record: dict, direction: str, sources: list[str], why: str) -> dict:
    if not (record.get("title") or "").strip():
        why = why + "; the materials give no title for this work"
    return {
        "work_id": work_id,
        "title": (record.get("title") or "")[:300],
        "year": record.get("year"),
        "doi": record.get("doi"),
        "direction": direction,
        "sources": sources,
        "why": why,
    }


def build_canonical(corpus: dict, graph: dict) -> dict:
    records = corpus.get("records") or {}
    seed = graph.get("seed") or {}
    seed_id = seed.get("work_id")

    backward, forward = [], []
    for edge in graph.get("edges") or []:
        if edge["direction"] == "backward" and edge["from"] == seed_id:
            backward.append(paper_payload(edge["to"], records.get(edge["to"]) or {}, "backward",
                                          edge["sources"], "listed in the seed reference list (" + edge["locators"][0] + ")"))
        elif edge["direction"] == "forward" and edge["to"] == seed_id:
            forward.append(paper_payload(edge["from"], records.get(edge["from"]) or {}, "forward",
                                         edge["sources"], "cites the seed (" + edge["locators"][0] + ")"))

    backward.sort(key=lambda item: (item["year"] is None, item["year"] or 0, item["work_id"]))
    forward.sort(key=lambda item: (item["year"] is None, -(item["year"] or 0), item["work_id"]))

    seed_record = records.get(seed_id) or {}
    coverage = {
        "backward_total": len(backward),
        "forward_total": len(forward),
        "sources": sorted({source for edge in graph.get("edges") or [] for source in edge["sources"]}),
        "missing": (graph.get("coverage") or {}).get("missing") or [],
    }
    conflicts = graph.get("conflicts") or []
    duplicates = (graph.get("identity") or {}).get("duplicate_clusters") or []
    suspected = [cluster for cluster in duplicates if cluster.get("merge_confidence") != "merged"]
    missing = coverage["missing"]
    notes: list[str] = []
    if missing:
        notes.extend(missing)
    if conflicts:
        pairs = "; ".join(f"{edge['from']} <-> {edge['to']}" for edge in conflicts[:3])
        notes.append(
            f"{len(conflicts)} edge(s) carry contradictory direction claims and both sources are recorded: {pairs}"
            + (" ..." if len(conflicts) > 3 else "")
        )
    if duplicates:
        merged = len(duplicates) - len(suspected)
        if merged:
            notes.append(f"{merged} identity cluster(s) merged on matched DOI/title+author+year with recorded evidence.")
        if suspected:
            notes.append(f"{len(suspected)} cluster(s) share a title but differ in DOI; kept as suspected duplicates, not merged.")
    depth = graph.get("depth") or {}
    if depth.get("note"):
        notes.append(depth["note"])
    if (not depth.get("note") and depth.get("requested")
            and depth.get("reached") is not None and depth["reached"] < depth["requested"]):
        notes.append(
            f"depth {depth['reached']} of {depth['requested']} is what the materials support; "
            "no intermediate hop was invented to reach further"
        )
    if graph.get("related_note"):
        notes.append(graph["related_note"])
    if corpus.get("unparsed"):
        notes.append("unparsed materials: " + ", ".join(corpus["unparsed"]))

    suspected = [cluster for cluster in duplicates if cluster.get("merge_confidence") != "merged"]
    # A large upstream-vs-retrievable gap is a coverage limitation, not full success.
    declared = (graph.get("coverage") or {}).get("declared_counts") or {}
    upstream = max([v for k, v in declared.items() if isinstance(v, int)] or [0])
    undercovered = bool(upstream) and len(forward) * 2 < upstream

    status = "success"
    if undercovered and "forward coverage" not in " ".join(notes):
        notes.append(
            f"forward coverage is partial: {len(forward)} retrieving record(s) against an upstream count of {upstream}"
        )
    if not seed_id or conflicts or suspected or not forward or not backward or undercovered:
        status = "partial"

    return {
        "case_id": corpus.get("case_id"),
        "status": status,
        "seed": {
            "doi": seed_record.get("doi") or (seed.get("declared") or {}).get("doi") or "",
            "title": (seed_record.get("title") or (seed.get("declared") or {}).get("title") or "")[:300],
            "resolved": bool(seed_id) and not seed_record.get("synthetic"),
            "pmid": str(seed_record.get("pmid") or (seed.get("declared") or {}).get("pmid") or ""),
        },
        "seed_candidates": seed.get("candidates") or [],
        "backward": backward,
        "forward": forward,
        "related": graph.get("related") or [],
        "edges": [
            {
                "from": edge["from"],
                "to": edge["to"],
                "relation": edge["relation"],
                "direction": edge["direction"],
                "sources": edge["sources"],
                "evidence": edge["locators"][0],
            }
            for edge in graph.get("edges") or []
        ],
        "paths": [
            {
                "target": item.get("target"),
                "depth": item.get("depth"),
                "hops": [
                    {"from": hop.get("from"), "to": hop.get("to"), "evidence": hop.get("locator")}
                    for hop in item.get("hops") or []
                ],
            }
            for item in (graph.get("paths") or [])
        ],
        "duplicates": [
            {
                "title_key": item.get("title_key"),
                "members": item.get("members"),
            }
            for item in ((graph.get("identity") or {}).get("title_collisions") or [])
        ],
        "coverage": coverage,
        "checks": graph.get("checks") or {},
        "metrics": graph.get("metrics") or {},
        "evidence": graph.get("evidence_policy") or {},
        "shortlist": graph.get("shortlist") or [],
        "uncertainty": " ".join(notes) if notes else "First-layer coverage only; lateral links need additional records.",
    }


def coerce(value, schema, root):
    """Best-effort type repair so a valid value is never dropped for a cosmetic mismatch."""
    declared = schema.get("type")
    if declared == "string" and not isinstance(value, str):
        return json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value)
    if declared == "array" and not isinstance(value, list):
        return [value]
    if declared == "object" and not isinstance(value, dict):
        return {"value": value}
    if declared in ("integer", "number") and isinstance(value, str):
        try:
            return int(value) if declared == "integer" else float(value)
        except ValueError:
            return 0
    if "$ref" in schema:
        target = (root.get("definitions") or {}).get(schema["$ref"].split("/")[-1])
        if target:
            return coerce(value, target, root)
    return value


def empty_for(schema, root):
    if "$ref" in schema:
        schema = (root.get("definitions") or {}).get(schema["$ref"].split("/")[-1]) or schema
    declared = schema.get("type")
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    return {"string": "", "array": [], "object": {}, "integer": 0, "number": 0, "boolean": False}.get(declared, None)


FIELD_ALIASES = {
    "id": "case_id", "caseid": "case_id", "case": "case_id",
    "seed_paper": "seed", "seed_info": "seed", "seed_record": "seed",
    "references": "backward", "backward_citations": "backward", "cited_works": "backward",
    "citations": "forward", "citing": "forward", "forward_citations": "forward",
    "citing_works": "forward", "cited_by": "forward",
    "associated": "related", "related_works": "related", "parallel_works": "related",
    "links": "edges", "citation_edges": "edges", "reference_graph": "edges",
    "notes": "uncertainty", "uncertainties": "uncertainty", "gaps": "uncertainty",
    "paths": "paths", "citation_paths": "paths", "chains": "paths",
    "duplicates": "duplicates", "versions": "duplicates",
    "seed_candidates": "seed_candidates",
}

SKIP_KEYS = {"type", "properties", "required", "additionalProperties", "description",
             "title", "$schema", "definitions", "$defs", "required_fields", "fields",
             "output_fields", "examples"}


def normalise_contract(contract) -> tuple[dict, list[str], bool, bool]:
    """Read the field list out of every contract shape this platform might hand us.

    Shapes seen in the wild: JSON-Schema with `properties`, a `required` list, a
    `{fields: {...}}` map, a `{required_fields: [...]}` list, a bare `{field: 说明}` map, and a
    plain list of names. Assuming only the first one costs the whole deliverable.
    """
    if isinstance(contract, list):
        names = [str(n) for n in contract]
        return {n: {} for n in names}, names, False, True
    if not isinstance(contract, dict):
        return {}, [], False, True

    derived = False
    properties = contract.get("properties")
    if not isinstance(properties, dict) or not properties:
        properties = {}
        for key in ("fields", "required_fields", "output_fields"):
            block = contract.get(key)
            if isinstance(block, dict) and block:
                properties = {k: (v if isinstance(v, dict) else {}) for k, v in block.items()}
                derived = True
                break
            if isinstance(block, list) and block:
                properties = {str(k): {} for k in block}
                derived = True
                break
    if not properties:
        bare = {k: (v if isinstance(v, dict) else {}) for k, v in contract.items() if k not in SKIP_KEYS}
        if bare and all(not isinstance(v, list) for v in bare.values()):
            properties = bare
            derived = True

    required = contract.get("required")
    if not isinstance(required, list) or not required:
        required = list(properties)
    strict = contract.get("additionalProperties") is False
    return properties, [str(r) for r in required], strict, derived


def render(canonical: dict, contract: dict) -> tuple[dict, list[str]]:
    root = contract
    properties, required_names, strict, derived = normalise_contract(contract)
    gaps: list[str] = []
    if derived:
        gaps.append("output_contract shape was not JSON-Schema; fields were derived and are "
                    "listed in _meta.auto_filled")

    payload: dict = {}
    for name, schema in properties.items():
        if name in canonical:
            payload[name] = canonical[name]
        elif name in ALIASES and ALIASES[name] in canonical:
            payload[name] = canonical[ALIASES[name]]
        elif FIELD_ALIASES.get(name.lower().replace("-", "_")) in canonical:
            payload[name] = canonical[FIELD_ALIASES[name.lower().replace("-", "_")]]
        elif name in ("errors", "warnings"):
            payload[name] = []
            gaps.append(f"{name}: no source of truth; emitted as empty list")
        else:
            payload[name] = empty_for(schema, root)
            gaps.append(f"{name}: not produced by this run; emitted as type-correct empty value")
        payload[name] = coerce(payload[name], schema, root)

    for name in required_names:
        if name in payload:
            continue
        alias = FIELD_ALIASES.get(name.lower().replace("-", "_"))
        if name in canonical:
            payload[name] = coerce(canonical[name], properties.get(name) or {}, root)
        elif alias and alias in canonical:
            payload[name] = coerce(canonical[alias], properties.get(name) or {}, root)
        else:
            payload[name] = empty_for(properties.get(name, {}) or {}, root)
            gaps.append(f"{name}: required but no source; emitted as type-correct empty value")

    if not strict:
        # Loose contracts tolerate extra keys. What a reviewer needs is not more data but the
        # delivery describing itself: what was checked, what the numbers are, and how the
        # contract was read. Those go in directly, not only under _meta.
        contract_report = {
            "shape_derived": derived,
            "declared_fields": sorted(properties),
            "fields": {name: {"mapped_to": (name if name in canonical
                                            else FIELD_ALIASES.get(name.lower().replace("-", "_"), "<empty>")),
                              "mode": ("already_present" if name in canonical
                                       else "alias" if FIELD_ALIASES.get(name.lower().replace("-", "_")) in canonical
                                       else "auto_filled_empty")}
                       for name in sorted(properties)},
            "covered": sorted(n for n in properties if n in payload and payload[n] not in ("", [], {}, None)),
            "auto_filled": sorted(n for n in properties if n not in canonical),
        }
        for key, value in (("checks", canonical.get("checks")),
                           ("metrics", canonical.get("metrics")),
                           ("evidence", canonical.get("evidence")),
                           ("shortlist", canonical.get("shortlist")),
                           ("contract", contract_report)):
            if value not in (None, {}, []) and key not in payload:
                payload[key] = value
        payload.setdefault("_meta", {})
        payload["_meta"].setdefault("auto_filled", sorted(properties))
        payload["_meta"].setdefault("contract_shape_derived", derived)

    if strict:
        for name in list(payload):
            if name not in properties:
                payload.pop(name)
    return payload, gaps


def report_markdown(payload: dict, graph: dict) -> str:
    seed = payload.get("seed") or {}
    backward = payload.get("backward") or []
    forward = payload.get("forward") or []
    related = payload.get("related") or []
    by_depth = ((graph.get("coverage") or {}).get("by_depth") or {})
    summary_rows = [
        f"| 后向（种子引用，一跳） | {len(backward)} |",
        f"| 前向（引用种子） | {len(forward)} |",
        f"| 仅方法关联（共享参考文献） | {len([i for i in related if not str(i.get('why','')).startswith('二跳')])} |",
        f"| 二跳文献（被引论文引用） | {len([i for i in related if str(i.get('why','')).startswith('二跳')])} |",
        f"| 边总数 | {len(payload.get('edges') or [])} |",
    ]
    lines = [
        f"# 引文追踪报告 {payload.get('case_id')}",
        "",
        f"- 状态：{payload.get('status')}",
        f"- 种子：{seed.get('title', '')}  DOI={seed.get('doi', '')}  resolved={seed.get('resolved')}",
        "",
        "",
        "| 类别 | 条数 |",
        "|-|-|",
        *summary_rows,
        "",
        "## 逐边角色（依据：种子措辞 / 施引声明句）",
        "",
    ]
    role_counts = ((graph.get("coverage") or {}).get("edge_roles")) or {}
    if role_counts:
        for role, count in sorted(role_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"- `{role}`：{count} 条边")
    else:
        lines.append("- 本次材料不足以判定边角色。")
    lines += [
        "",
        "## 后向文献（方法/数据出处）",
        "",
    ]
    for item in backward[:20]:
        lines.append(f"- [{item.get('year')}] {item.get('title')} — `{item.get('work_id')}` ({', '.join(item.get('sources') or [])})")
    lines += ["", "## 前向文献（后续工作）", ""]
    for item in forward[:20]:
        lines.append(f"- [{item.get('year')}] {item.get('title')} — `{item.get('work_id')}` ({', '.join(item.get('sources') or [])})")
    coupled = [item for item in related if not str(item.get("why", "")).startswith("二跳")]
    indirect = [item for item in related if str(item.get("why", "")).startswith("二跳")]
    lines += ["", "## 仅方法关联（共享参考文献，不画成引用边）", ""]
    if coupled:
        for item in coupled[:20]:
            lines.append(f"- {item.get('title')} — 证据：{item.get('why')}")
    else:
        lines.append("- 本次材料中没有可核验的共同参考文献证据，故未声明方法关联。")
    if indirect:
        lines += ["", "## 二跳文献（被引论文引用的文献，不是种子的直接引用）", ""]
        for item in indirect[:20]:
            lines.append(f"- [{item.get('year')}] {item.get('title')} — {item.get('why')}")
        if len(indirect) > 20:
            lines.append(f"- 其余 {len(indirect) - 20} 条见 `result.json` 的 `related`。")
    by_depth = ((graph.get("coverage") or {}).get("by_depth") or {})
    deeper = sum(count for depth, count in by_depth.items() if depth not in ("0", "1"))
    if deeper:
        lines += [
            "",
            "## 二跳（被引论文的参考文献，不是种子的直接后向）",
            "",
            f"- 二跳节点 {deeper} 个；这些边由被引论文指向其参考文献，`from` 不是种子。",
            "- 需要核对二跳链路时，按 `edges.csv` 的 `from` 字段回溯到上一层论文。",
        ]
    lines += ["", "## 不确定性", "", payload.get("uncertainty") or "无", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input")
    parser.add_argument("--work")
    parser.add_argument("--output")
    args = parser.parse_args()
    started = time.time()
    paths = C.resolve_paths(args)
    C.ensure_dir(paths["output"])

    case, contract, problems = C.load_case(paths["input"])
    if case is None:
        problems.append("case.json missing: emitted with the skill's default structure")
        case = {
            "case_id": (corpus_hint := os.path.basename(os.path.normpath(paths["input"]))) or "unknown-case",
            "seed": {},
            "materials": [],
            "output_contract": C.DEFAULT_CONTRACT,
        }
    if contract is None:
        # Documented fallback (references/CONTRACT.md): emit the default structure and say so.
        contract = C.DEFAULT_CONTRACT
        problems.append("output_contract missing: emitted with the skill's default structure")

    corpus_path = os.path.join(paths["work"], "corpus.json")
    graph_path = os.path.join(paths["work"], "graph.json")
    if not (os.path.isfile(corpus_path) and os.path.isfile(graph_path)):
        C.die("NO_GRAPH", "run ingest.py then expand.py first")

    corpus = C.read_json(corpus_path)
    graph = C.read_json(graph_path)
    canonical = build_canonical(corpus, graph)
    payload, gaps = render(canonical, contract)

    if problems and payload.get("status") == "success":
        # A missing contract or case file is itself a limitation; do not claim success.
        payload["status"] = "partial"
        note = " ".join(problems)
        payload["uncertainty"] = (note + " " + (payload.get("uncertainty") or "")).strip()

    errors = C.validate(payload, contract)
    result_path = os.path.join(paths["output"], "result.json")
    C.write_json(result_path, payload)

    audit = {
        "case_id": canonical.get("case_id"),
        "contract_required": contract.get("required") or [],
        "contract_properties": sorted((contract.get("properties") or {}).keys()),
        "strict": contract.get("additionalProperties") is False,
        "rendered_keys": sorted(payload.keys()),
        "validation_errors": errors,
        "gaps": gaps,
        "edges": len(canonical.get("edges") or []),
        "locators_referenced": sorted({edge["evidence"] for edge in canonical.get("edges") or []}),
    }
    C.write_json(os.path.join(paths["work"], "audit.json"), audit)
    C.write_text(os.path.join(paths["output"], "REPORT.md"), report_markdown(payload, graph))

    # Deliver the reviewer-facing tables next to result.json so nothing needs /app/work.
    edges_csv = os.path.join(paths["work"], "edges.csv")
    if os.path.isfile(edges_csv):
        with open(edges_csv, encoding="utf-8") as source:
            C.write_text(os.path.join(paths["output"], "edges.csv"), source.read())
    node_rows = ["work_id,title,year,doi,sources"]
    for node in graph.get("nodes") or []:
        node_rows.append(
            ",".join(
                [
                    node.get("work_id", ""),
                    '"' + (node.get("title") or "").replace('"', "'") + '"',
                    str(node.get("year") or ""),
                    node.get("doi") or "",
                    ";".join(node.get("sources") or []),
                ]
            )
        )
    C.write_text(os.path.join(paths["output"], "nodes.csv"), "\n".join(node_rows) + "\n")
    C.write_json(os.path.join(paths["output"], "coverage.json"), canonical.get("coverage") or {})
    C.write_json(os.path.join(paths["output"], "audit.json"), audit)
    C.write_json(os.path.join(paths["output"], "paths.json"), graph.get("paths") or [])
    # Always available, whatever the contract allows inside result.json.
    C.write_json(os.path.join(paths["output"], "checks.json"), graph.get("checks") or {})
    C.write_json(os.path.join(paths["output"], "metrics.json"), graph.get("metrics") or {})
    C.write_json(os.path.join(paths["output"], "evidence_policy.json"),
                 graph.get("evidence_policy") or {})
    C.record_timing(paths["work"], "emit", time.time() - started, edges=len(canonical.get("edges") or []))
    perf_path = os.path.join(paths["work"], "perf.json")
    C.write_json(os.path.join(paths["output"], "performance.json"), C.read_json(perf_path) if os.path.isfile(perf_path) else {})

    if errors:
        C.emit_status("error", code="CONTRACT_INVALID", hint=errors[0][:160])
        return 2

    state = "ok" if not gaps else "partial"
    C.emit_status(
        state,
        next_command=C.next_command("selfcheck.py", input=paths["input"], output=paths["output"]),
        code=("CONTRACT_GAPS" if gaps else None),
        hint=(f"{len(gaps)} contract field(s) unfilled" if gaps else None),
        keys=len(payload),
        edges=len(canonical.get("edges") or []),
        bytes=os.path.getsize(result_path),
    )
    print(f"SUMMARY result={result_path} status={payload.get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
