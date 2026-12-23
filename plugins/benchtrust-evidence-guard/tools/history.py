"""Independent verifier for a bounded, explicitly identified subset of B39 reports."""

import csv
import io
from fractions import Fraction

from .metrics import calculate
from .safety import (
    Files,
    Problem,
    archive,
    digest,
    parse,
    require,
    sequence,
    sha,
    shape,
)


def _rows(raw: bytes, label: str) -> list[dict]:
    names = (
        {"label", "y_true", "truth", "target", "真实值"}
        if label == "label"
        else {"prediction", "y_pred", "pred", "预测值"}
    )
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = [k.strip().lower() for k in next(rows, [])]
    require(1 < len(header) <= 64 and len(set(header)) == len(header))
    ids = [i for i, k in enumerate(header) if k in {"id", "sample_id", "样本id"}]
    cols = [i for i, k in enumerate(header) if k in names]
    require(len(ids) == len(cols) == 1)
    result = []
    for row in rows:
        require(len(row) == len(header))
        require(len(result) < 20_000, "LIMIT")
        result.append({"id": row[ids[0]], label: row[cols[0]]})
    return result


def _measure(run: str, r: dict, meta: dict, members: dict, out: dict) -> dict:
    binding = r["bindings"][run]
    a, b = binding["paths"]
    hashes = meta["runs"][run]
    require(a != b and a in meta["tables"] and b in meta["tables"], "REPORT_INTEGRITY")
    require(a in members and b in members, "MISSING_FILE")
    require(
        hashes == binding["sha256"] == [sha(members[a]), sha(members[b])]
        and hashes[0] != hashes[1],
        "HASH_MISMATCH",
    )
    require(a.lower().endswith(".csv") and b.lower().endswith(".csv"), "UNSUPPORTED")
    _, counts = calculate(
        {
            "truth": _rows(members[a], "label"),
            "predictions": _rows(members[b], "prediction"),
        }
    )
    n, hits = counts["n"], counts["correct"]
    pct = Fraction(100 * hits, n)
    out["evidence"].extend(
        {"role": kind, "sha256": h} for kind, h in zip(("truth", "predictions"), hashes)
    )
    return {
        "correct": hits,
        "n": n,
        "percent": round(float(pct), 8),
        "exact_percent": str(pct),
    }


def _same_counts(claimed: dict, actual: dict) -> bool:
    return (
        type(claimed) is dict
        and type(claimed.get("correct")) is int
        and type(claimed.get("n")) is int
        and type(claimed.get("percent")) in (int, float)
        and claimed == actual
    )


