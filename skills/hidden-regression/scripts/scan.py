"""Scan all two-column groups in paired classifier predictions. Python 3.11+."""
import argparse
import csv
import json
import sys
import unicodedata
from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from pathlib import Path


def normalize(value):
    return unicodedata.normalize("NFC", value.strip())


def describe(counts):
    n, old, new, loss = counts
    return {
        "n": n, "old": old, "new": new, "loss": loss, "gain": loss + new - old,
        "net": old - new, "old_pct": round(100 * old / n, 6),
        "new_pct": round(100 * new / n, 6), "delta_pp": round(100 * (new - old) / n, 6),
    }


def add(counts, old, new):
    counts[0] += 1
    counts[1] += old
    counts[2] += new
    counts[3] += old and not new


def scan(path, *, by=None, roles=("id", "label", "old_pred", "new_pred"),
         min_n=20, drop_pp=10, top=10):
    if not (1 <= min_n <= 100000 and 1 <= drop_pp <= 100 and 1 <= top <= 100):
        raise ValueError("min-n must be 1–100000, drop-pp 1–100 and top 1–100")
    if path.stat().st_size > 12 * 1024 * 1024:
        raise ValueError("CSV exceeds 12 MiB")
    total = [0, 0, 0, 0]
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, strict=True)
        header = [normalize(s) for s in next(reader, [])]
        if (not header or len(header) > 200 or len(set(header)) != len(header)
                or any(not name or len(name) > 80 for name in header)):
            raise ValueError("Expected 1–200 distinct nonempty headers of at most 80 characters")
        axes = list(by) if by is not None else [k for k in header if k.startswith("slice_")]
        columns = [*roles, *axes]
        if not 2 <= len(axes) <= 8 or len(set(columns)) != len(columns):
            raise ValueError("Use 2–8 distinct grouping columns, separate from ID, truth and predictions")
        if any(k not in header for k in columns):
            raise ValueError("Missing required column. Check --id, --truth, --old, --new and --by")
        indices = [header.index(k) for k in columns]
        pairs = list(combinations(range(len(axes)), 2))
        margins = [defaultdict(lambda: [0, 0, 0, 0]) for _ in axes]
        cells = defaultdict(lambda: [0, 0, 0, 0])
        for row in reader:
            if not row:
                continue
            if len(row) != len(header) or len(seen) >= 100000:
                raise ValueError(f"Wrong row width or over 100000 rows at line {reader.line_num}")
            key, label, old_pred, new_pred, *group = [normalize(row[i]) for i in indices]
            if not all([key, label, old_pred, new_pred, *group]) or key in seen:
                raise ValueError(f"Blank required field or duplicate ID at line {reader.line_num}")
            seen.add(key)
            old, new = old_pred == label, new_pred == label
            add(total, old, new)
            for margin, value in zip(margins, group):
                if len(value) > 100 or (value not in margin and len(margin) >= 12):
                    raise ValueError("Each grouping column allows at most 12 values of up to 100 characters")
                add(margin[value], old, new)
            for a, b in pairs:
                add(cells[a, b, group[a], group[b]], old, new)
    if not seen:
        raise ValueError("No paired predictions")
    tested = 0
    findings = []
    for key, counts in cells.items():
        n, old, new, _ = counts
        if n < min_n:
            continue
        tested += 1
        if 100 * (old - new) >= drop_pp * n:
            findings.append((-(old - new), Fraction(new - old, n), key))
    # Match BenchTrust's FULL ranking. Use column order and value text to resolve ties.
    selected = []
    for _, _, key in sorted(findings)[:top]:
        a, b, left, right = key
        rest = [t - k for t, k in zip(total, cells[key])]
        selected.append({
            "filters": {axes[a]: left, axes[b]: right}, "counts": describe(cells[key]),
            "marginals": {axes[a]: describe(margins[a][left]), axes[b]: describe(margins[b][right])},
            "complement": describe(rest) if rest[0] else None,
        })
    if findings:
        status = "hidden" if total[2] >= total[1] else "overall_decline"
    else:
        status = "no_match" if tested else "insufficient_data"
    return {
        "schema": "hidden-regression/1.0", "status": status, "overall": describe(total),
        "axes": axes, "min_n": min_n, "drop_pp": drop_pp,
        "coverage": {"pairs": len(pairs), "observed_groups": len(cells), "tested": tested,
                     "below_min_n": len(cells) - tested, "matched": len(findings),
                     "omitted": len(findings) - len(selected)},
        "findings": selected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    for role, name in (("id", "id"), ("truth", "label"), ("old", "old_pred"), ("new", "new_pred")):
        parser.add_argument("--" + role, default=name)
    parser.add_argument("--by", nargs="+", help="2–8 grouping columns. Defaults to slice_*")
    parser.add_argument("--min-n", type=int, default=20)
    parser.add_argument("--drop-pp", type=int, default=10)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = scan(args.csv, by=args.by, roles=(args.id, args.truth, args.old, args.new),
                      min_n=args.min_n, drop_pp=args.drop_pp, top=args.top)
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as out:
                out.write(text)
        sys.stdout.buffer.write(text.encode("utf-8"))
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
