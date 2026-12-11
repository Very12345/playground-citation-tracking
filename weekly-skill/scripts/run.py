#!/usr/bin/env python3
"""One command from case to delivered result.

The pipeline has five stages and each is independently useful, but an agent under a time
budget should not have to chain five commands and interpret five exit codes. This entry
point runs them in order, keeps going when a stage degrades, and guarantees that
`result.json` exists and is parseable at the end.

Exit code is 0 whenever the run produced a deliverable, including a partial or failed one:
the verdict lives in `result.json` (`status`, `checks`), not in the shell. Only a missing or
unusable input directory returns 2.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

STAGES = ("ingest.py", "expand.py", "emit.py", "selfcheck.py", "audit.py")
SCRIPTS = os.path.dirname(os.path.abspath(__file__))


def skeleton(case_path: str, reason: str) -> dict:
    """A contract-shaped result for the case where nothing else could run."""
    fields: list[str] = []
    case_id = None
    try:
        case = json.load(open(case_path, encoding="utf-8"))
        case_id = case.get("case_id") or case.get("id")
        contract = case.get("output_contract") or {}
        if isinstance(contract, dict):
            if isinstance(contract.get("properties"), dict):
                fields = list(contract["properties"])
            elif isinstance(contract.get("required"), list):
                fields = list(contract["required"])
            else:
                fields = [k for k in contract if k not in ("type", "additionalProperties", "description")]
        elif isinstance(contract, list):
            fields = [str(f) for f in contract]
    except (OSError, json.JSONDecodeError):
        pass
    payload = {"case_id": case_id, "status": "failed", "uncertainty": reason}
    for field in fields:
        payload.setdefault(field, [] if field not in ("status", "case_id", "uncertainty") else payload.get(field))
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the whole citation-tracking pipeline once.")
    parser.add_argument("--input", default="/input", help="case directory (holds case.json and materials)")
    parser.add_argument("--case", default=None, help="explicit path to case.json")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--depth", default="2")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # pragma: no cover
        pass

    if not os.path.isdir(args.input):
        print(f"STATUS=error CODE=NO_INPUT HINT=input directory {args.input} does not exist")
        return 2

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)
    case_path = args.case or os.path.join(args.input, "case.json")

    common = ["--input", args.input, "--work", args.work, "--output", args.output]
    report: list[dict] = []

    for stage in STAGES:
        command = [sys.executable, "-B", os.path.join(SCRIPTS, stage)] + common
        if stage == "expand.py":
            command += ["--depth", args.depth]
        try:
            proc = subprocess.run(command, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=600)
            code, tail = proc.returncode, (proc.stdout or "").strip().splitlines()
        except subprocess.TimeoutExpired:
            code, tail = 124, ["timeout after 600s"]
        report.append({"stage": stage, "exit": code, "last": tail[-1] if tail else ""})
        if not args.quiet and tail:
            print(tail[-1])
        # emit is the stage that produces result.json; a failure there is handled below
        if code == 1 and stage in ("ingest.py", "expand.py"):
            break

    result_path = os.path.join(args.output, "result.json")
    if not os.path.isfile(result_path):
        payload = skeleton(case_path, "the pipeline could not produce result.json; "
                                      "this skeleton keeps the contract shape and states the failure")
        with open(result_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
        report.append({"stage": "skeleton", "exit": 0, "last": "wrote a failed-but-parseable result.json"})

    try:
        delivered = json.load(open(result_path, encoding="utf-8"))
        status = delivered.get("status")
    except json.JSONDecodeError:
        status = "unparseable"

    with open(os.path.join(args.output, "run_report.json"), "w", encoding="utf-8") as handle:
        json.dump({"stages": report, "final_status": status}, handle, ensure_ascii=False, indent=1)

    audit_path = os.path.join(args.output, "audit_report.json")
    failed_checks = []
    if os.path.isfile(audit_path):
        try:
            failed_checks = json.load(open(audit_path, encoding="utf-8")).get("summary", {}).get("failed", [])
        except json.JSONDecodeError:
            pass

    print(f"STATUS={status or 'unknown'} OUTPUT={args.output} "
          f"STAGES={len(report)} AUDIT_FAILED={len(failed_checks)}")
    print("NEXT=read result.json for the deliverable and audit_report.json for the per-claim checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
