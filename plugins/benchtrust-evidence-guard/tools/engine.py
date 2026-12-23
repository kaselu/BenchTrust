"""Single deterministic protocol for the host, CLI, and offline demonstration."""

import csv
from typing import Any

from .decisions import compare, evidence_check, generic_report
from .history import verify_history
from .metrics import assess, keys
from .safety import ERRORS, Files, Problem, digest, parse, require, shape, validate_tree

OPERATIONS = (
    "verify_evidence",
    "recalculate_metrics",
    "verify_report",
    "check_consistency",
    "compare_reports",
    "evaluate_claim",
)


def check(operation: str, payload: Any, root: str | None = None) -> dict:
    """Check a request. The trusted caller owns root and the transport size limit."""
    out = {
        "operation": operation if operation in OPERATIONS else "invalid",
        "version": "1.0.0",
        "status": "pass",
        "claim": None,
        "expected_value": None,
        "computed_value": None,
        "issues": [],
        "evidence": [],
        "recommendations": [],
        "verification_scope": [],
        "input_sha256": None,
        "limitations": ["no_authenticity_attestation", "structured_checks_only"],
    }
    code, location = None, ""
    try:
        require(operation in OPERATIONS, "UNSUPPORTED")
        if type(payload) is bytes:
            payload = parse(payload)
        validate_tree(payload)
        out["input_sha256"] = digest(payload)
        p = keys(payload)
        files = Files(root)
        if operation == "recalculate_metrics":
            shape(p, "data", "expected")
            require("expected" not in p or type(p["expected"]) is dict)
            out["verification_scope"] = ["arithmetic"]
            out["evidence"].append({"index": 1, "sha256": digest(p["data"])})
            assess(p["data"], p.get("expected"), out)
        elif operation == "verify_report":
            shape(p, "report project")
            report = p["report"]
            if type(report) is str:
                report = parse(files.read(report))
            require(type(report) is dict)
            project = keys(p["project"])
            if "result" in report:
                verify_history(report, project, files, out)
            else:
                generic_report(report, project, files, out)
        elif operation == "compare_reports":
            compare(p, out)
        else:
            evidence_check(p, files, out, operation)
    except Problem as exc:
        code, location = exc.code, exc.location
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        csv.Error,
        OverflowError,
    ):
        code = "INVALID_INPUT"
    except (RecursionError, MemoryError):
        code = "LIMIT"
    except Exception:  # noqa: BLE001 - fail closed at the untrusted tool boundary
        code = "INTERNAL"
    if code:
        out["status"], advice = ERRORS[code]
        out["issues"].append({"code": code, "location": location})
        out["recommendations"].append(advice)
    out["success"] = out["status"] == "pass"
    out["decision"] = {
        "fail": "block",
        "review": "human_review",
        "unknown": "request_evidence",
    }.get(out["status"], "checked")
    if out["success"] and operation == "evaluate_claim":
        out["decision"] = "release_within_scope"
    out["verification_id"] = digest(out)
    return out