def verify_history(report: dict, project: dict, files: Files, out: dict) -> None:
    """Replay source bindings and counted observations, never certify document meaning."""
    shape(project, "path", "scope authorized_run")
    out["verification_scope"] = [
        "B39_digest",
        "archive",
        "document_bindings",
        "event_counts",
        "csv_accuracy",
    ]
    out["limitations"].append("no_semantic_authority_or_full_agent_replay")
    r = report["result"]
    require(r.get("revision") in ("B39", "B39.1"), "UNSUPPORTED")
    require(
        report.get("digest")
        == digest({k: v for k, v in report.items() if k != "digest"}),
        "REPORT_INTEGRITY",
    )
    raw = files.read(project["path"])
    require(sha(raw) == r["archive"], "PROJECT_MISMATCH")
    out["evidence"].append({"role": "archive", "sha256": sha(raw)})
    members = archive(raw)
    indices = [k for k in members if k.lower().endswith(".btindex.json")]
    require(len(indices) == 1, "REPORT_INTEGRITY")
    meta = parse(members[indices[0]])
    shape(meta, "documents tables runs")
    require(type(meta["tables"]) is list and len(meta["tables"]) <= 50, "LIMIT")
    scope = r["scope"]
    require(
        scope in {"acceptance", "release", "regression"}
        and project.get("scope", scope) == scope,
        "SCOPE_MISMATCH",
    )
    if r.get("goal") in ("acceptance", "release", "regression"):
        require(r["goal"] == scope, "SCOPE_MISMATCH")
    opened, observed, paths = set(), [], set()
    events = sequence(r["events"], 64)
    for i, e in enumerate(events, 1):
        require(
            type(e["number"]) is int
            and e["number"] == i
            and e["action"] in {"read", "submit", "compute", "ask", "stop"},
            "REPORT_INTEGRITY",
        )
        obs = e["observation"]
        if e["action"] == "read":
            require(set(e["sources"]) == set(obs.get("notes", {})), "REPORT_INTEGRITY")
        else:
            require(not e["sources"], "REPORT_INTEGRITY")
        for doc, source in e["sources"].items():
            require(doc in e["args"]["docs"] and doc not in opened, "REPORT_INTEGRITY")
            name = meta["documents"][doc]["path"]
            require(name in members, "MISSING_FILE")
            require(name not in paths and name != indices[0], "REPORT_INTEGRITY")
            paths.add(name)
            require(
                name == source["path"] and sha(members[name]) == source["sha256"],
                "HASH_MISMATCH",
                f"events[{i}]",
            )
            require(name not in meta["tables"] and members[name], "REPORT_INTEGRITY")
            if name.lower().endswith(".xlsx"):
                raise Problem("UNSUPPORTED")
            raw_note = members[name].decode("utf-8-sig")
            if name.lower().endswith((".json", ".jsonl")):
                chunks = (
                    [raw_note]
                    if name.lower().endswith(".json")
                    else raw_note.splitlines()
                )
                raw_note = "\n".join(
                    parse(x.encode())["note"] for x in chunks if x.strip()
                )
            require(
                raw_note.strip() == obs["notes"][doc],
                "REPORT_INTEGRITY",
                f"events[{i}]",
            )
            opened.add(doc)
            out["evidence"].append(
                {"event": i, "role": "document", "sha256": source["sha256"]}
            )
        for field in ("measurements", "observed"):
            observed.extend(obs.get(field, {}).items())
        if obs.get("accepted") is True:
            require(i == len(events), "REPORT_INTEGRITY")
    answer = r.get("answer")
    if (
        not answer
        or not answer.get("counts")
        or r["assessment"].get("deliverable") is not True
    ):
        raise Problem("INCOMPLETE")
    require(
        r["assessment"]["status"] == "delivery"
        and r["assessment"]["applicability"] == "confirmed"
        and r["assessment"]["recomputed"] is True
        and r["assessment"]["located"] is True,
        "REPORT_INTEGRITY",
    )
    last = events[-1]
    require(
        last["action"] == "submit"
        and last["observation"].get("accepted") is True
        and not answer.get("issue")
        and all(
            last["args"].get(k) == answer[k] for k in ("scope", "run", "cite", "effect")
        ),
        "REPORT_INTEGRITY",
    )
    require(answer["scope"] == scope, "SCOPE_MISMATCH")
    cites = sequence(answer["cite"], 36)
    require(len(cites) == len(set(cites)) and set(cites) <= opened, "MISSING_EVIDENCE")
    require(
        all(meta["documents"][k]["scope"] in (scope, "all") for k in cites),
        "SCOPE_MISMATCH",
    )
    run = answer["run"]
    if "authorized_run" in project:
        require(project["authorized_run"] == run, "SCOPE_MISMATCH")
        out["verification_scope"].append("external_run_constraint")
    require(
        run in r["measured"]
        and r["measured"].keys() == r["bindings"].keys()
        and len(r["measured"]) <= 3,
        "REPORT_INTEGRITY",
    )
    measured = {k: _measure(k, r, meta, members, out) for k in r["measured"]}
    value = measured[run]
    out["counts"] = {"correct": value["correct"], "n": value["n"]}
    out["computed_value"] = {"accuracy": value["correct"] / value["n"]}
    pct = answer["counts"].get("percent")
    require(type(pct) in (float, int))
    out["expected_value"] = {"accuracy": pct / 100}
    for key, claimed in [
        *r["measured"].items(),
        *observed,
        (run, answer["counts"]),
        (run, last["observation"]["verified"]),
    ]:
        require(
            key in measured and _same_counts(claimed, measured[key]), "METRIC_MISMATCH"
        )
