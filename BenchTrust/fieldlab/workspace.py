"""Product entry points. No keys in files. Offline operations need only the standard library."""
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import json,os,sys,time,threading
from .ledger import exclusive,load,save,cost,Pause
from .vault import Vault,require,MAX_MEMBER,MAX_ZIP,number
from .board import Board,replay
from .live import investigate
from benchtrust.project import read_table,InputError
from benchtrust.lineage_index import column_map
from benchtrust.evidence import digest

ROOT=Path(__file__).resolve().parents[2]
EVIDENCE=ROOT/"B32实测"
MUTEX=threading.Lock()
RECORDS={
    "P01": "fcf288337d71123ca401805f86cfbec096bb331c3206f8454e8b5311f1523288",
    "P02": "8f6ed7bad48acc8b31c5377ce19dfb0c2143c8fa41f45b9263cedb3444fbdd77",
    "P03": "42f5a5dbb46b75d79551f5a1abe56e6d0eaaba9edad82b2c11278e2c8581a37c",
    "P04": "3abefb7e0a4bc5e5ab375ee614a8c347cee68d35b04391ed3a67288b769515de",
    "P05": "7ec2c05e44a055d8c6ffc1139cdad82783f866dda72a9295dedd8508d817cf36",
    "X01": "57f15f66af5992a4529ec67f9a17c11805caca731b9e968d249082fb2a5582ed",
    "X02": "5d88a91b62fb239c6ccacfd5fce66362fc5983f897fbb155592eb51f36590ffa",
    "X03": "7bb61939df7c87ec0787581e549c97e0115708c39f5cc44cdb4a747f6473b861",
    "X05": "e53da05be8b8e0fe26be649fabc614b3808da676a24a97df1b18a928399b43e5",
    "X06": "345d4b427cafc4fd5a2d44273a20bde09744111936de0cd6172fefc1f34939eb",
    "X08": "f0f93df24fa9da274316e1a26c406df659e9fcc8922cb39162cfe8fd3a7eb6b1",
    "X13": "82a07042814ae21bbfdb41cb991a7054a242996527651263487b03f30a276bfe",
}

def recorded(case):
    """Verify the immutable model transcript against its own synthetic project."""
    require(isinstance(case,str) and case in RECORDS,"没有该题的 B39 实测记录")
    root=EVIDENCE/("pairs" if case.startswith("P") else "bounded")
    raw=(root/("X"+case[1:]+".zip")).read_bytes()
    r=load(ROOT/"实测回放"/(case+".json"))
    require(r.get("digest")==RECORDS[case] and r.get("arm")=="C","原始记录与题号不匹配")
    return raw,verify_product(raw,r)
def seal(row):
    return dict(**row,digest=digest(row))

def preview(raw,goal,share_goal=False):
    b=Board(raw,goal,share_goal=share_goal)
    return dict(visible=b.initial,archive=b.v.archive,local_names={k:d["path"] for k,d in b.v.docs.items()},
        model="deepseek-flash",endpoint="api.deepseek.com",max_calls=7,documents=3,calculations=3,
        fee_stop=.007,warning="原表和本地路径留在本机。授权后选中的正文会发往模型，同时发送用途代码或已授权的目标原句、匿名目录及工具观测。单题估算达到 0.007 美元后停止后续请求。取消时在途请求仍可能计费。")

def history(case,cycle=1):
    require(isinstance(case,str) and case in ["X%02d"%n for n in range(1,21)]+["P%02d"%n for n in range(1,10)],"无此示例")
    require(type(cycle)==int and 1<=cycle<=3,"轮次无效")
    root=EVIDENCE/("pairs" if case.startswith("P") else "bounded")
    code="X"+case[1:]
    r=load(root/str(cycle)/(code+"-C.json"))
    raw=(root/(code+".zip")).read_bytes()
    require(r["job"]==code+"-C" and r["cycle"]==cycle and
        r["plan"]==digest(load(root/"freeze.json")),"历史记录与工程不一致")
    verify_product(raw,r)
    return raw,r

def verify_product(raw,r):
    require(type(r) is dict and type(r.get("result")) is dict and "digest" in r,
            "这份文件不是完整的核验记录。请选用保存的 JSON 记录。")
    require(r["result"].get("archive")==sha256(raw).hexdigest(),
            "这份报告对应另一份资料。请一起选择生成报告时的原 ZIP 和记录。")
    require(r["result"].get("revision") in (None,"B39","B39.1","B40","B41"),
            "记录来自未支持的版本。请使用生成它的工作台，或用原始资料重新核对。")
    require(r["digest"]==digest({k:v for k,v in r.items() if k!="digest"}),
            "记录内容或校验值有变化。请使用最初导出的完整 JSON。")
    require(replay(raw,r),"记录中的引用、调查步骤或复算结果与原资料不符。请保留原档，再用原始资料核对。")
    cost(r["usage"])
    steps=r["usage"].get("steps",[])
    for event in r["result"]["events"]:
        if event["actor"]=="model":
            n=event["request"]
            require(0<n<=len(steps) and steps[n-1]["known_usd"]==event["request_usd"],"调用与用量不符")
        else:require(event["request"] is None and event["request_usd"] is None,"本地动作不应计为模型请求")
    return r

