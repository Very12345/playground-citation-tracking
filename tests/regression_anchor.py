#!/usr/bin/env python3
"""Minimal regression for the two expand.py defects plus the direction-grouping defect.

Runs the given skill build twice on the anchor case (default depth and --depth 1) and
checks three properties:

  P1 provenance   the hop that reaches the shared target must cite the frontier material,
                  never one of the two unrelated materials that also point at it
  P2 depth bound  with --depth 1, no path may exceed depth 1, no layer-2 count may appear,
                  and no layer-2 work may be listed as a lateral candidate
  P3 grouping     an edge whose `from` is not the seed and whose `to` is not the seed must
                  not be reported as "backward"

Exit codes: 0 all pass, 2 at least one failure, 1 the run itself broke.

Usage:
    python tests/regression_anchor.py --skill weekly-skill --label current
    python tests/regression_anchor.py --skill ../old-skill --label previous
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

CASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anchor-case")
SEED = "doi:10.5555/anchor.seed"
TARGET = "doi:10.5555/anchor.sharedtarget"


def run_stage(skill: str, script: str, case: str, work: str, out: str, extra: list[str] | None = None) -> tuple[int, str]:
    cmd = [sys.executable, "-B", os.path.join(skill, "scripts", script),
           "--input", case, "--work", work, "--output", out] + (extra or [])
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def pipeline(skill: str, work: str, out: str, extra_expand: list[str]) -> dict:
    stages = {}
    for script, extra in (("ingest.py", None), ("expand.py", extra_expand), ("emit.py", None)):
        code, text = run_stage(skill, script, CASE, work, out, extra)
        stages[script] = {"exit": code, "status": next((l for l in text.splitlines() if l.startswith("STATUS=")), "")}
        if code != 0:
            stages["failed_at"] = script
            return {"stages": stages}
    graph_path = os.path.join(work, "graph.json")
    result_path = os.path.join(out, "result.json")
    return {
        "stages": stages,
        "graph": json.load(open(graph_path, encoding="utf-8")) if os.path.isfile(graph_path) else {},
        "result": json.load(open(result_path, encoding="utf-8")) if os.path.isfile(result_path) else {},
    }


def check(shallow: dict, deep: dict) -> list[dict]:
    findings: list[dict] = []

    # ---- P1: the hop into the target must come from the frontier material
    deep_paths = (deep.get("graph") or {}).get("paths") or (deep.get("result") or {}).get("paths") or []
    hop_locators = []
    for item in deep_paths:
        if item.get("target") != TARGET:
            continue
        for hop in item.get("hops") or []:
            if hop.get("to") == TARGET:
                hop_locators.append(hop.get("locator") or hop.get("evidence") or "")
    wrong = [loc for loc in hop_locators if loc and "frontier" not in loc.replace("\\", "/")]
    findings.append({
        "id": "P1_provenance",
        "ok": bool(hop_locators) and not wrong,
        "detail": {"hop_locators": hop_locators[:4], "wrong_locators": wrong[:4],
                   "found_target_path": bool(hop_locators)},
    })

    # ---- P2: --depth 1 must not leak depth-2 material into paths / by_depth / related
    shallow_graph = shallow.get("graph") or {}
    shallow_result = shallow.get("result") or {}
    paths_over = [p for p in (shallow_graph.get("paths") or []) if (p.get("depth") or 0) > 1]
    by_depth = ((shallow_graph.get("coverage") or {}).get("by_depth") or {})
    layer2_count = by_depth.get("2", 0)
    related_targets = [r for r in (shallow_result.get("related") or []) if r.get("work_id") == TARGET]
    findings.append({
        "id": "P2_depth_bound",
        "ok": not paths_over and not layer2_count and not related_targets,
        "detail": {"paths_beyond_depth1": len(paths_over), "by_depth": by_depth,
                   "layer2_in_by_depth": layer2_count, "target_in_related": len(related_targets)},
    })

    # ---- P3: an edge between two non-seed works must not be called "backward"
    misgrouped = []
    for edge in (deep.get("result") or {}).get("edges") or []:
        if edge.get("from") != SEED and edge.get("to") != SEED and edge.get("direction") == "backward":
            misgrouped.append(f"{edge.get('from')} -> {edge.get('to')}")
    findings.append({
        "id": "P3_grouping",
        "ok": not misgrouped,
        "detail": {"misgrouped_backward_edges": misgrouped[:4], "count": len(misgrouped)},
    })
    return findings


def metrics(payload: dict) -> dict:
    result = payload.get("result") or {}
    edges = result.get("edges") or []
    seed_edges = [e for e in edges if e.get("from") == SEED or e.get("to") == SEED]
    return {
        "backward": len(result.get("backward") or []),
        "forward": len(result.get("forward") or []),
        "related": len(result.get("related") or []),
        "edges": len(edges),
        "seed_edges": len(seed_edges),
        "status": result.get("status"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill", required=True)
    parser.add_argument("--label", default="run")
    parser.add_argument("--work", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    base = os.path.join(os.path.dirname(CASE), ".tmp", f"anchor-{args.label}")
    base = os.path.abspath(base)
    deep_work, deep_out = base + "-deep-w", base + "-deep-o"
    shallow_work, shallow_out = base + "-shallow-w", base + "-shallow-o"

    deep = pipeline(args.skill, deep_work, deep_out, ["--depth", "2"])
    if (deep.get("stages") or {}).get("failed_at"):
        print(json.dumps({"label": args.label, "error": "pipeline failed", "stages": deep["stages"]}, ensure_ascii=False, indent=1))
        return 1
    shallow = pipeline(args.skill, shallow_work, shallow_out, ["--depth", "1"])

    findings = check(shallow, deep)
    report = {
        "label": args.label,
        "skill": os.path.abspath(args.skill),
        "findings": findings,
        "metrics_depth2": metrics(deep),
        "metrics_depth1": metrics(shallow),
        "verdict": "PASS" if all(f["ok"] for f in findings) else "FAIL",
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
