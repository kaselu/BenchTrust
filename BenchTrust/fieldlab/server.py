"""Loopback-only demonstration. User archives remain in memory, exports are explicit."""
import base64,json,secrets,threading,time,webbrowser
from importlib.util import find_spec
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from .workspace import (ROOT,run,preview,history,recorded,presentation,verify_product,resume_tables,update_summary,
                        Pause,InputError,MAX_ZIP,MAX_MEMBER,require)

from . import reader, copies, metrics_guard

STATIC=Path(__file__).resolve().parent/"static"
class Job:
    def __init__(self,batch=None,guard=None):
        self.guard=guard if guard is not None else threading.Lock()
        self.batch=batch
        self.finished=False
        self.events=[]
        self.state="running"
        self.report=None
        self.error=None
        self.resume=threading.Event()
        self.resume.set()
        self.changed=None
    def gate(self):
        # Coordinate the result publisher and the cancel/pause endpoints.
        while True:
            with self.guard:
                if self.state != "paused":
                    return self.state == "running"
            if not self.resume.wait(15):
                with self.guard:
                    if self.state == "paused" and not self.resume.is_set():
                        self.state = "cancelled"
                        return False

    def publish(self, state, report=None, changes=None, error=None):
        while self.gate():
            with self.guard:
                if self.state == "running":
                    self.report, self.changed, self.error = report, changes, error
                    self.state = state
                    return

    def run(self,raw,goal,live,share,notes,parent,prior_raw=None):
        try:
            r=run(raw,goal,live,share,notes,self.events.append,gate=self.gate,batch=self.batch)
            if not self.gate():
                return
            verify_product(raw,r)
            changed = update_summary(parent,r) if parent else None
            if parent and prior_raw is not None:
                changed["tables"] = reader.table_difference(prior_raw, parent, raw, r)
                changed["results"] = [reader.short_result(prior_raw,parent),reader.short_result(raw,r)]
            self.publish("done", report=r, changes=changed)
        except (InputError,Pause) as e:
            self.publish("failed", error=str(e)[:150])
        except (Exception,SystemExit):
            self.publish("failed", error="调查中止。请检查运行环境、模型凭据及本机账本，不会自动改用规则。")
        finally:
            with self.guard:
                self.finished=True

    def data(self):
        return dict(events=list(self.events),state=self.state,report=self.report,error=self.error,changes=self.changed)