def presentation(raw,report):
    """Sidecar for an already verified report. Reassess only logged observations."""
    r=report["result"]
    if r.get("revision")=="B41":
        return deepcopy(r["assessment"])
    archived = r.get("revision") in ("B39","B39.1","B40")
    if archived and not r["assessment"].get("deliverable") and (r.get("answer") or {}).get("issue")!="files":
        return deepcopy(r["assessment"])
    b=Board(raw,r["goal"],report["arm"],report["limited"],report["share_goal"],report["share_notes"])
    b.events=r["events"]
    b.answer=deepcopy(r["answer"])
    b.stopped=r["stopped"]
    b.v.measured=deepcopy(r["measured"])
    for event in b.events:
        obs=event["observation"]
        b.v.opened.update(obs.get("notes",{}))
        b.v.absent.update(obs.get("issues",{}))
        b.v.sources.update(event["sources"])
    b.v.bindings=deepcopy(r.get("bindings",{}))
    review=b.result()["assessment"]
    if archived:
        original=deepcopy(r["assessment"])
        if (review.get("applicability")=="confirmed" and
                (review.get("deliverable") or (r.get("answer") or {}).get("issue")=="files")):
            return original
        review.update(legacy=True, historical_match=False, deliverable=False,
                      applicability="withheld", status="legacy_rejected",
                      reason="保留原始记录。按当前规则复查，"+review["reason"])
        return review
    review["legacy"]=True
    review["historical_match"]=review["deliverable"]
    review["deliverable"]=False
    if (b.answer or {}).get("counts",{}).get("n") and not review["historical_match"]:
        review["status"]="legacy_rejected"
        review["reason"]="旧版结论与现有适用凭据不符或依据不足。仅保留原始轨迹，请勿采用该数值。"
    elif review["historical_match"]:
        review["status"]="historical"
    return review

def update_summary(parent,child):
    old,new=(x["result"] for x in (parent,child))
    def sources(result):
        return {k:y["sha256"] for e in result["events"] for k,y in e["sources"].items()}
    a,b=sources(old),sources(new)
    return dict(parent=parent["digest"],child=child["digest"],scope=[old["scope"],new["scope"]],
                changed_sources=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)),
                unchanged=sorted(k for k in a.keys()&b.keys() if a[k]==b[k]),
                before=old.get("assessment",{"status":"legacy"}),after=new.get("assessment",{"status":"legacy"}),basis="仅比较两次实际引用的材料，新调查独立判断。")

def resume_tables(raw,parent,uploads):
    """Supply precisely the missing table bytes. No model, no altered documents."""
    verify_product(raw,parent)
    a=parent["result"]["answer"] or {}
    require(a.get("issue")=="files" and a.get("run"),"本地补表只适用于已确定运行且缺底表的报告")
    check=presentation(raw,parent)
    require(check.get("applicability")=="confirmed" and check.get("located"),
            "原记录尚不足以确认本次用途和采用的测试，请用完整资料重新核对。")
    v=Vault(raw)
    rid=a["run"]
    v.compute([rid])
    checks=v.runs[rid]
    need=set(checks)-v.hashes.keys()
    require(need and len(uploads)==len(need) and len(set(checks))==2,"缺表数量或双指纹无效")
    parts={h:(v.hashes[h],v._zip.read(v.hashes[h])) for h in checks if h in v.hashes}
    for name,data in uploads:
        h=sha256(data).hexdigest()
        require(h in need and 0<len(data)<=MAX_MEMBER and Path(name).suffix.lower() in (".csv",".parquet"),"补件内容与所需指纹不符")
        need.remove(h)
        parts[h]=("added/"+h+Path(name).suffix.lower(),data)
    require(not need,"补件不完整")
    x=column_map(read_table(*parts[checks[0]]),{"label","y_true","truth","target","真实值"})
    y=column_map(read_table(*parts[checks[1]]),{"prediction","y_pred","pred","预测值"})
    require(x and x.keys()==y.keys(),"样本无法一一对应，已停止")
    m=dict(correct=sum(x[k]==y[k] for k in x),n=len(x))
    m.update(number(m))
    return seal(dict(schema="B36-exact-tables",parent=parent["digest"],archive=v.archive,
                 scope=a["scope"],run=rid,cite=a["cite"],bindings=checks,counts=m,requests=0,usd=0))

def batch_limits(batch,spent,calls,seen,archive,goal,share_goal):
    """Check an optional fixed-order batch before opening a network session."""
    import math
    cap=batch["max_usd"]
    count=batch["max_requests"]
    reserve=batch["reserve_usd"]
    if (type(count)!=int or count<1 or not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (reserve,cap))
            or reserve<.01 or spent>=cap-reserve or calls+7>count):
        raise Pause("批次费用或调用余量不足，已停发")
    tasks=batch["tasks"]
    if (share_goal or len(seen)>=len(tasks) or archive in seen or
        seen!=[t["archive"] for t in tasks[:len(seen)]] or
        (archive,goal)!=(tasks[len(seen)]["archive"],tasks[len(seen)]["goal"])):
        raise Pause("批次重复、顺序或授权范围不匹配，已停发")
    return min(spent+.01,cap-reserve)

