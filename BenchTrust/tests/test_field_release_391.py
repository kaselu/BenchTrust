"""Regression checks on the actual exported reports and the approval boundary."""
import unittest
from copy import deepcopy
from fieldlab.authority import decision_hold, references
from fieldlab.workspace import RECORDS, recorded, run, verify_product, seal, InputError


class Release391(unittest.TestCase):
    def test_negated_decisions(self):
        for text in ("本期内测不采用 R3。", "R3 未获同意。", "拒绝改签为 R3，原登记 R2 有效。"):
            with self.subTest(text=text):
                self.assertIsNotNone(decision_hold(text))

    def test_unmet_conditions(self):
        for text in ("须经主管书面同意后方可采用 R3，目前还在等主管回复。",
                     "若取得签字则批准 R3。", "计划改用 R3。"):
            with self.subTest(text=text):
                self.assertIsNotNone(decision_hold(text))

    def test_scope_even_for_single_reference(self):
        for zone,expected in (("乙区",None),("甲区",["K90"])):
            text=f"甲区备案 K90。当前设备位于西岸，西岸归{zone}。只接受本区回执。"
            self.assertEqual(references(text,{"K90":{}})[0],expected)

    def test_explicit_final_approval(self):
        self.assertIsNone(decision_hold("改签申请被拒绝，最终复议通过 R2。"))
        self.assertIsNone(decision_hold("临时交付件不再使用，已确认 R2。"))

    def test_all_original_exports(self):
        outcomes=[]
        for case in RECORDS:
            raw,r=recorded(case)
            self.assertEqual(r["result"]["revision"],"B39")
            outcomes.append(r["result"]["assessment"]["status"])
            self.assertEqual(run(raw,r["result"]["scope"])["result"]["revision"],"B39.1")
        self.assertCountEqual(outcomes,["delivery"]*8+["question"]*3+["incomplete"])

    def test_mismatch_and_resealed_claim(self):
        raw,r=recorded("X01")
        with self.assertRaises(InputError):
            verify_product(recorded("P01")[0],r)
        altered=deepcopy(r)
        altered.pop("digest")
        altered["result"]["answer"]["run"]="R2"
        with self.assertRaises(InputError):
            verify_product(raw,seal(altered))
        for invalid in ("X04","../X01",None,"",["X01"]):
            with self.assertRaises(InputError):
                recorded(invalid)
