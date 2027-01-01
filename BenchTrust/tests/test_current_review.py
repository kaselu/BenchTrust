"""Synthetic, manually supplied actions for the release contract. No model is invoked."""
import io
import json
import unittest
import zipfile
from hashlib import sha256
from fieldlab import reader, workspace
from fieldlab.board import Board
from fieldlab.authority import assess


def fixture(documents, scope="release", swap=False, change=None):
    docs, data, runs, tables = {}, {}, {}, []
    for i,(key,tag,text) in enumerate(documents):
        name=f"档案/{100-i}号便笺.md"
        docs[key]=dict(scope=scope, seq=7 if tag=="order" else 43, path=name, role=tag)
        if text is not None:
            data[name]=text.encode()
    for key, correct in [("R13",2),("R28",3)]:
        ids=["007","008","009","010"]
        truth=["红","蓝","红","蓝"]
        pred=[t if i<correct else ("红" if t=="蓝" else "蓝") for i,t in enumerate(truth)]
        if change and key=="R28":
            if change=="ids":
                ids[-1]="003"
            else:
                truth[2]="蓝"
        runs[key]=[]
        for col,values in [("label",truth),("prediction",pred)]:
            name=f"结果/{col}.{key}.csv"
            rows=list(zip(ids,values))
            if col=="prediction":
                rows.reverse()
            data[name]=("id,"+col+"\n"+"".join(f"{k},{v}\n" for k,v in rows)).encode()
            runs[key].append(sha256(data[name]).hexdigest())
            tables.append(name)
    data["目录.btindex.json"]=json.dumps(dict(documents=docs,runs=runs,tables=tables)).encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        for name in sorted(data, reverse=swap):
            z.writestr(zipfile.ZipInfo(name),data[name],compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def investigate(raw, keys, scope="release"):
    b=Board(raw,scope,"C",True,False,True)
    for batch in keys:
        ids=[batch] if isinstance(batch,str) else batch
        out=b.step("read",dict(prior="unknown",reason="authority",docs=ids))
        assert not out.get("error"),out
    return b


def submit(b, refs, quote, run="R28", scope="release", kind="signed"):
    out=b.step("submit",dict(scope=scope,run=run,cite=refs,effect=kind,decision=quote))
    assert b.model_stats["requests"]==0
    return bool(out.get("accepted"))


class CurrentReview(unittest.TestCase):
    def test_grant_matches_actual_purpose_and_date(self):
        for msg in (
            "R28 已经签章，仅限内部自测。","正式批准采用 R28，授权昨天到期。",
            "已签收 R28 的申请，正式批复正在办理。","R28 已通过初审，仍需领导批准。",
            "原先批准 R13。本轮如获签字后，最终批准 R28。","R28 已签字，发布权限已冻结。","文件批准使用 R28，下月起生效。",
            "批准对外采用 R28。当前授权已撤销。","原准备采用 R13，最终确认采用 R28，尚待客户签字。",
            "原稿是 R13，若客户同意，最终确认采用 R28。","已签署确认采用 R28，严禁外传。",
            "原申请 R13 已被否决。最终批准 R28，仍需财务复核。",
        ):
            with self.subTest(msg=msg):
                b=investigate(fixture([("XY31","order",msg)]),["XY31"])
                self.assertFalse(submit(b,["XY31"],msg))

    def test_current_grant_after_previous_refusal(self):
        for msg in ("此前外发仍需上级批准，现上级已签字批准本次对外发布 R28。",
                    "原提案 R13 被否决。经重新审议，最终批准 R28，双方已盖章。",
                    "双方已签署，正式批准公布 R28 的准确率。未经许可不得外传原始数据。",
                    "先前的审批曾未通过。现双方已经重新签署，最终确认采用 R28。"):
            with self.subTest(msg=msg):
                b=investigate(fixture([("RA31","order",msg)]),["RA31"])
                self.assertTrue(submit(b,["RA31"],msg))

    def test_correction_does_not_override_superior_condition(self):
        main="仅当总经理同意后，才可按书面凭证 FC443 执行。"
        leaf="原稿为 R13，最终确认采用 R28，双方已盖章。"
        b=investigate(fixture([("WU91","order",main),("FC443","seal",leaf)]),["WU91","FC443"])
        self.assertFalse(submit(b,["WU91","FC443"],leaf))

    def test_equal_rank_requires_unconditional_agreement(self):
        for other,ok in [("正式批准使用 R28。",True),("本次正式批准采用 R13。",False),
                         ("批准使用 R28，仅限内部。",False),("正式批准 R28，前提是完成审计。",False),
                         ("总部批准 R28，仅供本部门使用。",False)]:
            with self.subTest(other=other):
                msg="本次正式批准采用 R28。"
                b=investigate(fixture([("V103","order",other),("U81","order",msg)]),[["U81","V103"]])
                self.assertEqual(ok,submit(b,["U81","V103"],msg))

    def test_incomplete_quote_can_be_corrected(self):
        msg="草稿暂定 R13。复核后改签为 R28，双方盖章。"
        refs=["DD221","HX88"]
        b=investigate(fixture([("DD221","order","正式凭据为 HX88。"),("HX88","receipt",msg)]),refs)
        self.assertFalse(submit(b,refs,"R28"))
        self.assertEqual(b.events[-1]["observation"]["error"],"quote_not_observed")
        self.assertFalse(submit(b,refs,"草稿暂定 R13。",kind="retain"))
        self.assertTrue(submit(b,refs,"复核后改签为 R28，双方盖章。"))
        self.assertEqual(b.result()["revision"],"B41")
        self.assertEqual(b.result()["answer"]["counts"]["correct"],3)

    def test_question_source_gap_and_citation(self):
        msg="申请采用 R28，尚待客户签字。"
        raw=fixture([("X73","order","正式依据见 FK2。"),("FK2","receipt",msg),("ZW8","memo","培训申请尚待签字。")])
        b=investigate(raw,["X73",["FK2","ZW8"]])
        for k,g,ok in [("ZW8","approval",False),("FK2","effective_date",False),("FK2","approval",True)]:
            z=b.step("clarify",dict(scope="release",source=k,gap=g,excerpt=b.v.opened[k]))
            self.assertEqual(bool(z.get("accepted")),ok)
        self.assertIn("客户签字",b.result()["question"])

    def test_index_depends_on_fact_not_filename(self):
        cases=[
            ("一次性结清看结算证明","分期支付查分期约定","结算证明","分期约定","本次一次性结清","本次分三笔付款"),
            ("整批到货看收货清单","分批到货查运输附单","收货清单","运输附单","本批一次全部到货","本批尚有第二车"),
        ]
        for single,multi,first,second,one,many in cases:
            for fact,want in [(one,"HX41"),(many,"T903"),("本次安排尚未确定",None)]:
                for ref in ("HX41","T903"):
                    with self.subTest(fact=fact,ref=ref):
                        main=f"{second} T903，{first} HX41。{multi}，{single}。{fact}。"
                        inventory=[("AL65","order",main),("HX41","seal","双方签字确认采用 R28。"),
                                   ("T903","annex","双方签字确认采用 R13。"),("BA14","memo","排版使用 R13。")]
                        b=investigate(fixture(inventory,"acceptance",ref=="HX41"),["AL65"],"acceptance")
                        b.step("read",dict(prior="unknown",reason="follow_reference",docs=[ref],fact=fact,
                                           clause=single if ref=="HX41" else multi,relation="alternative"))
                        self.assertEqual(submit(b,["AL65",ref],b.v.opened[ref],
                                                "R28" if ref=="HX41" else "R13","acceptance"),ref==want)

    def test_missing_applicable_annex_cannot_use_alternative(self):
        main="主协议 PDF2，分期单 HK7。单笔付款看主协议，分期付款查分期单。本次分期付款。"
        b=investigate(fixture([("Q71","order",main),("PDF2","seal","批准 R28。"),("HK7","annex",None)]),["Q71"])
        b.step("read",dict(prior="unknown",reason="follow_reference",docs=["HK7"],
                           fact="本次分期付款",clause="分期付款查分期单",relation="alternative"))
        self.assertTrue(b.step("ask",dict(scope="release",issue="missing",refs=["HK7"])).get("accepted"))

    def test_population_identity_at_exact_threshold(self):
        msg="若候选 R28 在同一批样本的准确率较原批提高至少 25 个百分点时生效，否则保留原批次。"
        for change in ("ids","labels",None):
            with self.subTest(change=change):
                raw=fixture([("Q85","order","原先已签 R13，更换标准见 GA772。"),("GA772","check",msg)],
                            "regression",change=change)
                b=investigate(raw,["Q85","GA772"],"regression")
                b.v.compute(["R13","R28"])
                self.assertEqual(assess(b,"regression").status=="supported",not change)
                self.assertFalse(submit(b,["Q85","GA772"],msg,scope="regression",kind="signed"))
                if not change:
                    self.assertTrue(submit(b,["Q85","GA772"],msg,scope="regression",kind="condition_met"))

    def test_history_uses_original_contract(self):
        for arm in "ABC":
            raw,original=reader.demo("N08",arm)
            self.assertEqual(workspace.verify_product(raw,original),original)
            self.assertEqual(workspace.run(raw,"release")["result"]["revision"],"B41")


    def test_model_observes_actual_request_limit_and_stops(self):
        msg="双方已确认采用 R28。"
        b=Board(fixture([("Q71","order","正式依据为 YC4。"),("YC4","receipt",msg)]),
                "release","C",True,False,True)
        b.limit_requests(2)
        self.assertEqual(b.safe()["request_limit"],2)
        self.assertIn("最多2次",b.prompt)
        first=b.step("read",dict(prior="unknown",reason="authority",docs=["Q71"]))
        self.assertEqual(first["turns_left"],1)
        self.assertIn("一次决策",first["budget_note"])
        second=b.step("read",dict(prior="unknown",reason="follow_reference",docs=["YC4"]))
        self.assertEqual(second["turns_left"],0)
        self.assertFalse(b.choices())
        r=b.result()
        self.assertIsNone(r["answer"])
        self.assertFalse(r["assessment"]["deliverable"])
        self.assertIn("已用完",r["assessment"]["reason"])
        self.assertEqual(b.model_stats["requests"],0)
