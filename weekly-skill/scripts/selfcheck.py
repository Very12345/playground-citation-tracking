#!/usr/bin/env python3
"""Stage 4 - independent check of the delivered bundle.

Runs after emit.py and never repairs anything: it only reports. Exit codes follow the
skill contract: 0 = clean, 2 = warnings that a human must read, 1 = hard failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _common as C  # noqa: E402

PLACEHOLDER_RE = re.compile(r"(actual-case-id|TODO|FIXME|XXX|placeholder|示例结果|填入此处)", re.IGNORECASE)


def check_bundle(paths: dict) -> tuple[int, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    case, contract, problems = C.load_case(paths["input"])
    if case is None:
        # Without a case we cannot check conformance, but a well-formed result is still
        # worth delivering; report it as a warning the caller must read.
        warnings.append("case.json missing: contract conformance could not be verified")
        case, contract = {"case_id": None}, None
    warnings.extend(problems)

    warnings.extend(check_answer(paths))
    result_path = os.path.join(paths["output"], "result.json")
    if not os.path.isfile(result_path):
        return 1, [f"missing {result_path}"], warnings
    try:
        payload = C.read_json(result_path)
    except json.JSONDecodeError as error:
        return 1, [f"result.json is not valid JSON: {error}"], warnings

    if contract:
        errors.extend(C.validate(payload, contract))

    declared_case = case.get("case_id")
    if declared_case and payload.get("case_id") != declared_case:
        errors.append(f"case_id mismatch: result={payload.get('case_id')!r} case={declared_case!r}")

    for list_name in ("backward", "forward", "related"):
        for index, item in enumerate(payload.get(list_name) or []):
            if not item.get("work_id"):
                errors.append(f"{list_name}[{index}] has no work_id")
            if not item.get("sources") and list_name != "related":
                warnings.append(f"{list_name}[{index}] has no source attribution")
            if list_name == "related" and not item.get("why"):
                errors.append(f"related[{index}] asserts a lateral link without shared evidence")

    for index, edge in enumerate(payload.get("edges") or []):
        if edge.get("relation") == "method_related":
            errors.append(f"edges[{index}] uses method_related: lateral links must not be drawn as citation edges")
        if not edge.get("sources"):
            errors.append(f"edges[{index}] has no source")
        if edge.get("direction") not in ("backward", "forward", "lateral"):
            errors.append(f"edges[{index}] direction {edge.get('direction')!r} is not normalised")
        if not edge.get("evidence"):
            warnings.append(f"edges[{index}] has no locator")

    blob = json.dumps(payload, ensure_ascii=False)
    for match in PLACEHOLDER_RE.finditer(blob):
        errors.append(f"placeholder text found in result.json: {match.group(0)!r}")

    if payload.get("status") == "success" and warnings:
        warnings.append("status=success but warnings exist; consider status=partial")

    return (1 if errors else (2 if warnings else 0)), errors, warnings


def check_answer(paths: dict) -> list[str]:
    """A delivered claim must carry a locator, and a verified claim must have passed.

    This is the check that turns "we cited something" into "the thing we cited is really
    there": an unverified claim is allowed to exist only when it is marked unverified.
    """
    import json
    import os

    problems: list[str] = []
    answer_path = os.path.join(paths["output"], "answer.json")
    if not os.path.isfile(answer_path):
        return problems
    try:
        answer = json.load(open(answer_path, encoding="utf-8"))
    except json.JSONDecodeError:
        return ["answer.json 无法解析"]
    for section in ("method_origin", "data_origin", "followups"):
        block = answer.get(section) or {}
        for claim in block.get("claims") or []:
            if not (claim.get("locator") or "").strip():
                problems.append(f"{section}: 结论缺少定位符（{claim.get('work_id')}）")
            if claim.get("verified") is False:
                problems.append(f"{section}: 结论出处未验证（{claim.get('work_id')}）")
    verification = answer.get("verification") or {}
    if verification.get("unverified"):
        problems.append(f"answer: {verification['unverified']} 条结论出处未验证")
    for section in ("method_origin", "data_origin", "followups"):
        block = answer.get(section) or {}
        if block.get("status") not in (None, "ok") and not any(
                gap.get("about") == section for gap in answer.get("gaps") or []):
            problems.append(f"answer: {section} 无法判定但未记入 gaps")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input")
    parser.add_argument("--work")
    parser.add_argument("--output")
    parser.add_argument("--hash", action="store_true", help="also print a content hash for idempotency checks")
    args = parser.parse_args()
    paths = C.resolve_paths(args)

    code, errors, warnings = check_bundle(paths)
    result_path = os.path.join(paths["output"], "result.json")
    digest = ""
    if os.path.isfile(result_path) and args.hash:
        digest = hashlib.sha256(open(result_path, "rb").read()).hexdigest()[:16]

    for warning in warnings:
        print(f"WARN {warning}")
    for error in errors:
        print(f"ERROR {error}")

    state = {0: "ok", 2: "partial", 1: "error"}[code]
    C.emit_status(
        state,
        next_command=(None if code == 0 else "python " + os.path.join(paths["scripts"], "emit.py")),
        code=("CHECK_WARNINGS" if code == 2 else ("CHECK_FAILED" if code == 1 else None)),
        hint=(errors[0][:150] if errors else (warnings[0][:150] if warnings else None)),
        errors=len(errors),
        warnings=len(warnings),
        **({"sha256_16": digest} if digest else {}),
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main())
