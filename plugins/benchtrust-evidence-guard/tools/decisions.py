"""Bind evidence to typed claims. Only numeric, scoped claims can be released."""

import operator
from typing import Any

from .metrics import NAMES, assess, calculate, keys, metric_name, number
from .safety import (
    Files,
    Problem,
    digest,
    fingerprint,
    parse,
    require,
    sequence,
    sha,
    shape,
    text,
)

OPS = {
    "eq": operator.eq,
    "ge": operator.ge,
    "gt": operator.gt,
    "le": operator.le,
    "lt": operator.lt,
}


def _fact(value: Any) -> Any:
    if type(value) is bool:
        return value
    if type(value) is str:
        return text(value)
    return number(value)


def _equal(a: Any, b: Any) -> bool:
    a, b = _fact(a), _fact(b)
    return type(a) is type(b) and a == b


def _fields(obj: dict) -> dict:
    require(type(obj) is dict and 0 < len(obj) <= 64)
    normalized = {text(k): v for k, v in obj.items()}
    require(len(normalized) == len(obj), "DUPLICATE_KEY")
    for value in obj.values():
        _fact(value)
    return normalized


def _lookup(index: dict, name: str) -> dict:
    key = text(name)
    require(key in index, "MISSING_EVIDENCE")
    return index[key]


def _read_item(item: dict, files: Files, *, data_required: bool = False) -> tuple:
    require(not ("data" in item and "path" in item))
    if "path" in item:
        raw = files.read(item["path"])
        require(raw, "MISSING_EVIDENCE")
        return (parse(raw) if data_required else None), sha(raw)
    if "data" in item:
        require(type(item["data"]) is dict and item["data"], "MISSING_EVIDENCE")
        return item["data"], digest(item["data"])
    require(not data_required and "fields" in item, "MISSING_EVIDENCE")
    return None, digest(item["fields"])


def _catalog(payload: dict, out: dict, files: Files, source: str | None = None) -> dict:
    index = {}
    scope = text(payload["scope"]) if "scope" in payload else None
    for i, raw in enumerate(sequence(payload["evidence"], 32), 1):
        item = keys(raw)
        shape(item, "id", "path data fields scope sha256")
        # Never let an unverified sidecar field masquerade as part of a pinned file.
        require(sum(k in item for k in ("data", "path", "fields")) <= 1)
        key = text(item["id"])
        loc = f"evidence[{i}]"
        require(key not in index, "DUPLICATE_ID", loc)
        item_scope = text(item["scope"]) if "scope" in item else None
        if scope is not None:
            require(item_scope is not None, "MISSING_EVIDENCE", loc)
            require(item_scope == scope, "SCOPE_MISMATCH", loc)
        fields = _fields(item["fields"]) if "fields" in item else {}
        data, h = _read_item(item, files, data_required=key == source)
        record = {"index": i, "sha256": h, "id_sha256": digest(key)}
        if item_scope is not None:
            record["scope_sha256"] = digest(item_scope)
        if fields:
            record["fields_sha256"] = digest(item["fields"])
        out["evidence"].append(record)
        if "sha256" in item:
            require(fingerprint(item["sha256"]) == h, "HASH_MISMATCH", loc)
        index[key] = {
            "fields": fields,
            "scope": item_scope,
            "data": data,
            "sha256": h,
            "loc": loc,
        }
    return index


def _references(refs: list, index: dict) -> None:
    used = set()
    for i, raw in enumerate(sequence(refs, 32), 1):
        ref = keys(raw)
        shape(ref, "id", "sha256 fields")
        name = text(ref["id"])
        require(name not in used, "DUPLICATE_ID")
        used.add(name)
        item = _lookup(index, name)
        loc = f"refs[{i}]"
        require("sha256" in ref or "fields" in ref, "MISSING_EVIDENCE", loc)
        if "sha256" in ref:
            require(fingerprint(ref["sha256"]) == item["sha256"], "HASH_MISMATCH", loc)
        if "fields" in ref:
            for k, v in _fields(ref["fields"]).items():
                require(k in item["fields"], "MISSING_EVIDENCE", loc)
                require(_equal(item["fields"][k], v), "EVIDENCE_CONFLICT", loc)


def _consistency(index: dict, payload: dict, out: dict, *, standalone: bool) -> None:
    seen, scopes, comparisons = {}, set(), 0
    for item in index.values():
        scopes.add(item["scope"])
        for key, value in item["fields"].items():
            if key in seen:
                comparisons += 1
                require(_equal(seen[key], value), "EVIDENCE_CONFLICT", item["loc"])
            seen[key] = value
    if len(scopes) > 1:
        raise Problem("MISSING_EVIDENCE" if None in scopes else "SCOPE_MISMATCH")
    if "conditions" in payload:
        for i, raw in enumerate(sequence(payload["conditions"], 64), 1):
            test = keys(raw)
            shape(test, "id field op value")
            fields = _lookup(index, test["id"])["fields"]
            name, op = text(test["field"]), test["op"]
            loc = f"conditions[{i}]"
            require(name in fields, "MISSING_EVIDENCE", loc)
            require(op in OPS)
            a, b = fields[name], test["value"]
            ok = _equal(a, b) if op == "eq" else OPS[op](number(a), number(b))
            require(ok, "CONDITION_UNMET", loc)
            comparisons += 1
    if standalone:
        require(comparisons or ("scope" in payload and seen), "MISSING_EVIDENCE")
    out["comparisons"] = comparisons


