"""Focused contract and replay tests. They never contact a model."""
import unittest
from copy import deepcopy
from fieldlab.board import Board,VerifiedBoard
from fieldlab.workspace import recorded,history,seal,verify_product,run
from benchtrust.project import InputError

class InvestigationTests(unittest.TestCase):
    def open_case(self,key):
        raw,r=recorded(key)
        b=Board(raw,r["result"]["scope"],"C",True,False,True)
        b.model_input=deepcopy(b.safe())
        for e in r["result"]["events"][:2]:
            res=b.step(e["action"],e["args"])
            self.assertNotIn("error",res)
        return b

    def test_quote_and_approval(self):
        b=self.open_case("P02")
        p=dict(scope="release",run="R2",effect="signed",cite=["K76","K35"],decision="校印栏记载 R2，双方已确认。")
        self.assertTrue(b.step("submit",p)["accepted"])
        self.assertEqual(b.answer["counts"]["correct"],62)
        self.assertEqual(b.result()["revision"],"B41")

    def test_unknown_excerpt_not_kept(self):
        b=self.open_case("P02")
        p=dict(scope="release",run="R2",effect="signed",cite=["K76","K35"],decision="不存在的任意字符串")
        self.assertEqual(b.step("submit",p)["error"],"quote_not_observed")
        self.assertNotIn("不存在的任意字符串",str(b.events))
        self.assertFalse(b.answer)

    def test_wrong_claim_not_delivered(self):
        b=self.open_case("P02")
        p=dict(scope="release",run="R3",effect="signed",cite=["K76","K35"],decision="校印栏记载 R2，双方已确认。")
        obs=b.step("submit",p)
        self.assertEqual(obs["error"],"quote_not_observed")
        obs=b.step("submit",{**p,"decision":"临时发布 R3。"})
        self.assertEqual(obs["error"],"claim_not_supported")
        self.assertFalse(b.answer)
        self.assertNotIn("R2",obs["review"])

    def test_correctable_does_not_become_question(self):
        b=self.open_case("P02")
        self.assertIn("error",b.step("clarify",dict(scope="release",source="K35",gap="approval",excerpt="双方已确认。")))
        self.assertFalse(b.answer)

    def test_validate_untrusted_parameters(self):
        b=self.open_case("P02")
        self.assertNotIn("fake",str(b.sanitize("clarify",dict(scope="release",source="K35",gap="approval",excerpt="fake"))))
        for value in (None,{},[],1,{"cite":{}},{"decision":True}):
            self.assertEqual(b.sanitize("submit",value),{})
            self.assertEqual(b.sanitize("clarify",value),{})
        self.assertNotIn("decision",b.tool_schema("read")["properties"])

    def test_historical_evidence_and_baseline(self):
        for k in ("X01","P01","P02","P04","X02","X13"):
            raw,r=recorded(k)
            self.assertEqual(r["result"]["revision"],"B39")
            self.assertEqual(run(raw,r["result"]["scope"])["result"]["revision"],"B41")
            self.assertEqual(Board(raw,"acceptance","A").prompt,VerifiedBoard(raw,"acceptance","A").prompt)
            for cycle in (1,2,3):
                history(k,cycle)