def run(raw,goal,live=False,share_goal=False,share_notes=False,events=None,account=None,gate=None,batch=None):
    """No automatic fallback. The UI and CLI both call this entry."""
    require(isinstance(goal,str) and goal.strip() and len(goal)<=240,"请提供 1–240 字的目标")
    summary=preview(raw,goal,share_goal)
    if not live:
        return seal(investigate(raw,goal,"A",True,False,False,events))
    require(share_notes is True and live is True and type(share_goal)==bool,"需单独同意发送选中的文书")
    require(share_goal or summary["visible"]["scope"]!="unknown","本机未能确定用途。请先明确发布、验收或回归，未调用模型。")
    from .provider import model_session
    from benchtrust import meter
    if batch is not None:account=Path(batch["account"])
    account=(account or ROOT/"用户本机"/"计费").resolve()
    with MUTEX,exclusive(account):
        total=0
        seen=[]
        calls=0
        if any(not x.with_suffix(".started").exists() for x in account.glob("*.json")):
            raise Pause("计费记录缺失启动凭据，已停发")
        for marker in sorted(account.glob("*.started")):
            receipt=marker.with_suffix(".json")
            if not receipt.exists():raise Pause("存在未结算请求，请先核对本机账本")
            usage=load(receipt)
            total+=cost(usage)
            calls+=usage["requests"]
            seen.append(load(marker)["archive"])
        limit=batch_limits(batch,total,calls,seen,summary["archive"],goal,share_goal) if batch is not None else total+.01
        if gate is not None and not gate():raise Pause("已取消，未启动请求")
        if meter._unpriced:raise Pause("存在待核对用量")
        meter._spent=total
        with model_session():
            os.environ.update(BENCHTRUST_SESSION_USD_LIMIT=str(limit),BENCHTRUST_MAX_TOKENS="360")
            tag=str(time.time_ns())
            if gate is not None and not gate():raise Pause("已取消，未启动请求")
            save(account/(tag+".started"),dict(utc=time.time(),archive=sha256(raw).hexdigest()))
            if gate is None:
                r=investigate(raw,goal,"C",True,share_goal,True,events)
            else:
                from .board import run_model
                from time import perf_counter
                b=Board(raw,goal,"C",True,share_goal,True)
                def relay(e):
                    events(e)
                    if not gate():b.stopped=True
                b.on_event=relay
                run_model(b)
                r=dict(result=b.result(),arm="C",limited=True,share_goal=share_goal,share_notes=True,
                       usage=deepcopy(b.model_stats),elapsed_ms=round((perf_counter()-b.start)*1000,3))
            save(account/(tag+".json"),r["usage"])
            cost(r["usage"])
            return seal(r)

def read_limited(path,cap=MAX_ZIP):
    with path.open("rb") as f:data=f.read(cap+1)
    require(len(data)<=cap,"文件超过上限")
    return data

def main():
    import argparse
    p=argparse.ArgumentParser(description="BenchTrust 调查，默认离线预览")
    p.add_argument("archive",nargs="?",type=Path)
    p.add_argument("--goal",default="核对客户验收的运行与准确率。")
    m=p.add_mutually_exclusive_group()
    m.add_argument("--history")
    m.add_argument("--live",action="store_true")
    m.add_argument("--local",action="store_true")
    m.add_argument("--verify",type=Path)
    m.add_argument("--resume",type=Path)
    p.add_argument("--supplement",action="append",type=Path)
    p.add_argument("--share-goal",action="store_true")
    p.add_argument("--share-notes",action="store_true")
    p.add_argument("--save",type=Path)
    p.add_argument("--round",type=int,default=1)
    a=p.parse_args()
    if a.save:require(not a.save.exists() and a.save.parent.is_dir(),"请选择新的保存文件")
    if a.history:_,r=history(a.history,a.round)
    else:
        require(a.archive,"请提供工程 ZIP")
        data=read_limited(a.archive)
        if a.verify:r=verify_product(data,load(a.verify))
        elif a.resume:
            require(1<=len(a.supplement or [])<=2,"请一并提供缺表")
            r=resume_tables(data,load(a.resume),[(f.name,read_limited(f,MAX_MEMBER)) for f in a.supplement])
        elif a.live or a.local:r=run(data,a.goal,a.live,a.share_goal,a.share_notes)
        else:r=preview(data,a.goal,a.share_goal)
    if a.save:save(a.save,r)
    print(json.dumps(r,ensure_ascii=False,indent=1))

if __name__=="__main__":
    try:main()
    except (InputError,Pause) as e:sys.exit(str(e))
    except Exception as e:sys.exit("无法完成操作，请核对文件和运行环境。"+type(e).__name__)

