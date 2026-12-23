"""Durable request accounting. Resume by frozen identity, never by filename prefix."""
from contextlib import contextmanager
from pathlib import Path
import hashlib, json, math, os, re, time
from benchtrust.evidence import digest

class Pause(RuntimeError):
    pass

def load(path):
    return json.loads(Path(path).read_text("utf-8-sig"))

def save(path,obj):
    path=Path(path)
    with path.open("x",encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,sort_keys=True,indent=1)
        f.flush()
        os.fsync(f.fileno())

def jobkeys(plan):
    labels=list(plan["inputs"])
    arms=list(plan["modes"])
    if (not labels or not arms or len(set(arms))!=len(arms) or
            any(not re.fullmatch(r"[A-Za-z0-9_]{1,64}",str(x)) for x in labels+arms)):
        raise Pause("无效冻结标识。")
    return [k+"-"+a for k in labels for a in arms]

def cost(u):
    count=u.get("requests")
    if type(count)!=int or count<0 or len(u.get("steps",[]))!=count:
        raise Pause("调用计数不完整")
    if count==0:
        if u.get("known_usd",0) or u.get("unknown_requests",0) or u.get("failure"):
            raise Pause("零请求记录异常")
        return 0.
    if u.get("unknown_requests",0) or not u.get("usage_complete") or u.get("failure"):
        raise Pause("调用异常、超时或用量待核对")
    total=0.
    for step in u["steps"]:
        v=step.get("known_usd")
        if step.get("failed") or not isinstance(v,(int,float)) or v<0 or not math.isfinite(v):
            raise Pause("单笔费用缺失")
        h,m,o=(step.get(k) for k in ("cache_hit","cache_miss","completion_tokens"))
        if any(type(n)!=int or n<0 for n in (h,m,o)) or h+m!=step.get("prompt_tokens"):
            raise Pause("令牌计数不符")
        rates=u.get("limits",{}).get("rates")
        if rates!=[.006,.30,1.20] or abs(v-(h*.006+m*.30+o*1.20)/1e6)>1e-10:
            raise Pause("费率或逐笔费用不一致")
        total+=v
    if abs(u.get("known_usd",-1)-total)>1e-9 or abs(u.get("estimated_usd",-1)-total)>1e-9:
        raise Pause("费用合计不一致")
    return round(total,12)

def recover(folder,plan,cycle):
    if not 1<=cycle<=plan["rounds"]:
        raise Pause("未知轮次")
    where=Path(folder)/str(cycle)
    completed={}
    pending=[]
    allowed=set(jobkeys(plan))
    if where.exists():
        for path in where.iterdir():
            if (path.suffix==".started" or path.suffix==".json" and path.name!="metrics.json") and path.stem not in allowed:
                pending.append(path.name+" 未登记")
    for key in sorted(allowed):
        path=where/(key+".json")
        marker=where/(key+".started")
        if not path.exists():
            if marker.exists():
                pending.append(key+" 已开始无结果")
            continue
        try:
            r=load(path)
            if not marker.is_file() or r.get("arm")!=key.rsplit("-",1)[1]:
                raise Pause("缺启动凭据或组别错误")
            if r.get("digest")!=digest({k:v for k,v in r.items() if k!="digest"}):
                raise Pause("记录校验失败")
            if plan.get("schema")=="development":
                m=load(marker)
                if m.get("job")!=key or m.get("plan")!=digest(plan) or r.get("job")!=key:
                    raise Pause("启动身份不符")
            raw=r.get("raw",r)
            if raw is not r and raw.get("digest")!=digest({k:v for k,v in raw.items() if k!="digest"}):
                raise Pause("原始记录校验失败")
            if r.get("job") is not None and (r["job"]!=key or r["cycle"]!=cycle or r["plan"]!=digest(plan)):
                raise Pause("运行身份不符")
            if raw.get("result",{}).get("archive")!=plan["inputs"][key.rsplit("-",1)[0]]["sha256"]:
                raise Pause("工程不匹配")
            completed[key]=cost(raw["usage"])
        except (ValueError,TypeError,KeyError,OSError,Pause) as e:
            pending.append(key+" "+(str(e) if isinstance(e,Pause) else "结果不完整"))
    if pending:
        raise Pause("停发，先核对 "+", ".join(pending))
    return completed

@contextmanager
def exclusive(root):
    root.mkdir(parents=True,exist_ok=True)
    with (root/".account.lock").open("a+b") as f:
        f.seek(0)
        if os.name=="nt":
            import msvcrt
            try:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                raise Pause("已有计费会话运行。") from None
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            yield
        finally:
            f.seek(0)
            if os.name=="nt":
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(f,fcntl.LOCK_UN)

