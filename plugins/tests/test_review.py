"""Reviewer regressions, including re-sealed synthetic B39 reports."""

import io
import json
import tempfile
import unittest
import zipfile
from hashlib import sha256
from pathlib import Path

from test_guard import business_claim, check, fingerprint


class ReviewTests(unittest.TestCase):
    def test_near_zero_cannot_be_rounded_away(self):
        r = check(
            "recalculate_metrics",
            {"data": {"part": 1, "total": 10**12}, "expected": {"ratio": 0}},
        )
        self.assertEqual(r["status"], "fail")

    def test_standard_float_third(self):
        r = check(
            "recalculate_metrics",
            {"data": {"part": 1, "total": 3}, "expected": {"ratio": 1 / 3}},
        )
        self.assertEqual(r["status"], "pass")

    def test_unsupported_unbound_sidecar(self):
        p = business_claim()
        p["evidence"][0]["fields"] = {"approved": True}
        self.assertEqual(check("evaluate_claim", p)["status"], "review")

    def test_error_does_not_echo_unknown_metric(self):
        r = check(
            "recalculate_metrics",
            {"data": {"part": 1, "total": 2}, "expected": {"patient-123": 1}},
        )
        self.assertNotIn("patient-123", json.dumps(r))

    def test_scope_change_auditable(self):
        p = business_claim()
        a = check("evaluate_claim", p)
        for item in [p["claim"], *p["evidence"]]:
            item["scope"] = "lab"
        b = check("evaluate_claim", p)
        diff = check("compare_reports", {"before": a, "after": b})
        self.assertIn("evidence", [i["field"] for i in diff["changes"]])


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        truth, pred = b"id,label\nb,0\na,1\n", b"id,prediction\na,1\nb,1\n"
        doc = "批准用途为回归".encode()
        tables, hashes = (
            ["truth.csv", "pred.csv"],
            [sha256(x).hexdigest() for x in (truth, pred)],
        )
        meta = {
            "documents": {
                "D2": {
                    "scope": "regression",
                    "role": "order",
                    "seq": 1,
                    "path": "书.txt",
                }
            },
            "runs": {"R1": hashes},
            "tables": tables,
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for k, v in [
                ("index.btindex.json", json.dumps(meta)),
                ("书.txt", doc),
                (tables[0], truth),
                (tables[1], pred),
            ]:
                z.writestr(k, v)
        raw = buf.getvalue()
        (self.root / "工程.zip").write_bytes(raw)
        counts = {"correct": 1, "n": 2, "percent": 50.0, "exact_percent": "50"}
        args = {"cite": ["D2"], "run": "R1", "scope": "regression", "effect": "signed"}
        self.r = {
            "archive": sha256(raw).hexdigest(),
            "revision": "B39.1",
            "scope": "regression",
            "goal": "regression",
            "answer": dict(args, counts=counts.copy(), issue=None),
            "bindings": {"R1": {"paths": tables, "sha256": hashes}},
            "measured": {"R1": counts.copy()},
            "assessment": {
                "deliverable": True,
                "status": "delivery",
                "applicability": "confirmed",
                "located": True,
                "recomputed": True,
            },
            "events": [
                {
                    "number": 1,
                    "action": "read",
                    "args": {"docs": ["D2"]},
                    "sources": {
                        "D2": {"path": "书.txt", "sha256": sha256(doc).hexdigest()}
                    },
                    "observation": {"notes": {"D2": doc.decode()}},
                },
                {
                    "number": 2,
                    "action": "submit",
                    "args": args.copy(),
                    "sources": {},
                    "observation": {"accepted": True, "verified": counts.copy()},
                },
            ],
        }

    def verify(self, **extra):
        report = {"result": self.r}
        report["digest"] = fingerprint(report)
        return check(
            "verify_report",
            {"project": {"path": "工程.zip", **extra}, "report": report},
            str(self.root),
        )

    def test_minimal_history(self):
        self.assertEqual(self.verify()["computed_value"], {"accuracy": 0.5})

    def test_external_run_disagrees(self):
        self.assertEqual(
            self.verify(authorized_run="R2")["issues"][0]["code"], "SCOPE_MISMATCH"
        )

    def test_forged_percent_resealed(self):
        self.r["answer"]["counts"]["percent"] = 95
        self.assertEqual(self.verify()["issues"][0]["code"], "METRIC_MISMATCH")

    def test_forged_event_resealed(self):
        self.r["events"][0]["observation"]["notes"]["D2"] = "更换签批"
        self.assertEqual(self.verify()["issues"][0]["code"], "REPORT_INTEGRITY")

    def test_changed_archive(self):
        (self.root / "工程.zip").write_bytes(b"different")
        self.assertEqual(self.verify()["issues"][0]["code"], "PROJECT_MISMATCH")

    def test_halted_run_not_deliverable(self):
        self.r["assessment"]["deliverable"] = False
        self.assertEqual(self.verify()["status"], "review")

    def test_misaligned_proof(self):
        self.r["bindings"]["R1"]["paths"].reverse()
        self.assertEqual(self.verify()["issues"][0]["code"], "HASH_MISMATCH")

    def test_order_resealed(self):
        self.r["events"][1]["number"] = 3
        self.assertEqual(self.verify()["status"], "fail")

    def test_mismatched_submit(self):
        self.r["events"][1]["args"]["run"] = "R9"
        self.assertEqual(self.verify()["status"], "fail")

    def test_observation_is_independently_checked(self):
        self.r["events"][1]["observation"]["verified"]["correct"] = 2
        self.assertEqual(self.verify()["issues"][0]["code"], "METRIC_MISMATCH")

    def test_unknown_history_version(self):
        self.r["revision"] = "B40"
        self.assertEqual(self.verify()["status"], "unknown")