def unpack(s,limit=MAX_ZIP):
    require(type(s)==str and len(s)<2*limit,"附件超过上限")
    raw=base64.b64decode(s,validate=True)
    require(0<len(raw)<=limit,"附件大小不正确")
    return raw

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def respond(self,obj,typ="application/json",status=200):
        if isinstance(obj,dict) and obj.get("report"):
            obj=dict(obj,serialized=json.dumps(obj["report"],ensure_ascii=False,indent=1))
        if isinstance(obj,dict) and "digest" in obj and "counts" in obj:
            obj=dict(report=obj,serialized=json.dumps(obj,ensure_ascii=False,indent=1))
        data=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type",typ+"; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(data)
    def allowed(self):
        return self.headers.get("Host")==self.server.address
    def do_GET(self):
        if not self.allowed():return self.respond({},status=403)
        files={"/":("index.html","text/html"),"/desk.css":("desk.css","text/css"),"/desk.js":("desk.js","text/javascript")}
        if self.path not in files:return self.respond({},status=404)
        name,typ=files[self.path]
        data=(STATIC/name).read_bytes().replace(b"__NONCE__",self.server.nonce.encode())
        if name=="index.html":
            enabled=all(find_spec(m) is not None for m in ("openjiuwen","win32cred","pywintypes"))
            data=data.replace(b"__SDK__",b"yes" if enabled else b"no")
        self.respond(data,typ)
    def do_POST(self):
        if (not self.allowed() or self.headers.get("Origin")!="http://"+self.server.address or
            self.headers.get("X-Desk")!=self.server.nonce or self.headers.get_content_type()!="application/json"):
            return self.respond({},status=403)
        try:
            n=int(self.headers["Content-Length"])
            require(0<n<48*1024**2,"请求过大")
            q=json.loads(self.rfile.read(n))
            require(isinstance(q,dict),"请求无效")
            self.respond(self.handle_api(q))
        except (InputError,Pause) as e:self.respond(dict(error=str(e)[:180]),status=400)
        except (Exception,SystemExit):self.respond(dict(error="文件无法读取。请使用下载的原资料包和对应的核验记录，或选择“用自己的表格”。"),status=400)
    def handle_api(self,q):
        s=self.server
        if self.path=="/sample":
            raw,r=reader.demo(q.get("case"),q.get("arm","C"))
            return dict(report=r,view=presentation(raw,r),roles=reader.roles(raw),raw=base64.b64encode(raw).decode())
        if self.path=="/compare":
            return reader.comparison(q.get("case"))
        if self.path=="/prepare":
            raw,n=reader.prepare(q)
            return dict(raw=base64.b64encode(raw).decode(),count=n,roles=reader.roles(raw),summary=reader.import_summary(raw,q))
        if self.path in ("/example","/record"):
            raw,r=recorded(q.get("case")) if self.path=="/record" else history(q.get("case"),q.get("round",1))
            return dict(report=r,view=presentation(raw,r),roles=reader.roles(raw),raw=base64.b64encode(raw).decode())
        if self.path in ("/state","/pause","/continue","/cancel"):
            with s.guard:
                job=s.jobs.get(q.get("job"))
                require(job,"任务不存在，重新导入本机报告可回放")
                if job.state in ("running","paused"):
                    if self.path=="/pause":job.state="paused";job.resume.clear()
                    if self.path=="/continue":job.state="running";job.resume.set()
                    if self.path=="/cancel":job.state="cancelled";job.resume.set()
                return job.data()
        raw=unpack(q["raw"])
        if self.path=="/choices":
            return copies.choices(raw)
        if self.path=="/selection":
            return copies.selection(raw,q.get("key"),q.get("kind"),q.get("page",0),
                                    q.get("wrong",False),q.get("query",""))
        if self.path=="/duplicate":
            data=copies.duplicate(raw,q)
            return dict(raw=base64.b64encode(data).decode(),roles=reader.roles(data),edited=copies.info(copies.Vault(data)))
        if self.path=="/guard":
            require(type(q.get("report")) is str and len(q["report"])<=2097152,"需要当前的核验记录。")
            return metrics_guard.review(raw,json.loads(q["report"]),q.get("claim"))
        if self.path=="/inspect":
            require(isinstance(q.get("report"),str) and len(q["report"])<=2097152,"报告太大，请重新导出。")
            return reader.rows(raw,json.loads(q["report"]),q.get("errors",True),q.get("page",0))
        if self.path=="/verify":
            require(isinstance(q["report"],str) and len(q["report"])<=2097152,"报告过大")
            record = json.loads(q["report"])
            if isinstance(record,dict) and record.get("schema") == "B36-exact-tables":
                raise InputError("这是补表回执。请先导入补表前的原记录，再点“补表或复查回执”，一起选择补交的表和该回执。")
            r=verify_product(raw,record)
            return dict(report=r,view=presentation(raw,r),roles=reader.roles(raw),edited=copies.info(copies.Vault(raw)))
        if self.path=="/supplement":
            files=q["files"]
            require(0<len(files)<=2,"请只补交所缺底表")
            require(isinstance(q.get("report"),str) and len(q["report"])<=2097152,"请提供补表前保存的完整记录。")
            parent = json.loads(q["report"])
            receipt = resume_tables(raw,parent,[(x["name"],unpack(x["data"],MAX_MEMBER)) for x in files])
            view = presentation(raw,parent)
            require(view.get("applicability") == "confirmed" and view.get("located"),
                    "原报告的适用依据仍须确认，请用完整资料重新核对。")
            if "receipt" in q:
                reader.verify_receipt(receipt,q["receipt"])
            return receipt
        goal=q["goal"]
        share=q.get("share") is True
        data=preview(raw,goal,share)
        identity=(data["archive"],goal,share,q.get("notes") is True)
        if self.path=="/preview":
            if identity[-1]:
                with s.guard:
                    now=time.monotonic()
                    s.offers={k:v for k,v in s.offers.items() if v[1]>now}
                    if len(s.offers)>=32:s.offers.pop(next(iter(s.offers)))
                    ticket=secrets.token_urlsafe(32)
                    s.offers[ticket]=(identity,now+300)
                    data["ticket"]=ticket
            data["edited"]=copies.info(copies.Vault(raw))
            return data
        require(self.path=="/begin" and q["mode"] in ("live","local"),"操作无效")
        live=q["mode"]=="live"
        if live:
            with s.guard:
                offer=s.offers.pop(q.get("accept"),None)
            require(offer and offer[1]>time.monotonic() and offer[0]==identity and identity[-1],
                    "授权不匹配、已使用或已过期，请重新预览并确认")
            require(share or data["visible"]["scope"]!="unknown","未能确定用途，请明确验收、发布或内部回归")
        parent=prior_raw=None
        if q.get("parent"):
            prior_raw=unpack(q["old"])
            parent=verify_product(prior_raw,json.loads(q["parent"]))
        with s.guard:
            require(not any(not x.finished for x in s.jobs.values()),"请等待在途任务结束")
            if len(s.jobs)>10:s.jobs.pop(next(iter(s.jobs)))
            job=Job(s.batch,s.guard)
            token=secrets.token_hex(12)
            s.jobs[token]=job
            threading.Thread(target=job.run,args=(raw,goal,live,share,q.get("notes") is True,parent,prior_raw),daemon=True).start()
        return dict(job=token)

def create(batch=None):
    s=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    s.address="127.0.0.1:"+str(s.server_port)
    s.nonce=secrets.token_hex(20)
    s.guard=threading.Lock()
    s.jobs={}
    s.offers={}
    s.batch=batch
    return s

if __name__=="__main__":
    import sys
    with create() as s:
        url="http://"+s.address
        print("BenchTrust Astra 调查台  "+url+"   Ctrl+C 退出",flush=True)
        if "--no-browser" not in sys.argv:webbrowser.open(url)
        try:s.serve_forever()
        except KeyboardInterrupt:pass

