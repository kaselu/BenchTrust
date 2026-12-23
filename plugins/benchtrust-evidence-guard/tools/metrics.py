"""Exact-ratio classification and business metrics, with explicit units."""

from collections import Counter
from fractions import Fraction
from typing import Any

from .safety import Problem, require, sequence, shape, text

ALIASES = {
    "数据": "data",
    "真值表": "truth",
    "预测表": "predictions",
    "正类": "positive",
    "样本编号": "id",
    "编号": "id",
    "样本ID": "id",
    "标识": "id",
    "真实值": "label",
    "真值": "label",
    "预测值": "prediction",
    "预测": "prediction",
    "y_true": "label",
    "y_pred": "prediction",
    "pred": "prediction",
    "target": "label",
    "基期": "before",
    "现期": "after",
    "分子": "part",
    "分母": "total",
    "声明值": "expected",
    "指标": "metric",
    "值": "value",
    "结论": "claim",
    "引用": "refs",
    "证据": "evidence",
    "来源": "source",
    "范围": "scope",
    "条件": "conditions",
    "字段": "fields",
    "字段名": "field",
    "运算符": "op",
    "文件": "path",
    "指纹": "sha256",
    "报告": "report",
    "工程": "project",
    "工程编号": "project_id",
    "数据指纹": "source_sha256",
    "指标值": "metrics",
    "旧报告": "before",
    "新报告": "after",
    "状态": "status",
}
METRICS = {
    "准确率": "accuracy",
    "精确率": "precision",
    "查准率": "precision",
    "召回率": "recall",
    "宏F1": "macro_f1",
    "宏 F1": "macro_f1",
    "百分比": "percentage",
    "百分数": "percentage",
    "比例": "ratio",
    "变化量": "delta",
    "相对增幅": "relative_percent",
    "百分点": "percentage_points",
}
CLASSIFICATION = {"accuracy", "precision", "recall", "f1", "macro_f1"}
NAMES = CLASSIFICATION | {
    "percentage",
    "ratio",
    "delta",
    "relative_percent",
    "percentage_points",
}


def keys(obj: dict) -> dict:
    """Translate structural keys only, leaving arbitrary evidence fields untouched."""
    require(type(obj) is dict)
    out = {ALIASES.get(k, k): v for k, v in obj.items()}
    require(len(out) == len(obj), "DUPLICATE_KEY")
    return out


def metric_name(name: str) -> str:
    """Map Chinese metric names and case variants to canonical names."""
    name = text(name)
    name = METRICS.get(name, name.lower())
    require(name in NAMES, "UNSUPPORTED")
    return name


def number(value: Any) -> Fraction:
    """Use decimal spelling rather than binary floats for ratios."""
    require(type(value) in (int, float))
    ratio = Fraction(str(value))
    require(abs(ratio) <= 10**15 and ratio.denominator <= 10**24, "LIMIT")
    return ratio


def token(value: Any) -> tuple:
    """Prevent implicit bool/int or numeric/text label coercion."""
    require(type(value) in (str, int))
    return (type(value), text(value) if type(value) is str else value)


def aligned(data: dict) -> tuple[Counter, Counter, Counter, int]:
    """Pair exactly by unique ID, with optional prediction-side truth checks."""
    shape(data, "truth predictions", "positive")
    truth, seen = {}, set()
    actual, guesses, correct = Counter(), Counter(), Counter()
    for i, row in enumerate(sequence(data["truth"], 20_000), 1):
        row = keys(row)
        shape(row, "id label")
        key = token(row["id"])
        require(key not in truth, "DUPLICATE_ID", f"truth[{i}]")
        truth[key] = token(row["label"])
    for i, row in enumerate(sequence(data["predictions"], 20_000), 1):
        row = keys(row)
        shape(row, "id prediction", "label")
        key, pred = token(row["id"]), token(row["prediction"])
        loc = f"predictions[{i}]"
        require(key not in seen, "DUPLICATE_ID", loc)
        seen.add(key)
        require(key in truth, "SAMPLE_MISMATCH", loc)
        label = truth[key]
        if "label" in row:
            require(token(row["label"]) == label, "LABEL_CONFLICT", loc)
        require(pred[0] is label[0], "INVALID_INPUT", loc)
        actual[label] += 1
        guesses[pred] += 1
        if label == pred:
            correct[label] += 1
    require(seen == truth.keys(), "SAMPLE_MISMATCH")
    require(len(actual.keys() | guesses.keys()) <= 256, "LIMIT")
    return actual, guesses, correct, len(seen)


def _divide(a: Fraction | int, b: Fraction | int) -> Fraction:
    require(b != 0, "ZERO_DENOMINATOR")
    return Fraction(a, b)


def calculate(data: dict) -> tuple[dict, dict]:
    """Return defined metrics and aggregate trace counts. Undefined ratios are null."""
    data = keys(data)
    if "truth" in data or "predictions" in data:
        a, p, tp, n = aligned(data)
        labels = a.keys() | p.keys()
        f1 = {k: Fraction(2 * tp[k], a[k] + p[k]) for k in labels}
        correct = sum(tp.values())
        values = {
            "accuracy": Fraction(correct, n),
            "macro_f1": sum(f1.values()) / len(labels),
        }
        trace = {"n": n, "correct": correct, "classes": len(labels)}
        if "positive" in data:
            pos = token(data["positive"])
            require(pos in labels, "ZERO_DENOMINATOR")
            values.update(
                precision=Fraction(tp[pos], p[pos]) if p[pos] else None,
                recall=Fraction(tp[pos], a[pos]) if a[pos] else None,
                f1=f1[pos],
            )
            trace.update(tp=tp[pos], fp=p[pos] - tp[pos], fn=a[pos] - tp[pos])
        return values, trace
    if "part" in data or "total" in data:
        shape(data, "part total")
        ratio = _divide(number(data["part"]), number(data["total"]))
        return {"ratio": ratio, "percentage": ratio * 100}, {}
    shape(data, "before after")
    old, new = number(data["before"]), number(data["after"])
    values = {
        "delta": new - old,
        "relative_percent": 100 * (new - old) / old if old else None,
    }
    if 0 <= old <= 1 and 0 <= new <= 1:
        values["percentage_points"] = 100 * (new - old)
    return values, {}


def render(values: dict) -> dict:
    """Round once for JSON display. Checks use the unrounded ratios."""
    return {k: float(v) if v is not None else None for k, v in values.items()}


def assess(data: dict, expected: dict | None, result: dict) -> None:
    """Calculate once and bind every declared metric to the same raw inputs."""
    values, trace = calculate(data)
    result.update(computed_value=render(values), counts=trace)
    if expected is None:
        if None in values.values():
            raise Problem("ZERO_DENOMINATOR")
        return
    require(type(expected) is dict and expected, "MISSING_EVIDENCE")
    claimed = {metric_name(k): number(v) for k, v in expected.items()}
    require(len(claimed) == len(expected), "DUPLICATE_KEY")
    result["expected_value"] = render(claimed)
    for name, val in claimed.items():
        if name not in values:
            raise Problem("INVALID_INPUT", name)
        if values[name] is None:
            raise Problem("ZERO_DENOMINATOR", name)
        tolerance = min(Fraction(1, 10**9), abs(values[name]) / 10**8)
        if abs(values[name] - val) > tolerance:
            raise Problem("METRIC_MISMATCH", name)
