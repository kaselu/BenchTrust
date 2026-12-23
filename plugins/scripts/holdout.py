"""Freeze case definitions, then run separately on a distribution extracted from ZIP."""

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path


def prepare(seed: int) -> list:
    """Independent integer/count oracle. Never import the plugin when generating cases."""
    rng = random.Random(seed)
    cases = []
    for i in range(12):
        n = rng.randrange(13, 103)
        hit = rng.randrange(1, n - 1)
        correct = rng.sample(range(n), hit)
        labels = [rng.choice(["晴", "阴", "雨"]) for _ in range(n)]
        predictions = [
            {"id": j, "prediction": v if j in correct else "其他"}
            for j, v in enumerate(labels)
        ]
        rng.shuffle(predictions)
        data = {
            "truth": [{"id": j, "label": v} for j, v in enumerate(labels)],
            "predictions": predictions,
        }
        old, new = rng.sample(range(20, 95), 2)
        num = rng.randrange(1, 100)
        for title, data_item, metric, expected, decision in [
            ("paired", data, "accuracy", round(hit / n, 10), "pass"),
            ("inflated", data, "accuracy", (hit + 1) / n, "fail"),
            (
                "points",
                {"before": old / 100, "after": new / 100},
                "percentage_points",
                new - old,
                "pass",
            ),
            (
                "relative-as-points",
                {"before": old / 100, "after": new / 100},
                "percentage_points",
                (new - old) * 100 / old,
                "fail",
            ),
            ("production", {"part": num, "total": 100}, "percentage", num, "pass"),
            (
                "wrong-unit",
                {"part": num, "total": 100},
                "percentage",
                num / 100,
                "fail",
            ),
            (
                "no-baseline",
                {"before": 0, "after": num},
                "relative_percent",
                num,
                "unknown",
            ),
            ("missing-source", None, "ratio", num / 100, "unknown"),
            ("invalid-type", {"part": True, "total": num}, "ratio", 1 / num, "review"),
        ]:
            payload = {
                "claim": {"source": "x", "metric": metric, "value": expected},
                "evidence": [{"id": "x", "data": data_item}]
                if data_item is not None
                else [],
            }
            cases.append({"id": f"{title}-{i:02d}", "input": payload, "gold": decision})
    return cases


def score(package: Path, cases: list) -> dict:
    """Separate wrong releases, wrong rejections, abstentions and mismatched decisions."""
    sys.path.insert(0, str(package.resolve()))
    from tools.engine import check

    rows = []
    for case in cases:
        result = check("evaluate_claim", case["input"])
        rows.append(
            {
                "id": case["id"],
                "gold": case["gold"],
                "status": result["status"],
                "code": next((x["code"] for x in result["issues"]), None),
            }
        )
    return {
        "n": len(rows),
        "gold": dict(Counter(x["gold"] for x in rows)),
        "actual": dict(Counter(x["status"] for x in rows)),
        "false_release": sum(
            x["gold"] != "pass" and x["status"] == "pass" for x in rows
        ),
        "false_reject": sum(
            x["gold"] == "pass" and x["status"] == "fail" for x in rows
        ),
        "abstain_on_decidable": sum(
            x["gold"] in ("pass", "fail") and x["status"] in ("unknown", "review")
            for x in rows
        ),
        "mismatches": [x for x in rows if x["gold"] != x["status"]],
        "rows": rows,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("package", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--seed", type=int, default=20261223)
    args = cli.parse_args()
    inputs = prepare(args.seed)
    frozen = json.dumps(
        inputs, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    result = score(args.package, inputs)
    result.update(seed=args.seed, input_sha256=hashlib.sha256(frozen).hexdigest())
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in result.items() if k != "rows"})[:650])
    sys.exit(bool(result["mismatches"]))
