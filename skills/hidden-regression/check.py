"""Run the public example and boundary checks with no SDK or network."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "examples/upgrade.csv"
sys.path.insert(0, str(ROOT / "scripts"))
from scan import scan


class Check(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "sample.csv"

    def write(self, rows, header=("id", "label", "old_pred", "new_pred", "slice_site", "slice_os")):
        with self.path.open("w", newline="", encoding="utf-8-sig") as file:
            csv.writer(file).writerows([header, *rows])
        return self.path

    def test_demo_and_output_protection(self):
        cmd = [sys.executable, "-B", "-X", "utf8", ROOT / "scripts/scan.py",
               DEMO, "--output", self.path]
        data = subprocess.check_output(cmd)
        self.assertEqual(json.loads(data), json.loads((ROOT / "examples/expected.json").read_bytes()))
        self.assertEqual(json.loads(data)["findings"][0]["counts"]["delta_pp"], -30)
        self.assertNotIn(b"S001", data)
        previous = self.path.read_bytes()
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
        self.assertEqual(previous, self.path.read_bytes())

    def test_inclusive_cutoffs(self):
        rows = [(i, "A", "A", "B" if i < 2 else "A", "x", "y") for i in range(21)]
        self.assertEqual(scan(self.write(rows[:19]))["status"], "insufficient_data")
        hit = scan(self.write(rows[:20]))
        self.assertEqual(hit["status"], "overall_decline")
        self.assertIsNone(hit["findings"][0]["complement"])
        self.assertEqual(scan(self.write(rows))["status"], "no_match")

    def test_priority_and_truncation(self):
        rows = [(f"{g}-{i}", 0, 0, int(i < lost), g, "a")
                for g, n, lost in [("A", 40, 8), ("B", 20, 7), ("C", 30, 8)]
                for i in range(n)]
        data = scan(self.write(rows), top=2)
        self.assertEqual([r["filters"]["slice_site"] for r in data["findings"]], ["C", "A"])
        self.assertEqual(data["coverage"]["omitted"], 1)
        self.assertEqual(scan(self.write(reversed(rows)), top=2), data)

    def test_custom_names_and_overlapping_groups(self):
        rows = [(i, "是", "是", "否", "东", "日", "甲") for i in range(20)]
        cols = ["样本", "真值", "旧", "新", "区域", "时段", "设备"]
        report = scan(self.write(rows, cols), roles=cols[:4], by=cols[4:])
        self.assertEqual(report["coverage"]["matched"], 3)
        self.assertEqual(report["overall"]["loss"], 20)

    def test_bad_inputs(self):
        row = ["a", "A", "A", "B", "x", "y"]
        for rows in ([], [row, [" a ", *row[1:]]], [row[:-1]], [[*row[:3], "", "x", "y"]],
                     [[i, 0, 0, 1, i, "a"] for i in range(13)]):
            with self.assertRaises(ValueError):
                scan(self.write(rows))
        for opts in ({"by": ["id", "slice_site"]}, {"by": ["slice_site"]},
                     {"by": ["slice_site", "slice_site"]}, {"drop_pp": 0}, {"min_n": 0}):
            with self.assertRaises(ValueError):
                scan(DEMO, **opts)


if __name__ == "__main__":
    unittest.main(verbosity=2)
