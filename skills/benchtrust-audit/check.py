"""Self-contained tests for the published offline runner."""
from pathlib import Path
import json, subprocess, sys, tempfile, unittest

root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/"scripts"))
from audit import audit
from example import TABLES, bundle, sample


class Checks(unittest.TestCase):
    def test_shuffled(self):
        r=audit(bundle(TABLES))
        self.assertEqual(r["metrics"]["accuracy_pct"],75)
        self.assertAlmostEqual(r["metrics"]["macro_f1"],11/15)
        self.assertIsNone(r["split_overlap"])

    def test_overlap(self):
        r=audit(bundle({**TABLES,"train.csv":"id\n001\n"}))
        self.assertEqual((r["status"],r["split_overlap"]),("review",1))
        self.assertNotIn("metrics",r)

    def test_duplicate_and_missing(self):
        for rows in ["001,A\n001,B\n","001,A\n","001,A\n002,B\n003,A\n004,\n"]:
            r=audit(bundle({**TABLES,"predictions.csv":"id,prediction\n"+rows}))
            self.assertNotIn("metrics",r)

    def test_conflicting_truth(self):
        rows="id,y_true,y_pred\n001,B,B\n002,B,B\n003,A,A\n004,B,B\n"
        self.assertEqual(audit(bundle({**TABLES,"predictions.csv":rows}))["status"],"review")

    def test_approved(self):
        r=audit(sample(),"acceptance")
        self.assertEqual((r["run"],r["references"]),("R4",["Z11","Z82"]))
        self.assertEqual(r["metrics"]["correct"],3)
        self.assertNotIn("正式签收",json.dumps(r,ensure_ascii=False))

    def test_scope(self):
        self.assertEqual(audit(sample())["status"],"review")
        self.assertNotIn("metrics",audit(sample(),"release"))

    def test_missing(self):
        r=audit(sample(missing=True),"acceptance")
        self.assertEqual((r["issue"],r["refs"]),("missing",["Z82"]))

    def test_conditional_and_veto(self):
        for note in ["不采用 R4。","须经书面同意后方可采用 R4。","申请改签为 R4，申请被拒绝。","授权已撤销。"]:
            self.assertNotIn("metrics",audit(sample(note),"acceptance"))

    def test_no_cross_area(self):
        r=audit(sample(head="南区备案 Z82。设备位于松林，松林归北区。"),"acceptance")
        self.assertEqual(r["status"],"review")

    def test_no_path_escape(self):
        with self.assertRaises(ValueError):
            audit(bundle({**TABLES,"../data.txt":""}))

    def test_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"input.zip").write_bytes(sample())
            cmd=[sys.executable,"-B","-X","utf8",root/"scripts/audit.py","--project",p/"input.zip","--scope","acceptance","--output",p]
            first=subprocess.run(cmd,capture_output=True)
            self.assertEqual(first.returncode,0,first.stderr)
            self.assertEqual(json.loads(first.stdout),json.loads((p/"audit.json").read_bytes()))
            self.assertIn("75.0%",(p/"audit.html").read_text("utf8"))
            self.assertEqual(subprocess.run(cmd,capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main(verbosity=2)