def evidence_check(payload: dict, files: Files, out: dict, operation: str) -> None:
    """Check independent references, overlapping facts, or a source-bound claim."""
    if operation == "verify_evidence":
        shape(payload, "evidence refs", "scope")
        index = _catalog(payload, out, files)
        _references(payload["refs"], index)
        out["verification_scope"] = ["reference_binding", "provided_fields_or_bytes"]
        return
    source = None
    if operation == "evaluate_claim":
        shape(payload, "claim evidence", "conditions refs scope")
        require(type(payload["claim"]) is dict, "UNSUPPORTED")
        claim = keys(payload["claim"])
        shape(claim, "metric value source", "scope")
        if "scope" in claim:
            if "scope" in payload:
                require(
                    text(claim["scope"]) == text(payload["scope"]), "SCOPE_MISMATCH"
                )
            payload = dict(payload, scope=claim["scope"])
        source = text(claim["source"])
        name = metric_name(claim["metric"])
        out["claim"] = {"metric": name, "source_sha256": digest(source)}
    else:
        shape(payload, "evidence", "scope conditions refs")
    index = _catalog(payload, out, files, source)
    if "refs" in payload:
        _references(payload["refs"], index)
    _consistency(index, payload, out, standalone=source is None)
    out["verification_scope"] = ["provided_facts", "declared_conditions"]
    if source is not None:
        item = _lookup(index, source)
        out["verification_scope"].append("source_metric")
        assess(item["data"], {name: claim["value"]}, out)


def generic_report(report: dict, project: dict, files: Files, out: dict) -> None:
    """Verify all generic metrics against independently supplied project bytes."""
    report, project = keys(report), keys(project)
    shape(report, "project_id source_sha256 metrics", "scope claim")
    shape(project, "id", "data path scope")
    require(text(report["project_id"]) == text(project["id"]), "PROJECT_MISMATCH")
    if "scope" in report or "scope" in project:
        require("scope" in report and "scope" in project, "MISSING_EVIDENCE")
        require(text(report["scope"]) == text(project["scope"]), "SCOPE_MISMATCH")
    data, h = _read_item(project, files, data_required=True)
    out["evidence"].append({"index": 1, "sha256": h})
    out["verification_scope"] = ["project_id", "source_sha256", "declared_metrics"]
    require(fingerprint(report["source_sha256"]) == h, "HASH_MISMATCH")
    require(type(report["metrics"]) is dict and report["metrics"], "MISSING_EVIDENCE")
    assess(data, report["metrics"], out)
    if "claim" in report:
        require(type(report["claim"]) is dict, "UNSUPPORTED")
        claim = keys(report["claim"])
        shape(claim, "metric op value")
        name = metric_name(claim["metric"])
        require(name in out["expected_value"] and claim["op"] in OPS)
        actual = calculate(data)[0][name]
        require(OPS[claim["op"]](actual, number(claim["value"])), "CONDITION_UNMET")
        out["verification_scope"].append("claim_threshold")


def _snapshot(item: dict) -> dict:
    item = keys(item)
    if "operation" in item:
        require(item.get("status") in {"pass", "fail", "review", "unknown"})
        require(
            item.get("verification_id")
            == digest({k: v for k, v in item.items() if k != "verification_id"}),
            "REPORT_INTEGRITY",
        )
        return {
            "evidence": item["evidence"],
            "metrics": item["computed_value"],
            "claim": [item["claim"], item["expected_value"]],
            "status": item["status"],
            "scope": item["verification_scope"],
            "input": item["input_sha256"],
            "issues": item["issues"],
            "operation": item["operation"],
        }
    if "result" in item:
        require(
            item.get("digest")
            == digest({k: v for k, v in item.items() if k != "digest"}),
            "REPORT_INTEGRITY",
        )
        r = item["result"]
        return {
            "project": r["archive"],
            "evidence": [e["sources"] for e in r["events"]],
            "metrics": r["measured"],
            "scope": r["scope"],
            "claim": r["answer"],
            "status": r.get("assessment", {}).get("status"),
        }
    shape(item, "project_id source_sha256 metrics", "scope claim")
    require(type(item["metrics"]) is dict and item["metrics"], "MISSING_EVIDENCE")
    values = {metric_name(k): float(number(v)) for k, v in item["metrics"].items()}
    require(len(values) == len(item["metrics"]), "DUPLICATE_KEY")
    return {
        "project": text(item["project_id"]),
        "evidence": fingerprint(item["source_sha256"]),
        "metrics": values,
        "scope": item.get("scope"),
        "claim": item.get("claim"),
    }


def compare(payload: dict, out: dict) -> None:
    """Describe differences without endorsing either input or returning private text."""
    shape(payload, "before after")
    a, b = (_snapshot(payload[k]) for k in ("before", "after"))
    require(a.keys() == b.keys(), "UNSUPPORTED")
    changed = [key for key in a if digest(a[key]) != digest(b[key])]
    out["verification_scope"] = ["comparison_only"]
    out["changes"] = [
        {"field": k, "before": digest(a[k]), "after": digest(b[k])} for k in changed
    ]
    if type(a["metrics"]) is dict and type(b["metrics"]) is dict:
        out["metric_changes"] = [
            {"metric": k, "before": a["metrics"].get(k), "after": b["metrics"].get(k)}
            for k in sorted(a["metrics"].keys() | b["metrics"].keys())
            if k in NAMES
            and a["metrics"].get(k) != b["metrics"].get(k)
            and all(
                type(m.get(k)) in (int, float, type(None))
                for m in (a["metrics"], b["metrics"])
            )
        ]
