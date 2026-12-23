"""Run four cross-domain examples against this checkout or a standalone install."""

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent


def cases() -> list:
    """Pair original submissions with precisely described corrections."""
    rows = []
    descriptions = [
        (
            "模型评估",
            "准确率 95%",
            "4 个 ID 配对后仅答对 3 个。",
            "把准确率更正为 75%，原表不变。",
        ),
        (
            "业务周报",
            "提升 25 个百分点",
            "64% 升至 80%，相对增幅与百分点混用。",
            "把提升改为 16 个百分点，相对增幅仍是 25%。",
        ),
        (
            "质量验收",
            "合格率 98%，申请交付",
            "Q-17 批次有 196 件合格，200 件受检，签批尚未通过。",
            "模拟收到同批次已批准的验收回执，再检查交付条件。",
        ),
        (
            "科研复核",
            "复现实验成功率 62.5%",
            "已提交 15 次成功和 24 次试验，缺少预注册记录。",
            "补入独立预注册记录，在复现用途下重新检查。",
        ),
    ]
    for i, path in enumerate(sorted(HERE.glob("0*.json"))):
        bad = json.loads(path.read_text(encoding="utf-8"))
        good = deepcopy(bad)
        if i == 0:
            good["claim"]["value"] = 0.75
        if i == 1:
            good["结论"]["值"] = 16
        if i == 2:
            good["evidence"][1]["fields"]["approved"] = True
        if i == 3:
            good["evidence"].append(
                {
                    "id": "protocol",
                    "scope": "replication",
                    "fields": {"registered": True},
                }
            )
        rows.append((descriptions[i], bad, good))
    assert len(rows) == 4
    return rows


def evaluate(package: Path) -> list:
    """Call the actual plugin engine for both stages and compare both receipts."""
    sys.path.insert(0, str(package.resolve()))
    from tools.engine import check

    results = []
    for i, (desc, bad, good) in enumerate(cases()):
        a, b = (check("evaluate_claim", p) for p in (bad, good))
        assert a["status"] == ("unknown" if i == 3 else "fail"), a
        assert b["decision"] == "release_within_scope", b
        diff = check("compare_reports", {"before": a, "after": b})
        assert diff["success"] and diff["changes"]
        results.append(
            {
                "story": desc,
                "before": a,
                "after": b,
                "changes": diff["changes"],
                "requests": [bad, good],
            }
        )
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "--package",
        type=Path,
        default=HERE.parent / "benchtrust-evidence-guard",
    )
    cli.add_argument("--html", type=Path)
    args = cli.parse_args()
    results = evaluate(args.package)
    for row in results:
        print(
            row["story"][0],
            row["before"]["status"],
            row["before"]["issues"][0]["code"],
            "→",
            row["after"]["status"],
            row["after"]["computed_value"],
        )
    if args.html:
        template = (HERE / "replay.html.in").read_text(encoding="utf-8")
        args.html.write_text(
            template.replace(
                "/*CASES*/",
                json.dumps(results, ensure_ascii=False).replace("<", "\\u003c"),
            ),
            encoding="utf-8",
        )
