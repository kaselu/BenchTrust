"""Offline product checks using only the standard library. These tests never start a model."""
import base64
from copy import deepcopy
from collections import Counter
import json
import unittest
from unittest.mock import patch
from fieldlab import reader, server, workspace as ws
from benchtrust.project import InputError

def trial():
    return {
        "scope":"acceptance",
        "truth":"编号,标准答案\n01,办退货\n02,查快递\n03,办退货\n04,查快递\n05,查快递",
        "predictions":[dict(number=2,text="编号,预测结果\n05,查快递\n01,查快递\n02,查快递\n04,查快递\n03,办退货")],
        "note":"本次客户验收正式采用 R2，双方已签字确认。"
    }

class TestReading(unittest.TestCase):
    def test_trial_and_no_display_overlay(self):
        raw,n=reader.prepare(trial())
        self.assertEqual(n,5)
        result=ws.run(raw,"请核对客户验收该用哪次测试。")
        self.assertEqual(result["usage"]["requests"],0)
        self.assertEqual(result["result"]["answer"]["counts"]["correct"],4)
        data=reader.rows(raw,result)
        self.assertEqual(data["names"],{})
        self.assertEqual(data["rows"],[dict(id="01",truth="办退货",prediction="查快递",correct=False,example="")])
        self.assertEqual(reader.prepare(trial())[0],raw)

    def test_all_new_records(self):
        outcomes={a:Counter() for a in "ABC"}
        calls=Counter()
        for i in range(1,9):
            rows=reader.comparison("N%02d"%i)["rows"]
            self.assertEqual([x["arm"] for x in rows],list("ABC"))
            for item in rows:
                a=item["arm"]
                outcomes[a][item["view"]["status"]]+=1
                calls[a]+=item["report"]["usage"]["requests"]
        self.assertEqual(outcomes["A"], Counter(delivery=4,question=2,incomplete=2))
        self.assertEqual(outcomes["A"],outcomes["B"])
        self.assertEqual(outcomes["C"],Counter(delivery=4,question=4))
        self.assertEqual(dict(calls),dict(A=0,B=8,C=30))

    def test_all_previous_transcripts(self):
        for prefix,n in (("X",20),("P",9)):
            for i in range(1,n+1):
                for k in (1,2,3):
                    with self.subTest(prefix=prefix,i=i,cycle=k):
                        ws.history(prefix+str(i).zfill(2),k)
        for name in ws.RECORDS:
            ws.recorded(name)

    def test_verified_rows_and_page_boundaries(self):
        raw,r=reader.demo("N08")
        errors=reader.rows(raw,r)
        self.assertEqual((errors["count"],errors["total"]),(25,2))
        self.assertEqual([x["id"] for x in errors["rows"]],["S008","S020"])
        self.assertEqual(errors["names"],{"0":"查快递","1":"办退货"})
        for x in errors["rows"]:
            self.assertEqual((x["truth"],x["prediction"]),("1","0"))
            self.assertIn("退货",x["example"])
        data=sum((reader.rows(raw,r,False,i)["rows"] for i in range(3)),[])
        self.assertEqual((len(set(x["id"] for x in data)),sum(x["correct"] for x in data)),(25,23))
        self.assertEqual(reader.rows(raw,r,False,10000)["page"],2)
        for page in (-1,None,True,10001,1.5):
            with self.assertRaises(InputError):reader.rows(raw,r,False,page)

    def test_claim_and_table_mismatch(self):
        raw,r=reader.demo("N08")
        with self.assertRaises(InputError):reader.rows(reader.demo("N07")[0],r)
        with self.assertRaises(InputError):reader.rows(*reader.demo("N03"))
        altered=deepcopy(r)
        altered["result"]["answer"]["counts"]["correct"]=25
        altered.pop("digest")
        with self.assertRaises(InputError):reader.rows(raw,ws.seal(altered))

    def test_delimiters_and_row_validation(self):
        v,keys=reader.as_csv("\ufeff编号\t应转给\r\n001\t办退货\r\n002\t查快递\r\n",True)
        self.assertEqual(keys,{"001","002"})
        self.assertEqual(v.decode(),"id,label\n001,办退货\n002,查快递\n")
        for txt in ("编号,标准答案\n01,甲\n01,乙","编号,标准答案\n01,","id,label\n1,=1+2",
                    "id,label\n1,hello,extra","id,label\n1,\"unclosed","id,label","id,other\n1,0",""):
            with self.assertRaises(InputError):reader.as_csv(txt,True)

    def test_pairing_and_approval_input(self):
        t=trial()
        for sources in ([],[dict(text="id,prediction\n04,错",number=2)],
                        t["predictions"]*2, t["predictions"]*4, [dict(number=True,text="")]):
            with self.assertRaises(InputError):reader.prepare(dict(t,predictions=sources))
        for note in ("",None,"采用 R20。","采用 R2a。","采用 R2"+"字"*501):
            with self.assertRaises(InputError):reader.prepare(dict(t,note=note))
        for key in (None,"../N08",["N08"],"N09",""):
            with self.assertRaises(InputError):reader.demo(key)
        with self.assertRaises(InputError):reader.demo("N08","D")

    def test_held_application_is_not_a_score(self):
        raw,r=reader.demo("N03")
        last=r["result"]["events"][-1]
        self.assertEqual(last["action"],"clarify")
        self.assertIn("尚待客户签字",last["args"]["excerpt"])
        self.assertFalse(r["result"]["assessment"]["deliverable"])
        self.assertIsNone(r["result"]["answer"]["run"])
        self.assertEqual(reader.demo("N03","A")[1]["result"]["assessment"]["status"],"incomplete")

    def test_private_preview_does_not_send_question_or_tables(self):
        raw,_=reader.prepare(trial())
        sentinel="仅限本机的备注"
        preview=ws.preview(raw,"客户验收"+sentinel)
        visible=json.dumps(preview["visible"],ensure_ascii=False)
        for x in (sentinel,"办退货","查快递","approval.txt","truth.csv","双方已签字确认"):
            self.assertNotIn(x,visible)
        self.assertEqual(preview["visible"]["scope"],"acceptance")
        self.assertIn(sentinel,str(ws.preview(raw,"客户验收"+sentinel,True)["visible"]))

    def test_live_consent_is_specific_expiring_and_single_use(self):
        raw=reader.demo("N08")[0]
        q=dict(raw=base64.b64encode(raw).decode(),goal="核对对外发布",mode="live",notes=True,share=False)
        with server.create() as srv, patch.object(server.Job,"run",side_effect=AssertionError("a model job must not start")) as run:
            h=object.__new__(server.Handler)
            h.server=srv
            h.path="/preview"
            self.assertNotIn("ticket",h.handle_api(dict(q,notes=False)))
            for diff in (dict(goal="核对客户验收"),dict(notes=False),dict(share=True),dict(raw=base64.b64encode(reader.demo("N03")[0]).decode())):
                h.path="/preview"
                grant=h.handle_api(q)["ticket"]
                h.path="/begin"
                with self.assertRaises(InputError):h.handle_api(dict(q,accept=grant,**diff))
                with self.assertRaises(InputError):h.handle_api(dict(q,accept=grant))
            h.path="/preview"
            grant=h.handle_api(q)["ticket"]
            srv.offers[grant]=(srv.offers[grant][0],0)
            h.path="/begin"
            with self.assertRaises(InputError):h.handle_api(dict(q,accept=grant))
            run.assert_not_called()
            self.assertEqual(srv.jobs,{})
