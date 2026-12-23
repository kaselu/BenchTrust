"""Read local B39/B39.1 release archives only. Never run historic agents."""

import json
import sys
from pathlib import Path


def replay(package: Path, publication: Path) -> list:
    """Check twelve release cases and three previously reserved B39.1 reports."""
    sys.path.insert(0, str(package.resolve()))
    from tools.engine import check

    root = publication / "BenchTrust"
    rows = []
    for case in sorted((root / "实测回放").glob("*.json")):
        name = case.stem
        folder = "pairs" if name.startswith("P") else "bounded"
        file = f"B32实测/{folder}/X{name[1:]}.zip"
        expected = "review" if name in ("P02", "P04", "X06", "X13") else "pass"
        rows.append(
            ("B39", name, root, case.relative_to(root).as_posix(), file, expected)
        )
    holdout = publication / "B39.1-实测-20261223"
    for name in ["浮岛", "云海", "否定"]:
        rows.append(
            (
                "B39.1",
                name,
                holdout,
                name + ".json",
                name + ".zip",
                "review" if name == "否定" else "pass",
            )
        )
    assert len(rows) == 15
    result = []
    for version, name, base, report, archive, expected in rows:
        receipt = check(
            "verify_report", {"report": report, "project": {"path": archive}}, str(base)
        )
        result.append(
            {
                "revision": version,
                "case": name,
                "expected": expected,
                "actual": receipt["status"],
                "counts": receipt.get("counts"),
                "issues": receipt["issues"],
                "verification_id": receipt["verification_id"],
            }
        )
    return result


if __name__ == "__main__":
    rows = replay(Path(sys.argv[1]), Path(sys.argv[2]))
    Path(sys.argv[3]).write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for case in rows:
        print(case["case"], case["actual"], case["counts"], case["issues"])
    sys.exit(any(r["expected"] != r["actual"] for r in rows))