def balance(root):
    amounts={}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        path=folder/"freeze.json"
        if not path.is_file():
            if any(folder.glob("*/*.started")):
                raise Pause("存在无冻结清单的已启动任务。")
            continue
        plan=load(path)
        for marker in folder.glob("*/*.started"):
            if marker.parent.name not in {str(i) for i in range(1,plan["rounds"]+1)}:
                raise Pause("发现未登记轮次")
        for cycle in range(1,plan["rounds"]+1):
            items=recover(folder,plan,cycle)
            amounts[folder.name+"/"+str(cycle)]=round(sum(items.values()),12)
    return round(sum(amounts.values()),12),amounts

def restore_meter(meter,completed):
    # Repeated restoration in the same process is idempotent.
    if meter._unpriced:
        raise Pause("本进程存在待核对用量。")
    meter._spent=round(sum(completed.values()),12)

def resume_b31(folder,cycle,expected,live=False):
    """Drop-in safe round worker for a B31 frozen manifest. Never edits the old runner."""
    from verification import b31_trial as old
    from benchtrust import meter
    from b31_workflow import send,verify
    from b29_sources import normalize
    from benchtrust.project import Project
    from api_agent_cli import model_session
    from contextlib import nullcontext
    folder=Path(folder).resolve()
    plan=load(folder/"freeze.json")
    if hashlib.sha256((folder/"freeze.json").read_bytes()).hexdigest()!=expected or old.source_hashes()!=plan["source"]:
        raise Pause("冻结清单不匹配")
    if hashlib.sha256((folder/"gold.json").read_bytes()).hexdigest()!=plan["gold"]:
        raise Pause("判据不一致")
    with exclusive(folder):
        for i in range(1,plan["rounds"]+1):
            done=recover(folder,plan,i)
            for key in done:
                k,arm=key.rsplit("-",1)
                x=plan["inputs"][k]
                raw=(folder/(k+".zip")).read_bytes()
                r=load(folder/str(i)/(key+".json"))
                if hashlib.sha256(raw).hexdigest()!=x["sha256"] or not verify(normalize(Project(raw)),x["goal"],r):
                    raise Pause("旧记录无法复验 "+key)
        done=recover(folder,plan,cycle)
        out=folder/str(cycle)
        if not live or len(done)==len(jobkeys(plan)):
            return dict(completed=len(done),usd=round(sum(done.values()),12))
        out.mkdir(exist_ok=True)
        restore_meter(meter,done)
        with model_session():
            os.environ.update(BENCHTRUST_SESSION_USD_LIMIT=str(plan["stop_before"]),BENCHTRUST_MAX_TOKENS="400")
            for n,(k,x) in enumerate(plan["inputs"].items()):
                data=(folder/(k+".zip")).read_bytes()
                if hashlib.sha256(data).hexdigest()!=x["sha256"]:
                    raise Pause("工程变动")
                mode=plan["modes"]
                offset=(cycle+n)%len(mode)
                for arm in mode[offset:]+mode[:offset]:
                    key=k+"-"+arm
                    if key in done:
                        continue
                    if meter._unpriced or meter._spent>=plan["stop_before"]:
                        raise Pause("用量不确定或达到本轮限额")
                    save(out/(key+".started"),dict(utc=time.time()))
                    p=normalize(Project(data))
                    r=send(p,x["goal"],arm,True,True)
                    save(out/(key+".json"),r)
                    cost(r["raw"]["usage"])
                    if not verify(p,x["goal"],r):
                        raise Pause("新记录复验失败")
        done=recover(folder,plan,cycle)
        if not (out/"metrics.json").exists():
            metrics={}
            gold=load(folder/"gold.json")
            for key in done:
                k,_=key.rsplit("-",1)
                p=normalize(Project((folder/(k+".zip")).read_bytes()))
                metrics[key]=old.grade(p,load(out/(key+".json")),gold[k])
            save(out/"metrics.json",metrics)
        return dict(completed=len(done),usd=round(sum(done.values()),12))
if __name__=="__main__":
    import argparse
    c=argparse.ArgumentParser(description="B31 冻结轮次按清单核账。默认离线。")
    c.add_argument("folder",type=Path)
    c.add_argument("--round",type=int,required=True)
    c.add_argument("--freeze-sha256",required=True)
    c.add_argument("--live",action="store_true",help="仅经另行授权后，重新核对该轮并补做未启动项。")
    args=c.parse_args()
    print(resume_b31(args.folder,args.round,args.freeze_sha256,live=args.live))

