"""Regression tests for report transfer only. No live model or SDK required."""
import hashlib
import io
import json
import threading
import unittest
import zipfile
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
from fieldlab import reader, server, workspace as ws
from benchtrust.project import InputError


def packet(lines, truth=None, decision="双方已签字确认，本次客户验收采用 R8。", scope="acceptance"):
    raw,_ = reader.prepare(dict(scope=scope, note=decision,
        truth=truth or "编号,标准答案\n001,甲\n002,乙\n003,丙",
        predictions=[dict(number=8, text="编号,预测结果\n"+lines)]))
    return raw,ws.run(raw,scope)


def missing_table():
    raw,_ = packet("002,甲\n001,甲\n003,丙")
    with zipfile.ZipFile(io.BytesIO(raw)) as src:
        items={p:src.read(p) for p in src.namelist()}
    idx = json.loads(items["public.btindex.json"])
    target, = [n for n in idx["tables"] if hashlib.sha256(items[n]).hexdigest() == idx["runs"]["R8"][1]]
    added = [(target,items.pop(target))]
    idx["tables"].remove(target)
    items["public.btindex.json"] = json.dumps(idx,ensure_ascii=False).encode()
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as out:
        for name,value in items.items():
            out.writestr(zipfile.ZipInfo(name),value)
    source = b.getvalue()
    return source,ws.run(source,"acceptance"),added


class ReportFlow(unittest.TestCase):
    def test_locations_and_page(self):
        raw,r=packet("003,丙\n001,甲\n002,甲")
        view=reader.rows(raw,r)
        self.assertEqual(view["locations"],[[3,4]])
        self.assertEqual(view["rows"][0]["id"],"002")
        self.assertIn("含表头",view["line_units"][0])
        self.assertEqual(reader.rows(raw,r,False)["locations"],[[2,3],[3,4],[4,2]])

    def test_row_change(self):
        before=packet("003,丙\n001,甲\n002,甲")
        after=packet("002,乙\n001,甲\n003,丙")
        d=reader.table_difference(*before,*after)
        self.assertEqual((d["ids"],d["before"],d["after"],d["n"]),(["002"],2,3,3))
        self.assertEqual(before[1]["usage"]["requests"]+after[1]["usage"]["requests"],0)

    def test_shuffled_and_unchanged(self):
        x=packet("003,丙\n001,甲\n002,甲")
        y=packet("002,甲\n001,甲\n003,丙")
        self.assertEqual(reader.table_difference(*x,*y)["count"],0)
        self.assertEqual(reader.table_difference(*x,*x)["status"],"unchanged")

    def test_different_samples_and_labels(self):
        x=packet("003,丙\n001,甲\n002,甲")
        y=packet("003,丙\n001,甲\n002,甲","编号,标准答案\n001,甲\n002,甲\n003,丙")
        z=packet("003,丙\n004,甲\n002,甲","编号,标准答案\n004,甲\n002,乙\n003,丙")
        self.assertEqual(reader.table_difference(*x,*y)["status"],"labels")
        self.assertEqual(reader.table_difference(*x,*z),dict(status="population",added=1,removed=1))

    def test_different_goals_or_archives(self):
        x=packet("003,丙\n001,甲\n002,甲")
        y=packet("003,丙\n001,甲\n002,甲",decision="双方已批准对外发布 R8。",scope="release")
        self.assertEqual(reader.table_difference(*x,*y)["status"],"scope")
        with self.assertRaises(InputError):
            reader.table_difference(x[0],y[1],*x)
        self.assertEqual(reader.table_difference(*x,*reader.demo("N03"))["status"],"unavailable")

    def test_exact_supplement(self):
        raw,r,files=missing_table()
        self.assertEqual(r["result"]["answer"]["issue"],"files")
        keep=deepcopy(r)
        result=ws.resume_tables(raw,r,files)
        self.assertEqual(result["counts"]["correct"],2)
        self.assertEqual(result["requests"],0)
        reader.verify_receipt(result,json.dumps(result))
        self.assertEqual(keep,r)
        with self.assertRaises(InputError):
            ws.resume_tables(raw,r,[(files[0][0],files[0][1]+b" ")])

    def test_wrong_record(self):
        raw,r,files=missing_table()
        result=ws.resume_tables(raw,r,files)
        edit=deepcopy(result)
        edit["counts"]["correct"]=3
        for value in [json.dumps(edit),json.dumps(dict(result,parent="0"*64)),
                      json.dumps(r),'{','null','{"a":1,"a":1}',None]:
            with self.subTest(value=str(value)[:30]):
                with self.assertRaises(InputError):
                    reader.verify_receipt(result,value)

    def test_cancel_during_verification(self):
        raw,_=reader.demo("N08")
        lock=threading.Lock()
        job=server.Job(guard=lock)
        svc=SimpleNamespace(jobs={"item":job},guard=lock)
        start=threading.Event()
        finish=threading.Event()
        def delayed(*args):
            start.set()
            self.assertTrue(finish.wait(5))
            return ws.verify_product(*args)
        with patch.object(server,"verify_product",delayed):
            t=threading.Thread(target=job.run,args=(raw,"release",False,False,False,None))
            t.start()
            try:
                self.assertTrue(start.wait(5))
                handler=SimpleNamespace(path="/cancel",server=svc)
                x=server.Handler.handle_api(handler,dict(job="item"))
                self.assertEqual(x["state"],"cancelled")
            finally:
                finish.set()
                t.join(6)
        self.assertFalse(t.is_alive())
        self.assertTrue(job.finished)
        self.assertEqual(job.state,"cancelled")
        self.assertIsNone(job.report)
        self.assertIsNone(job.changed)

    def test_pause_then_resume_and_terminal_state(self):
        job=server.Job()
        svc=SimpleNamespace(jobs={"item":job},guard=job.guard)
        def signal(route):
            return server.Handler.handle_api(SimpleNamespace(path=route,server=svc),dict(job="item"))
        self.assertEqual(signal("/pause")["state"],"paused")
        t=threading.Thread(target=job.publish,args=("done",{"ok":True}))
        t.start()
        try:
            self.assertEqual(signal("/state")["state"],"paused")
        finally:
            signal("/continue")
            t.join(5)
        self.assertFalse(t.is_alive())
        self.assertEqual(signal("/cancel")["state"],"done")
        self.assertEqual(job.report,{"ok":True})
        job.publish("failed",error="late")
        self.assertEqual(job.state,"done")
        self.assertIsNone(job.error)
