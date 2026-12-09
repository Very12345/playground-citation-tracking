#!/usr/bin/env python3
"""Shared helpers for the citation-tracking skill.

Every script speaks the same one-line protocol so the calling model can advance the
pipeline without reasoning about state:

    STATUS=ok NEXT=python .../expand.py --work ...
    STATUS=partial CODE=PARSE_PARTIAL HINT=...

Only the Python standard library is used.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(SKILL_ROOT, "scripts")

# The NEXT= line is meant to be copied and run verbatim. On a Windows console whose
# stdout defaults to GBK, a non-ASCII path (Chinese directory names are common) would be
# mangled and the printed command would no longer execute. Force UTF-8 on both streams so
# what we print is exactly the path we used.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # older interpreters or redirected streams
        pass


# ---------------------------------------------------------------- paths

def resolve_paths(args) -> dict:
    """Resolve the three runtime directories, honouring CLI flags then env then contract defaults."""
    input_dir = args.input or os.environ.get("CT_INPUT") or "/input"
    work_dir = args.work or os.environ.get("CT_WORK") or "/app/work"
    output_dir = args.output or os.environ.get("CT_OUTPUT") or "/app/output"
    return {
        "input": os.path.abspath(input_dir),
        "work": os.path.abspath(work_dir),
        "output": os.path.abspath(output_dir),
        "scripts": SCRIPTS,
    }


def ensure_dir(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


# ---------------------------------------------------------------- protocol

def emit_status(state: str, next_command: str | None = None, code: str | None = None,
                hint: str | None = None, **counters) -> None:
    parts = [f"STATUS={state}"]
    if code:
        parts.append(f"CODE={code}")
    if next_command:
        parts.append(f"NEXT={next_command}")
    if hint:
        parts.append(f"HINT={hint}")
    print(" ".join(parts))
    if counters:
        print("SUMMARY " + " ".join(f"{k}={v}" for k, v in counters.items()))


def _quote(value: str) -> str:
    """Quote a path so the printed NEXT= line stays runnable with spaces in it."""
    text = str(value)
    return f'"{text}"' if any(ch in text for ch in " 	()&") else text


def next_command(script: str, **flags) -> str:
    chunks = [f"python -B {_quote(os.path.join(SCRIPTS, script))}"]
    for key, value in flags.items():
        if value is None:
            continue
        chunks.append(f"--{key.replace('_', '-')} {_quote(value)}")
    return " ".join(chunks)


# ---------------------------------------------------------------- io

def read_json(path: str):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: str, payload) -> int:
    ensure_dir(os.path.dirname(path))
    text = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text + "\n")
    return len(text.encode("utf-8"))


def write_text(path: str, text: str) -> int:
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return len(text.encode("utf-8"))


# ---------------------------------------------------------------- normalisation

_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)


def norm_doi(value) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    text = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", text, flags=re.IGNORECASE)
    match = _DOI_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;)]}").lower()


_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def norm_title(value) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = _PUNCT_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def title_key(value) -> str:
    """Blocking key: first 8 content words, so subtitle variants still collide."""
    words = norm_title(value).split()
    return " ".join(words[:8])


def surname(author_field) -> str:
    if not author_field:
        return ""
    if isinstance(author_field, list):
        first = author_field[0] if author_field else {}
        if isinstance(first, dict):
            return str(first.get("family") or first.get("name") or "").casefold()
        return str(first).casefold()
    text = str(author_field)
    first = re.split(r"[;,]", text)[0]
    return first.strip().casefold()


def work_id(prefix: str, native_id: str) -> str:
    return f"{prefix}:{native_id}"


# ---------------------------------------------------------------- schema subset

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


def _type_ok(value, declared) -> bool:
    declared = declared if isinstance(declared, list) else [declared]
    for name in declared:
        python_type = _TYPES.get(name)
        if python_type is None:
            return True
        if name == "integer" and isinstance(value, bool):
            continue
        if name == "boolean" and not isinstance(value, bool):
            continue
        if isinstance(value, python_type):
            return True
    return False


def validate(instance, schema, root=None, path="$") -> list[str]:
    """Validate against the JSON-Schema subset our output contracts actually use."""
    root = root or schema
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors
    if "$ref" in schema:
        target = schema["$ref"]
        if target.startswith("#"):
            name = target.rsplit("/", 1)[-1]
            # JSON Schema 2019-09+ uses $defs; drafts before it use definitions.
            ref_schema = (root.get("definitions") or {}).get(name) or (root.get("$defs") or {}).get(name)
            if ref_schema is None:
                # An unknown ref is a gap in our coverage of the dialect, not a defect in
                # the answer: skip it rather than refusing a otherwise valid result.
                return errors
            return validate(instance, ref_schema, root, path)

    declared = schema.get("type")
    if declared and not _type_ok(instance, declared):
        return [f"{path}: expected {declared}, got {type(instance).__name__}"]

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in {schema['enum']}")

    if isinstance(instance, dict):
        for key in schema.get("required") or []:
            if key not in instance:
                errors.append(f"{path}: missing required field '{key}'")
        properties = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            for key in instance:
                if key not in properties:
                    errors.append(f"{path}: additional property '{key}' not allowed")
        for key, child in properties.items():
            if key in instance:
                errors.extend(validate(instance[key], child, root, f"{path}.{key}"))

    if isinstance(instance, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, element in enumerate(instance):
                errors.extend(validate(element, items, root, f"{path}[{index}]"))
    return errors


# ---------------------------------------------------------------- case loading

DEFAULT_CONTRACT = {
    "type": "object",
    "additionalProperties": True,
    "required": ["case_id", "status", "seed", "backward", "forward", "related", "edges", "coverage", "uncertainty"],
    "properties": {
        "case_id": {"type": "string"},
        "status": {"type": "string", "enum": ["success", "partial", "failed"]},
        "seed": {"type": "object"},
        "seed_candidates": {"type": "array"},
        "backward": {"type": "array"},
        "forward": {"type": "array"},
        "related": {"type": "array"},
        "edges": {"type": "array"},
        "coverage": {"type": "object"},
        "uncertainty": {"type": "string"},
    },
}


CONTRACT_KEYS = ("output_contract", "outputContract", "expected_output", "output",
                 "output_schema", "result_contract", "contract")
SEED_KEYS = ("seed", "seed_paper", "seedPaper", "paper", "target", "focus")


def load_case(input_dir: str) -> tuple[dict | None, dict | None, list[str]]:
    """Return (case, contract, problems). Never raises on a missing or odd case.json."""
    problems: list[str] = []
    case_path = os.path.join(input_dir, "case.json")
    if not os.path.isfile(case_path):
        return None, None, [f"case.json not found under {input_dir}"]
    try:
        case = read_json(case_path)
    except json.JSONDecodeError as error:
        return None, None, [f"case.json is not valid JSON: {error}"]
    if not isinstance(case, dict):
        return None, None, ["case.json is not a JSON object"]

    contract = None
    for key in CONTRACT_KEYS:
        value = case.get(key)
        if isinstance(value, dict):
            contract = value
            break
        if isinstance(value, str) and value.endswith(".json"):
            candidate = value if os.path.isabs(value) else os.path.join(input_dir, value)
            if os.path.isfile(candidate):
                try:
                    loaded = read_json(candidate)
                    if isinstance(loaded, dict):
                        contract = loaded
                        break
                except json.JSONDecodeError:
                    problems.append(f"contract file {value} is not valid JSON")
    if contract is None:
        problems.append("no recognisable output contract in case.json")
    return case, contract, problems


def declared_seed(case: dict) -> dict:
    """Find the seed declaration under any of the common key spellings."""
    for key in SEED_KEYS:
        value = case.get(key)
        if isinstance(value, dict) and any(k in value for k in ("doi", "title", "pmid", "work_id", "arxiv")):
            return value
        if isinstance(value, str) and value.strip():
            text = value.strip()
            return {"doi": text} if text.lower().startswith("10.") else {"title": text}
    # Fall back to top-level identifiers.
    fallback = {key: case[key] for key in ("doi", "title", "pmid") if isinstance(case.get(key), str)}
    return fallback


def extra_position(contract: dict | None) -> str:
    """Where non-contract metadata may live: 'top' (loose), 'errors' (strict) or 'none'."""
    if contract is None:
        return "top"
    if contract.get("additionalProperties") is False:
        properties = contract.get("properties") or {}
        for candidate in ("errors", "uncertainty", "notes", "warnings"):
            if candidate in properties:
                return candidate
        return "none"
    return "top"


def record_timing(work_dir: str, stage: str, seconds: float, **counters) -> None:
    """Append this stage's wall time to work/perf.json so the run can report its cost."""
    path = os.path.join(work_dir, "perf.json")
    data: dict = {}
    if os.path.isfile(path):
        try:
            data = read_json(path)
        except (json.JSONDecodeError, OSError):
            data = {}
    data.setdefault("stages", {})[stage] = {"seconds": round(seconds, 3), **counters}
    data["total_seconds"] = round(sum(v.get("seconds", 0) for v in data["stages"].values()), 3)
    write_json(path, data)


def die(code: str, hint: str, exit_code: int = 1):
    emit_status("error", code=code, hint=hint)
    sys.exit(exit_code)
