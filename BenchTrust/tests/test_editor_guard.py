"""End-to-end tests of the copy editor and numeric review, without a network."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from benchtrust.project import InputError
from fieldlab import copies, metrics_guard, reader, workspace
from fieldlab.vault import Vault


def build():
    return dict(scope="release",note="正式批准 R18 对外发布，双方已签字。",
                truth="编号,标准答案\n0001,收件\n0002,退单\n0003,收件",
                predictions=[dict(number=n,text="编号,预测结果\n0003,收件\n0001,退单\n0002,退单")
                             for n in (18,36)])


def change(raw,key,op,**kwargs):
    return copies.duplicate(raw,dict(archive=Vault(raw).archive,key=key,action=op,**kwargs))


class EditorAndGuard(unittest.TestCase):
    def test_shared_original_remains_unchanged(self):
        raw,_=reader.prepare(build())
        old=workspace.run(raw,"release")
        self.assertEqual(old["result"]["answer"]["counts"]["correct"],2)
        self.assertEqual(copies.selection(raw,"R18","prediction",wrong=True)["rows"][0]["id"],"0001")
        child=change(raw,"R18","prediction",id="0001",value="收件")
        result=workspace.run(child,"release")
        self.assertEqual(result["result"]["answer"]["counts"]["correct"],3)
        v=Vault(child)
        v.compute(["R18","R36"])
        self.assertEqual(v.measured["R36"]["correct"],2)
        self.assertEqual(copies.info(v)["base"],Vault(raw).archive)
        self.assertEqual(reader.table_difference(raw,old,child,result)["ids"],["0001"])
        workspace.verify_product(raw,old)
        workspace.verify_product(child,result)
        with self.assertRaises(InputError):
            workspace.verify_product(raw,result)
        self.assertEqual(copies.selection(raw,"R18","prediction",wrong=True)["count"],1)

    def test_reverse_and_restore(self):
        raw,_=reader.prepare(build())
        child=change(raw,"R18","reverse")
        before=workspace.run(raw,"release")
        new=workspace.run(child,"release")
        self.assertEqual(reader.table_difference(raw,before,child,new)["count"],0)
        self.assertEqual(new["result"]["answer"]["counts"],before["result"]["answer"]["counts"])
        self.assertNotEqual(reader.rows(raw,before,False)["locations"],reader.rows(child,new,False)["locations"])

    def test_signed_pending_removed_replaced(self):
        raw,_=reader.prepare(build())
        for action,args in (("document",dict(text="申请使用 R18，尚待客户签字。")),("remove",{})):
            with self.subTest(action=action):
                child=change(raw,"D1",action,**args)
                result=workspace.run(child,"release")
                self.assertFalse(result["result"]["assessment"]["deliverable"])
                self.assertFalse(metrics_guard.review(child,result)["ok"])
                signed=change(child,"D1","document",text="正式批准 R36 对外发布。")
                self.assertEqual(workspace.run(signed,"release")["result"]["answer"]["run"],"R36")
                self.assertEqual(copies.choices(signed)["edited"]["base"],Vault(raw).archive)

    def test_prevent_stale_edit_and_formula(self):
        raw,_=reader.prepare(build())
        with self.assertRaises(InputError):
            copies.duplicate(raw,dict(archive="old",key="D1",action="remove"))
        for value in ("=1+2","@bad","错误\n行","退单"):
            with self.assertRaises(InputError):
                change(raw,"R18","prediction",id="0001",value=value)
        with self.assertRaises(InputError):
            change(raw,"R18","prediction",id="1",value="收件")
        with self.assertRaises(InputError):
            change(raw,"../../abc","document",text="不在目录中")

    def test_import_header_and_mismatch(self):
        q=build()
        raw,_=reader.prepare(q)
        info=reader.import_summary(raw,q)
        self.assertEqual(info["example"],"0001")
        self.assertEqual(info["rows"][1]["fields"],["编号","预测结果"])
        item=q["predictions"][0]
        item["text"]=item["text"].replace("收件","甲").replace("退单","乙")
        self.assertTrue(reader.import_summary(reader.prepare(q)[0],q)["rows"][0]["disjoint"])
        item["text"]=item["text"].replace("0002","02")
        with self.assertRaisesRegex(InputError,"18 号预测表.+0002.+02"):
            reader.prepare(q)
        item["text"]=item["text"].replace("02,","0001,")
        with self.assertRaisesRegex(InputError,"18 号预测表.+0001.+重复"):
            reader.prepare(q)

    def test_plugin_binds_units_to_actual_tables(self):
        raw,original=reader.demo("N07")
        for unit,value,passed in [("percentage_points",25,False),("percentage_points",16,True),
                                   ("relative_percent",25,True),("relative_percent",16,False)]:
            z=metrics_guard.review(raw,original,dict(metric=unit,value=value))
            self.assertTrue(z["available"],z)
            self.assertEqual(z["ok"],passed)
            self.assertEqual([v["correct"] for v in z["scores"]],[16,20])
            self.assertEqual(z["claims"][0]["actual"],16 if unit=="percentage_points" else 25)
            if not passed:
                self.assertEqual(z["claims"][0]["code"],"METRIC_MISMATCH")

    def test_plugin_does_not_promote_missing_altered_or_forged(self):
        raw,original=reader.demo("N08")
        changed=deepcopy(original)
        changed["result"]["answer"]["counts"]["correct"]=25
        self.assertFalse(metrics_guard.review(raw,changed)["ok"])
        with patch.object(metrics_guard,"_engine",side_effect=ImportError):
            self.assertFalse(metrics_guard.review(raw,original)["available"])
        with patch.object(metrics_guard,"_engine",side_effect=ImportError):
            self.assertTrue(workspace.verify_product(raw,original))
        self.assertTrue(metrics_guard.review(raw,original)["ok"])
