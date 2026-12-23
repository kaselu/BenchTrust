"""Behavioral tests on public inputs and independently constructed fixtures."""

import io
import json
import os
import stat
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(
    0, os.environ.get("GUARD_PACKAGE", str(BASE / "benchtrust-evidence-guard"))
)
from tools.engine import check
from tools.safety import MAX_FILE, Problem, archive


def fingerprint(obj):
    return sha256(
        json.dumps(
            obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def classification():
    return {
        "truth": [
            {"id": i, "label": value} for i, value in enumerate([1, 1, 1, 0, 0, 0, 0])
        ],
        "predictions": [
            {"id": i, "prediction": v}
            for i, v in reversed(list(enumerate([1, 1, 0, 1, 1, 0, 0])))
        ],
        "positive": 1,
    }


def business_claim():
    return {
        "claim": {
            "metric": "relative_percent",
            "value": 25,
            "source": "S",
            "scope": "external",
        },
        "evidence": [
            {"id": "S", "scope": "external", "data": {"before": 0.64, "after": 0.80}},
            {"id": "Q", "scope": "external", "fields": {"approved": True, "n": 100}},
        ],
        "conditions": [{"id": "Q", "field": "approved", "op": "eq", "value": True}],
    }


def generic():
    data = {"part": 4, "total": 5}
    return {
        "project": {"id": "A", "data": data},
        "report": {
            "project_id": "A",
            "metrics": {"percentage": 80},
            "source_sha256": fingerprint(data),
        },
    }


def zipped(entries, method=zipfile.ZIP_STORED):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=method) as z:
        for name, data in entries:
            z.writestr(name, data)
    return stream.getvalue()


class GuardTests(unittest.TestCase):
    def issue(self, receipt, code):
        self.assertFalse(receipt["success"])
        self.assertNotEqual(receipt["status"], "pass")
        self.assertEqual(receipt["issues"][0]["code"], code)
        self.assertTrue(receipt["recommendations"])
        self.assertNotEqual(receipt["decision"], "release_within_scope")

    def test_binary_metrics_unordered(self):
        r = check("recalculate_metrics", {"data": classification()})
        self.assertEqual(
            r["computed_value"],
            {
                "accuracy": 4 / 7,
                "precision": 1 / 2,
                "recall": 2 / 3,
                "f1": 4 / 7,
                "macro_f1": 4 / 7,
            },
        )
        self.assertEqual(r["counts"]["fp"], 2)

    def test_multiclass_predicted_only_class(self):
        d = {
            "truth": [{"id": 1, "label": "a"}, {"id": 2, "label": "b"}],
            "predictions": [{"id": 1, "prediction": "a"}, {"id": 2, "prediction": "c"}],
        }
        self.assertEqual(
            check("recalculate_metrics", {"data": d})["computed_value"]["macro_f1"],
            1 / 3,
        )

    def test_inflated_accuracy(self):
        self.issue(
            check(
                "recalculate_metrics",
                {"data": classification(), "expected": {"accuracy": 0.95}},
            ),
            "METRIC_MISMATCH",
        )

    def test_undefined_precision(self):
        d = classification()
        for row in d["predictions"]:
            row["prediction"] = 0
        r = check("recalculate_metrics", {"data": d})
        self.issue(r, "ZERO_DENOMINATOR")
        self.assertIsNone(r["computed_value"]["precision"])
        self.assertEqual(r["computed_value"]["f1"], 0)

    def test_chinese_fields(self):
        r = check(
            "recalculate_metrics",
            {
                "数据": {
                    "真值表": [{"编号": "甲", "真实值": "红"}],
                    "预测表": [{"编号": "甲", "预测值": "红"}],
                    "正类": "红",
                },
                "声明值": {"准确率": 1, "宏 F1": 1},
            },
        )
        self.assertTrue(r["success"])

    def test_digit_strings_are_ids(self):
        d = classification()
        d["truth"][0]["id"] = "0"
        self.issue(check("recalculate_metrics", {"data": d}), "SAMPLE_MISMATCH")

    def test_normalization_collision(self):
        d = classification()
        d["truth"][0]["id"], d["truth"][1]["id"] = "e\u0301", " é "
        self.issue(check("recalculate_metrics", {"data": d}), "DUPLICATE_ID")

    def test_duplicate_truth(self):
        d = classification()
        d["truth"].append(d["truth"][0])
        self.issue(check("recalculate_metrics", {"data": d}), "DUPLICATE_ID")

    def test_duplicate_prediction(self):
        d = classification()
        d["predictions"].append(d["predictions"][1])
        r = check("recalculate_metrics", {"data": d})
        self.issue(r, "DUPLICATE_ID")
        self.assertEqual(r["issues"][0]["location"], "predictions[8]")

    def test_missing_prediction(self):
        d = classification()
        d["predictions"].pop()
        self.issue(check("recalculate_metrics", {"data": d}), "SAMPLE_MISMATCH")

    def test_extra_id(self):
        d = classification()
        d["predictions"][0]["id"] = 44
        self.issue(check("recalculate_metrics", {"data": d}), "SAMPLE_MISMATCH")

    def test_cross_table_truth_conflict(self):
        d = classification()
        d["predictions"][0]["label"] = 1
        self.issue(check("recalculate_metrics", {"data": d}), "LABEL_CONFLICT")

    def test_numeric_label_mixed_with_text(self):
        d = classification()
        d["predictions"][0]["prediction"] = "0"
        self.issue(check("recalculate_metrics", {"data": d}), "INVALID_INPUT")

    def test_absent_positive_class(self):
        d = dict(classification(), positive=8)
        self.issue(check("recalculate_metrics", {"data": d}), "ZERO_DENOMINATOR")

    def test_precision_needs_positive(self):
        d = classification()
        del d["positive"]
        self.issue(
            check("recalculate_metrics", {"data": d, "expected": {"precision": 1}}),
            "INVALID_INPUT",
        )

    def test_finite_fraction_accepted(self):
        r = check(
            "recalculate_metrics",
            {"data": {"part": 1, "total": 3}, "expected": {"ratio": 0.333333333}},
        )
        self.assertTrue(r["success"])

    def test_wrong_percentage(self):
        self.issue(
            check(
                "recalculate_metrics",
                {"data": {"part": 3, "total": 4}, "expected": {"percentage": 0.75}},
            ),
            "METRIC_MISMATCH",
        )

    def test_decline(self):
        self.assertEqual(
            check("recalculate_metrics", {"data": {"before": 200, "after": 150}})[
                "computed_value"
            ],
            {"delta": -50, "relative_percent": -25},
        )

    def test_distinguish_percentage_points(self):
        r = check(
            "recalculate_metrics",
            {
                "data": {"before": 0.64, "after": 0.80},
                "expected": {"percentage_points": 25},
            },
        )
        self.issue(r, "METRIC_MISMATCH")
        self.assertEqual(r["computed_value"]["relative_percent"], 25)
        self.assertEqual(r["computed_value"]["percentage_points"], 16)

    def test_points_input_out_of_scale(self):
        self.issue(
            check(
                "recalculate_metrics",
                {
                    "data": {"before": 64, "after": 80},
                    "expected": {"percentage_points": 16},
                },
            ),
            "INVALID_INPUT",
        )

    def test_zero_baseline(self):
        self.issue(
            check("recalculate_metrics", {"data": {"before": 0, "after": 1}}),
            "ZERO_DENOMINATOR",
        )

    def test_zero_baseline_delta_only(self):
        self.assertTrue(
            check(
                "recalculate_metrics",
                {"data": {"before": 0, "after": 1}, "expected": {"delta": 1}},
            )["success"]
        )

    def test_zero_total(self):
        self.issue(
            check("recalculate_metrics", {"data": {"part": 1, "total": 0}}),
            "ZERO_DENOMINATOR",
        )

    def test_boolean_not_number(self):
        self.issue(
            check("recalculate_metrics", {"data": {"part": True, "total": 5}}),
            "INVALID_INPUT",
        )

    def test_unknown_metric(self):
        self.issue(
            check(
                "recalculate_metrics",
                {"data": classification(), "expected": {"auc": 1}},
            ),
            "UNSUPPORTED",
        )

    def test_release_claim(self):
        self.assertEqual(
            check("evaluate_claim", business_claim())["decision"],
            "release_within_scope",
        )

    def test_claim_wrong_source(self):
        d = business_claim()
        d["claim"]["source"] = "Q"
        self.issue(check("evaluate_claim", d), "MISSING_EVIDENCE")

    def test_claim_natural_language(self):
        self.issue(
            check("evaluate_claim", {"claim": "所有产品都合格", "evidence": []}),
            "UNSUPPORTED",
        )

    def test_unapproved(self):
        d = business_claim()
        d["evidence"][1]["fields"]["approved"] = False
        self.issue(check("evaluate_claim", d), "CONDITION_UNMET")

    def test_scope_wrong(self):
        d = business_claim()
        d["evidence"][0]["scope"] = "internal"
        self.issue(check("evaluate_claim", d), "SCOPE_MISMATCH")

    def test_missing_scope(self):
        d = business_claim()
        del d["evidence"][1]["scope"]
        self.issue(check("evaluate_claim", d), "MISSING_EVIDENCE")

    def test_missing_condition_field(self):
        d = business_claim()
        del d["evidence"][1]["fields"]["approved"]
        self.issue(check("evaluate_claim", d), "MISSING_EVIDENCE")

    def test_bool_cannot_substitute_for_count(self):
        d = business_claim()
        d["conditions"][0]["value"] = 1
        self.issue(check("evaluate_claim", d), "CONDITION_UNMET")

    def test_non_comparable_evidence(self):
        self.issue(
            check(
                "check_consistency",
                {
                    "evidence": [
                        {"id": "x", "fields": {"x": 1}},
                        {"id": "y", "fields": {"y": 1}},
                    ]
                },
            ),
            "MISSING_EVIDENCE",
        )

    def test_agreement(self):
        r = check(
            "check_consistency",
            {
                "evidence": [
                    {"id": "x", "fields": {"n": 1}},
                    {"id": "y", "fields": {"n": 1.0}},
                ]
            },
        )
        self.assertEqual(r["comparisons"], 1)
        self.assertTrue(r["success"])

    def test_conflicting_evidence(self):
        self.issue(
            check(
                "check_consistency",
                {
                    "evidence": [
                        {"id": "x", "fields": {"n": 2}},
                        {"id": "y", "fields": {"n": 1}},
                    ]
                },
            ),
            "EVIDENCE_CONFLICT",
        )

    def test_duplicate_sources(self):
        d = business_claim()
        d["evidence"].append(d["evidence"][0])
        self.issue(check("evaluate_claim", d), "DUPLICATE_ID")

    def test_typo_in_conditions(self):
        self.issue(
            check("evaluate_claim", dict(business_claim(), conditons=[])),
            "INVALID_INPUT",
        )

    def test_reference_fields(self):
        r = check(
            "verify_evidence",
            {
                "证据": [{"编号": "甲", "字段": {"批次": "西"}}],
                "引用": [{"编号": "甲", "字段": {"批次": "西"}}],
            },
        )
        self.assertTrue(r["success"])

    def test_ref_id_alone_is_insufficient(self):
        self.issue(
            check(
                "verify_evidence",
                {"evidence": [{"id": "x", "fields": {"n": 1}}], "refs": [{"id": "x"}]},
            ),
            "MISSING_EVIDENCE",
        )

    def test_missing_reference(self):
        self.issue(
            check(
                "verify_evidence",
                {
                    "evidence": [{"id": "x", "fields": {"n": 1}}],
                    "refs": [{"id": "y", "fields": {"n": 1}}],
                },
            ),
            "MISSING_EVIDENCE",
        )

    def test_claim_does_not_echo_private_data(self):
        d = business_claim()
        d["evidence"][1]["fields"]["note"] = "PRIVATE-CUSTOMER-XYZ"
        self.assertNotIn("PRIVATE-CUSTOMER-XYZ", json.dumps(check("evaluate_claim", d)))

    def test_generic_report(self):
        self.assertTrue(check("verify_report", generic())["success"])

    def test_project_mismatch(self):
        d = generic()
        d["report"]["project_id"] = "B"
        self.issue(check("verify_report", d), "PROJECT_MISMATCH")

    def test_changed_project(self):
        d = generic()
        d["project"]["data"].update(part=8, total=10)
        self.issue(check("verify_report", d), "HASH_MISMATCH")

    def test_wrong_report_metric(self):
        d = generic()
        d["report"]["metrics"]["percentage"] = 90
        self.issue(check("verify_report", d), "METRIC_MISMATCH")

    def test_unsupported_report_conclusion(self):
        d = generic()
        d["report"]["claim"] = "可以交付"
        self.issue(check("verify_report", d), "UNSUPPORTED")

    def test_report_threshold(self):
        d = generic()
        d["report"]["claim"] = {"metric": "percentage", "op": "ge", "value": 81}
        self.issue(check("verify_report", d), "CONDITION_UNMET")

    def test_report_needs_fingerprint(self):
        d = generic()
        del d["report"]["source_sha256"]
        self.issue(check("verify_report", d), "INVALID_INPUT")

    def test_compare_receipts(self):
        d = business_claim()
        good = check("evaluate_claim", d)
        d["claim"]["value"] = 16
        bad = check("evaluate_claim", d)
        delta = check("compare_reports", {"before": bad, "after": good})
        self.assertTrue(
            {"claim", "status", "issues"} <= {x["field"] for x in delta["changes"]}
        )
        self.assertEqual(delta["decision"], "checked")

    def test_tampered_receipt(self):
        a = check("evaluate_claim", business_claim())
        b = dict(a, status="fail")
        self.issue(
            check("compare_reports", {"before": a, "after": b}), "REPORT_INTEGRITY"
        )

    def test_compare_reports_metric(self):
        a = generic()["report"]
        b = dict(a, metrics={"percentage": 82}, source_sha256="a" * 64)
        r = check("compare_reports", {"before": a, "after": b})
        self.assertEqual(r["metric_changes"][0]["after"], 82)
        self.assertEqual({x["field"] for x in r["changes"]}, {"evidence", "metrics"})

    def test_identical(self):
        a = generic()["report"]
        self.assertEqual(
            check("compare_reports", {"before": a, "after": a})["changes"], []
        )

    def test_concurrent_determinism(self):
        d = business_claim()
        copy = deepcopy(d)
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: check("evaluate_claim", d), range(30)))
        self.assertTrue(all(r == results[0] for r in results))
        self.assertEqual(copy, d)

    def test_alias_collision(self):
        self.issue(
            check("recalculate_metrics", {"数据": {}, "data": {}}), "DUPLICATE_KEY"
        )

    def test_duplicate_json_key(self):
        self.issue(
            check("recalculate_metrics", b'{"data":{"part":1,"part":2,"total":4}}'),
            "DUPLICATE_KEY",
        )

    def test_nonfinite(self):
        self.issue(
            check("recalculate_metrics", b'{"data":{"part":NaN,"total":4}}'),
            "INVALID_INPUT",
        )

    def test_root_injection(self):
        self.issue(
            check("evaluate_claim", dict(business_claim(), root="private")),
            "INVALID_INPUT",
        )

    def test_empty_payload(self):
        self.issue(check("evaluate_claim", {}), "INVALID_INPUT")

    def test_depth_limit(self):
        self.issue(
            check("verify_report", b'{"a":' + b"[" * 26 + b"]" * 26 + b"}"), "LIMIT"
        )

    def test_limit_large_int(self):
        self.issue(
            check("recalculate_metrics", {"data": {"part": 10**65, "total": 3}}),
            "LIMIT",
        )

    def test_bad_json(self):
        self.issue(check("verify_report", b"\x00\xfe"), "INVALID_INPUT")

    def test_unknown_operation(self):
        self.issue(check("run_upload", {}), "UNSUPPORTED")


class FilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "中文 证据"
        self.root.mkdir()
        self.file = self.root / "验收.txt"
        self.file.write_bytes(b"ok")

    def read(self, name, root=True):
        return check(
            "verify_evidence",
            {
                "evidence": [{"id": "x", "path": name}],
                "refs": [{"id": "x", "sha256": sha256(b"ok").hexdigest()}],
            },
            str(self.root) if root else None,
        )

    def test_chinese_name(self):
        self.assertTrue(self.read(self.file.name)["success"])

    def test_file_changed(self):
        self.file.write_bytes(b"new")
        self.assertEqual(
            self.read(self.file.name)["issues"][0]["code"], "HASH_MISMATCH"
        )

    def test_missing_file(self):
        self.assertEqual(self.read("missing.csv")["status"], "unknown")

    def test_no_root(self):
        self.assertEqual(
            self.read(self.file.name, False)["issues"][0]["code"], "NO_ROOT"
        )

    def test_hardlink(self):
        os.link(self.file, self.root / "second")
        self.assertEqual(self.read("second")["issues"][0]["code"], "UNSAFE_PATH")

    def test_oversized_file(self):
        with self.file.open("wb") as f:
            f.truncate(MAX_FILE + 1)
        self.assertEqual(self.read(self.file.name)["issues"][0]["code"], "LIMIT")

    def test_path_escape(self):
        for name in (
            "../key",
            "/file",
            "C:/users/private",
            "\\\\host\\share",
            "x:stream",
            "con.txt",
            "A/./b",
            "a//b",
            "a\\b",
            "x\x00.txt",
            "d /a",
        ):
            with self.subTest(name=name):
                r = self.read(name)
                self.assertEqual(r["issues"][0]["code"], "UNSAFE_PATH")
                self.assertNotIn(str(self.root), json.dumps(r))

    def test_no_script_execution(self):
        marker = self.root / "should-not-exist"
        self.file.write_text("open('should-not-exist','w')", encoding="utf-8")
        self.assertEqual(self.read(self.file.name)["status"], "fail")
        self.assertFalse(marker.exists())

    def test_pinned_json_file(self):
        d = generic()
        raw = b'{"total":5, "part":4}'
        self.file.write_bytes(raw)
        d["project"] = {"id": "A", "path": self.file.name}
        d["report"]["source_sha256"] = sha256(raw).hexdigest()
        self.assertTrue(check("verify_report", d, str(self.root))["success"])

    def test_malformed_archive(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(b"PK\x03\x04broken")

    def test_zip_path_escape(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_PATH"):
            archive(zipped([("../x.txt", b"bad")]))

    def test_zip_case_alias(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(zipped([("A.txt", b"a"), ("a.txt", b"b")]))

    def test_zip_symlink(self):
        name = zipfile.ZipInfo("file.txt")
        name.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(zipped([(name, b"../target")]))

    def test_zip_expansion(self):
        with self.assertRaisesRegex(Problem, "LIMIT"):
            archive(zipped([("a.csv", b"0" * 1000000)], zipfile.ZIP_DEFLATED))

    def test_many_entries(self):
        with self.assertRaisesRegex(Problem, "LIMIT"):
            archive(zipped([(f"{i}.txt", b"x") for i in range(129)]))

    def test_nested_zip(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(zipped([("a.txt", zipped([("b.txt", b"x")]))]))

    def test_zip_script(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(zipped([("a.py", b"print(1)")]))

    def test_zip_macro(self):
        with self.assertRaisesRegex(Problem, "UNSAFE_ZIP"):
            archive(zipped([("a.xlsm", b"macro")]))
