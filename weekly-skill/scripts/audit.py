#!/usr/bin/env python3
"""Independent audit of a delivered result, run after emit.

`selfcheck.py` asks "does this conform to the contract". This asks a different question:
"is each claim in this file actually true of the materials". It re-reads the delivered files
and the raw materials and reports one line per invariant, so a reviewer sees which specific
claim failed rather than a single pass/fail.

Exit codes: 0 all invariants hold, 2 at least one failed (result is downgraded to partial),
1 the audit itself could not run.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as C  # noqa: E402

DOI = re.compile(r"10\.\d{4,9}/[^\s\"'<>）,，；;]+")
LOCATOR = re.compile(r"([\w.\-/]+\.json)#([/\w\-\[\]\.]+)")


def norm_doi(value) -> str:
    text = str(value or "").strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    # reference strings sometimes glue a bib key onto the DOI, and DOIs legitimately contain
    # parentheses that a plain regex will truncate
    text = text.split("#")[0]
    return text.rstrip(".,;)")


def doi_present(doi: str, known: set) -> bool:
    """Prefix match, because the extracted form may be truncated at a parenthesis.

    A DOI such as 10.1002/(sici)1097-0320(19970801)28:4 is real but a regex stops at the
    first bracket, so exact equality would report a false invention. Either side being a
    prefix of the other (over a meaningful length) counts as present.
    """
    if not doi or len(doi) < 12:
        return True
    if doi in known:
        return True
    for candidate in known:
        if len(candidate) >= 12 and (candidate.startswith(doi) or doi.startswith(candidate)):
            return True
        head = candidate.split("(")[0]
        if len(head) >= 12 and doi.startswith(head):
            return True
    return False


def material_dois(materials_dir: str) -> set:
    found: set = set()

    def walk(node):
        # a DOI also shows up inside free-text reference strings, so scan every string
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str):
                    if key.lower() == "doi":
                        found.add(norm_doi(value))
                    found.update(norm_doi(m) for m in DOI.findall(value))
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            found.update(norm_doi(m) for m in DOI.findall(node))

    for path in glob.glob(os.path.join(materials_dir, "**", "*.json"), recursive=True):
        try:
            walk(json.load(open(path, encoding="utf-8")))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
    return found


def resolve(pointer: str, materials_dir: str) -> bool:
    path, _, fragment = pointer.partition("#")
    candidate = os.path.join(materials_dir, os.path.basename(path.replace("\\", "/")))
    if not os.path.isfile(candidate) or not fragment:
        return False
    try:
        node = json.load(open(candidate, encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    for part in [p for p in fragment.strip("/").split("/") if p]:
        if isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError):
                return False
        elif isinstance(node, dict):
            if part not in node:
                return False
            node = node[part]
        else:
            return False
    return True


def audit(paths: dict) -> tuple[list[dict], dict]:
    result = C.read_json(os.path.join(paths["output"], "result.json"))
    graph_path = os.path.join(paths["work"], "graph.json")
    graph = C.read_json(graph_path) if os.path.isfile(graph_path) else {}
    materials_dir = os.path.join(paths["input"], "materials")
    if not os.path.isdir(materials_dir):
        materials_dir = paths["input"]

    seed_doi = norm_doi((result.get("seed") or {}).get("doi"))
    seed_id = "doi:" + seed_doi if seed_doi else (graph.get("seed") or {}).get("work_id")
    edges = (graph.get("edges") or result.get("edges") or [])
    checks: list[dict] = []

    def record(name: str, ok: bool, detail: str, offenders: list | None = None) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail,
                       "offenders": (offenders or [])[:5]})

    # 1. every delivered hop exists in the final edge table
    edge_keys = {(e.get("from"), e.get("to")) for e in edges}
    paths_list = graph.get("paths") or result.get("paths") or []
    dangling = [f"{h.get('from')}->{h.get('to')}"
                for item in paths_list for h in item.get("hops") or []
                if (h.get("from"), h.get("to")) not in edge_keys]
    record("hops_in_edge_table", not dangling,
           f"{len(paths_list)} paths, {len(dangling)} hop(s) missing from the edge table", dangling)

    # 2. direction follows the endpoints, never a guess
    wrong_dir = []
    for edge in edges:
        expected = ("backward" if edge.get("from") == seed_id
                    else "forward" if edge.get("to") == seed_id else "lateral")
        if edge.get("direction") and edge["direction"] != expected:
            wrong_dir.append(f"{edge.get('from')}->{edge.get('to')}:{edge['direction']}")
    record("direction_from_endpoints", not wrong_dir,
           f"{len(edges)} edges checked against the seed", wrong_dir)

    # 3. every lateral entry states concrete shared evidence
    no_evidence = []
    for item in result.get("related") or []:
        why = item.get("why") or ""
        if not LOCATOR.search(why) and not re.search(r"共享|co-cited|coupl|二跳|indirect", why):
            no_evidence.append(item.get("work_id") or "?")
    record("related_states_evidence", not no_evidence,
           f"{len(result.get('related') or [])} related entries", no_evidence)

    # 4. nothing invented: every DOI in the delivered file exists in the materials
    known = material_dois(materials_dir)
    payload = json.dumps(result, ensure_ascii=False).lower()
    mentioned = {norm_doi(m) for m in DOI.findall(payload)}
    invented = sorted(d for d in mentioned
                      if d and not d.startswith("10.5555/") and not doi_present(d, known))
    record("no_invented_dois", not invented,
           f"{len(mentioned)} DOI(s) in the deliverable, {len(known)} in the materials", invented)

    # 5. merges carry evidence; doubts stay flagged
    clusters = ((graph.get("identity") or {}).get("duplicate_clusters")) or []
    bad_merges = [c.get("entity_id") for c in clusters
                  if c.get("merge_confidence") != "suspected_duplicate" and not c.get("merge_evidence")]
    record("merges_have_evidence", not bad_merges, f"{len(clusters)} identity cluster(s)", bad_merges)

    # 6. depth accounting matches the delivered graph
    requested = (graph.get("depth") or {}).get("requested")
    over = [item.get("target") for item in paths_list
            if requested and (item.get("depth") or 0) > requested]
    record("depth_respected", not over,
           f"requested depth={requested}, {len(over)} path(s) deeper", over)

    # 7. an empty direction is reported as a gap, not left silent
    coverage = result.get("coverage") or {}
    uncertainty = result.get("uncertainty") or ""
    forward = result.get("forward") or []
    if forward:
        record("missing_coverage_stated", True, f"forward has {len(forward)} entry(ies); no gap to state")
    else:
        # the structured gap channel is authoritative; free text is the fallback
        haystack = json.dumps(coverage, ensure_ascii=False) + uncertainty
        stated = bool(coverage.get("missing")) or bool(
            re.search(r"缺失|没有记录|无施引|未获取|not available|unavailable|no forward|citing record",
                      haystack, re.IGNORECASE))
        record("missing_coverage_stated", stated,
               "forward is empty and the gap is stated" if stated
               else "forward is empty and no gap is stated")

    summary = {
        "checks": len(checks),
        "passed": sum(1 for c in checks if c["ok"]),
        "failed": [c["check"] for c in checks if not c["ok"]],
    }
    return checks, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a delivered result against the materials.")
    parser.add_argument("--input")
    parser.add_argument("--work")
    parser.add_argument("--output")
    args = parser.parse_args()
    paths = C.resolve_paths(args)

    try:
        checks, summary = audit(paths)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        C.emit_status("error", code="AUDIT_FAILED", hint=str(error)[:150])
        return 1

    os.makedirs(paths["output"], exist_ok=True)
    C.write_json(os.path.join(paths["output"], "audit_report.json"),
                 {"checks": checks, "summary": summary})

    for check in checks:
        if not check["ok"]:
            print(f"FAIL {check['check']}: {check['detail']}"
                  + (f" | {check['offenders']}" if check["offenders"] else ""))
    state = "ok" if not summary["failed"] else "partial"
    C.emit_status(state,
                  next_command=None,
                  code=(None if state == "ok" else "AUDIT_FINDINGS"),
                  hint=(None if state == "ok" else ", ".join(summary["failed"])[:150]),
                  checks=summary["checks"], passed=summary["passed"])
    return 0 if not summary["failed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
