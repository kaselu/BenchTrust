"""Revisioned investigation for signed source and scoring instructions."""
import asyncio
import json
import re
from pathlib import PurePosixPath
from . import checks,signed_check
from .signed_terms import evidence_lines
from .evidence import digest
from .claims import ROLES,choose,columns,tag
from .project import InputError

QUESTIONS={"receipt":"请补交能唯一确定留用版本的终审签收凭单。",
           "scope":"请补交该栏目唯一有效的计分签单。",
           "appendix":"请只补交附页正式权重签单。"}
PROMPT="""Call exactly one named tool per turn using the latest revision. Never send op or arg.
Read indexed documents and verify before deciding. For verify send ONLY {"revision":N}.
Scores and groups are OUTPUTS. Never supply groups, fields, ids or weights to verify.
Use measure for weights [a,b] in station order. @0 and @1 are G.order in G.counts order. H handles are values only, never refs.
合并/每对 means weight by counts. Use all observation keys as refs. In column order,
return run handles for history or measured weight pairs for comparison, null for pending.
Ask only for missing evidence. Never authorize. On rejection use the new revision."""

DESCRIPTIONS={
    "read":"Read one to three unread document handles.",
    "verify":"Compute scores or groups locally. Only revision is permitted.",
    "measure":"Calculate the change for a supported pair of integer station weights.",
    "ask":"Deliver verified columns and ask one question about missing evidence.",
    "finish":"Deliver column values with supporting references. Never authorize.",
}


def action_schema(action,history):
    pair=dict(type="array",items=dict(type="integer",minimum=0,maximum=1000000),minItems=2,maxItems=2)
    item=dict(type="string",pattern="^H[0-9]+$") if history else pair
    result=dict(values=dict(type="array",items=dict(anyOf=[item,{"type":"null"}]),minItems=1,maxItems=3),
                refs=dict(type="array",items=dict(type="string"),uniqueItems=True,minItems=1))
    fields={"verify":{}, "read":dict(ids=dict(type="array",items=dict(type="string",pattern="^D[0-9]+$"),
                                             minItems=1,maxItems=3,uniqueItems=True)),
            "measure":dict(weights=pair), "finish":result,
            "ask":dict(result,question=dict(type="string",enum=list(QUESTIONS)))}
    props=dict(revision=dict(type="integer",minimum=0),**fields[action])
    return dict(type="object",properties=props,required=list(props),additionalProperties=False)


def role(path):
    stem=PurePosixPath(path).stem
    if re.search("废止|草稿|作废|备忘|讨论|留言",stem):
        return None
    for canonical,pattern in (("移交索引","移交索引|导出登记|交接索引"),
                              ("签收簿","签收簿|签收记录|终审凭单"),
                              ("交接说明","交接说明|迁移说明"),
                              ("计分签单","计分签单|权重签单|计分签收单")):
        if re.search(pattern,stem):
            return canonical


def index(s):
    roles=ROLES.get(s.kind,())
    paths=[p for p in s.docs if role(p) in roles]
    return {f"D{i}":p for i,p in enumerate(paths,1)} if roles and any(
        role(p)==roles[1] for p in paths) else {}


def proposal_from_json(arg):
    """Keep only protocol fields. Do not log arbitrary model text."""
    if not isinstance(arg,str) or len(arg)>2048:
        return {}
    try:
        data=json.loads(arg)
    except (ValueError,RecursionError):
        return {}
    if isinstance(data,dict) and data.get("op")=="verify" and set(data)-{"op","revision"}:
        # Keep only known field names, never free-form model text or values.
        extras=sorted({k if k in ("weights","groups","fields","ids","refs","values","question","arg","op_field")
                       else "other" for k in set(data)-{"op","revision"}})
        rev=data.get("revision")
        return dict(op="verify",revision=rev if type(rev)==int and 0<=rev<=1000000 else None,
                    rejected_fields=extras)
    if not isinstance(data,dict) or set(data)-{"op","revision","weights","refs","ids","values","question"}:
        return {}
    def safe_value(v,depth=0):
        if isinstance(v,list):
            return depth<2 and len(v)<=24 and all(safe_value(x,depth+1) for x in v)
        return (v is None or type(v)==int and 0<=v<=1000000 or
                isinstance(v,str) and re.fullmatch(
                    r"read|verify|measure|ask|finish|receipt|scope|appendix|[DHFUGM][0-9_]{0,16}",v))
    return data if all(safe_value(v) for v in data.values()) else {}


class Loop:
    descriptions=DESCRIPTIONS
    def tool_schema(self,action):
        return action_schema(action,self.s.kind=="history")

    prompt=PROMPT

    def __init__(self,s):
        self.version=3
        self.s=s
        self.paths=index(s)
        self.events=s.events
        self.model_stats=s.model_stats
        self.invalid=0
        self.finished=False
        self.decisions=[]
        self.agent_status="not_requested"
        self.state=dict(task=s.kind,goal=s.goal,index={k:role(p) for k,p in self.paths.items()},
                        observations={},target=s.params["declared"].get("f1"),remaining=7)
        self.obs=self.state["observations"]
        self.handles={rid:f"H{i}" for i,(rid,_,_) in enumerate(s.runs.values(),1)}
        self.delivery=None
        self.reply=s.project.code("用户补答.txt").strip() if s.user_reply else None
        if len(set(self.state["index"].values()))!=len(self.paths):
            raise InputError("存在多份同名签单或索引，请确认有效版本。")

    def paused(self):
        if not self.finished and self.s.progress and self.s.progress(self.s):
            self.s.paused=True
        return self.s.paused

    def choices(self):
        return not self.paused() and not self.finished and self.invalid<2 and self.state["remaining"]>0

    def safe(self):
        # Only controlled vocabulary, opaque handles and computed numbers leave the device.
        obs={}
        for k,v in self.obs.items():
            if k=="F":
                obs[k]={self.handles[r]:score for r,score in v.items()}
            elif k=="G":
                obs[k]=dict(counts=v["counts"],order=["@0","@1"])
            elif k in self.paths:
                obs[k]="read_locally"
            elif k.startswith("M"):
                obs[k]=v
        terms=evidence_lines(self)
        error=self.decisions[-1]['error'] if self.decisions else None
        unread=[k for k in self.paths if k not in obs]
        available=[]
        if unread:
            available.append('read')
        if not ('F' in obs or 'G' in obs):
            available.append('verify')
        if not available:
            available=['ask','finish']+(['measure'] if 'G' in obs else [])
        if self.finished or self.invalid>=2 or self.state['remaining']<=0:
            available=[]
        fields={'candidate_as_ref':'refs','invalid_refs':'refs','stale_revision':'revision',
                'invalid_question':'question','duplicate_read':'ids','unsupported_by_evidence':'values',
                'missing_measurement':'values','missing_verification':'verify','missing_terms':'ids',
                'duplicate_verify':'verify','unexpected_verify_fields':'verify'}
        feedback=dict(available=available,unread=unread,refs=list(self.obs),
                      measured=[k for k in obs if k.startswith('M')],revision=len(self.decisions))
        if error:
            feedback['field']=fields.get(error,'weights' if 'weight' in error or error in
                                          ('duplicate_measurement','condition_unmet') else 'action')
            feedback['rejected_fields']=self.decisions[-1]['proposed'].get('rejected_fields',[])
        return dict(revision=len(self.decisions),task=self.s.kind,columns=columns(self.state),
                    index=self.state["index"],observations=obs,terms=terms,target=self.state["target"],
                    remaining=self.state["remaining"],raw_documents="local_only",
                    rejection=error,feedback=feedback)

    def step(self,action,arg):
        if action in DESCRIPTIONS and isinstance(arg,dict):
            params=dict(arg)
            if "op" in params:
                params["op_field"]=params.pop("op")
            proposal=proposal_from_json(json.dumps(dict(params,op=action),separators=(",",":")))
        elif action=="submit":
            proposal=proposal_from_json(arg)
        else:
            proposal={}
        if "values" in proposal and isinstance(proposal["values"],list):
            reverse={h:r for r,h in self.handles.items()}
            proposal["values"]=[reverse.get(x,x) if isinstance(x,str) else x for x in proposal["values"]]
        if not self.choices():
            return dict(accepted=False,**self.safe())
        self.accept(proposal,"openjiuwen.ReActAgent")
        state=self.safe()
        if state["rejection"]=="unexpected_verify_fields":
            state["retry"]=dict(tool="verify",arguments=dict(revision=state["revision"]))
        return dict(accepted=not state["rejection"],**state)

    def accept(self,p,actor):
        revision=len(self.decisions)
        a={k:v for k,v in p.items() if k!="revision"}
        op=a.get("op")
        ids=a.get("ids")
        error=None
        if not p:
            error="malformed_action"
        elif type(p.get("revision"))!=int or p["revision"]!=revision:
            error="stale_revision"
        elif op=="verify" and "rejected_fields" in a:
            error="unexpected_verify_fields"
        elif op=="read" and set(a)=={"op","ids"} and isinstance(ids,list) and 1<=len(ids)<=3 and all(isinstance(k,str) and k in self.paths for k in ids):
            if len(set(ids))!=len(ids) or any(k in self.obs for k in ids):
                error="duplicate_read"
        elif a=={"op":"verify"}:
            if "G" in self.obs or "F" in self.obs:
                error="duplicate_verify"
        else:
            error=signed_check.validate(self,a)
        decision=dict(revision=revision,proposed=p,proposed_by=actor,verified_by="local",
                      error=error,verified=None,overridden_by=None,delivered=None)
        if self.version>=3:
            decision['proposal_digest']=digest([revision,actor,p])
            if not error and op in ('ask','finish'):
                decision['delivered_by']=actor
        self.decisions.append(decision)
        if op not in ("finish","ask") or error:
            self.state["remaining"]-=1
        if error:
            self.invalid+=1
            return
        self.invalid=0
        decision["verified"]=a
        n=len(self.s.facts)
        if op=="read":
            for key in ids:
                path=self.paths[key]
                lines=self.s.project.code(path).splitlines()
                if len(lines)>200 or sum(map(len,lines))>16000:
                    raise InputError("签收材料过长，请提供相关签单。")
                self.obs[key]=lines
                for i,line in enumerate(lines,1):
                    if line.strip():
                        self.s.fact(path,i,"handover",document=key)
        elif op=="verify":
            self.obs.update(checks.verify(self.s))
        elif op=="measure":
            w=a["weights"]
            if w==[1,1]:
                self.state['exact_trial']=checks.exact_delta(self.s.comparison,w)
            self.obs[tag(w)]=checks.measure(self.s.comparison,w)
            self.s.fact(self.s.comparison.data["manifest"],1,"measure",**self.obs[tag(w)])
        else:
            self.finished=True
            self.delivery=a
            decision["delivered"]=a
        self.events.append(dict(actor=actor,tool=op,arg=json.dumps(a,ensure_ascii=False),
                                evidence=[f["ref"] for f in self.s.facts[n:]]))

    def run(self,engine,replay=None,resuming=False):
        if replay is not None:
            for row in replay:
                if not isinstance(row,dict) or not isinstance(row.get("proposed"),dict):
                    raise ValueError("提案记录格式错误")
                if self.finished:
                    raise ValueError("交付后存在多余动作")
                if row["proposed_by"] not in ("local","workflow_fallback","openjiuwen.ReActAgent","budget"):
                    raise ValueError("无法核实提案人")
                if row["proposed_by"]=="budget":
                    self.exhausted()
                    continue
                if row['proposed_by']=='openjiuwen.ReActAgent' and (self.invalid>=2 or self.state['remaining']<=0):
                    raise ValueError('模型调用已停止')
                if self.state['remaining']<=0 and (row['proposed'].get('op') not in ('finish','ask') or row.get('error')):
                    raise ValueError('超出取证预算')
                self.accept(row["proposed"],row["proposed_by"])
                self.apply_reply()
            if not self.finished and not (resuming or self.s.paused):
                raise ValueError("缺失交付记录")
            self.attribute_corrections()
            if digest(self.decisions)!=digest(replay):
                raise ValueError("恢复记录未通过复核")
            if resuming and self.version==2:
                # Migrate only a fully revalidated prefix, never an old conclusion.
                self.version=3
                for d in self.decisions:
                    d['proposal_digest']=digest([d['revision'],d['proposed_by'],d['proposed']])
        if replay is None or resuming:
            if engine=="react" and self.choices():
                from .jiuwen import SDK_LOCK,react_review
                with SDK_LOCK:
                    asyncio.run(react_review(self,planner=True))
            while not self.finished and not self.paused():
                actor="workflow_fallback" if engine=="react" else "local"
                if actor=="workflow_fallback":
                    self.agent_status="local_takeover"
                plan=choose(self.state)
                if self.state['remaining']<=0 and (plan['op'] not in ('finish','ask') or signed_check.validate(self,dict(plan))):
                    self.exhausted()
                    break
                self.accept(dict(plan,revision=len(self.decisions)),actor)
                self.apply_reply()
        self.attribute_corrections()
        self.s.finished=self.finished
        self.s.agent_status=self.agent_status
        self.s.invalid=sum(bool(d["error"]) for d in self.decisions)

    def attribute_corrections(self):
        following=None
        for row in reversed(self.decisions):
            if row["error"]:
                row["overridden_by"]=following
            else:
                following=row["proposed_by"]

    def exhausted(self):
        if self.state["remaining"]>0:
            raise ValueError("预算仍有余量")
        values,_,_=signed_check.requirements(self)
        self.finished=True
        self.delivery=dict(op="finish",values=values,refs=list(self.obs))
        self.decisions.append(dict(revision=len(self.decisions),proposed={},proposed_by="budget",
                                   verified_by="local",error=None,verified=self.delivery,
                                   overridden_by=None,delivered=self.delivery))
        if self.version>=3:
            self.decisions[-1]["delivered_by"]="budget"
        self.s.gaps.append("取证预算已用尽，仅交付已核项目。")

    def apply_reply(self):
        if self.finished and self.delivery["op"]=="ask" and self.reply is not None and "U" not in self.obs:
            self.state["reply_columns"]=[col for col,value in zip(columns(self.state),self.delivery["values"])
                                         if value is None]
            self.obs["U"]=self.reply
            self.s.fact("用户补答.txt",1,"user_statement")
            self.finished=False

    def render(self,result):
        if self.s.paused:
            result.update(loop_version=self.version,decisions=self.decisions,limit=7,resolved=False)
            return
        a=self.delivery
        if self.decisions[-1]['proposed_by']=='budget':
            if a['values']!=signed_check.requirements(self)[0]:
                raise ValueError('预算交付未通过核验')
        elif signed_check.validate(self,dict(a)):
            raise ValueError('分项交付未通过核验')
        if self.version>=3:
            actors=[d['proposed_by'] for d in self.decisions]
            outcome=('failed' if actors[-1]=='budget' else 'local_takeover' if 'workflow_fallback' in actors
                     else 'offline_reply' if 'U' in self.obs else 'offline' if 'openjiuwen.ReActAgent' not in actors
                     else 'self_corrected' if any(d['error'] for d in self.decisions) else 'first_pass')
            result.update(outcome=outcome,delivered_by=actors[-1])
        q=a.get("question")
        items=[]
        for col,v in zip(columns(self.state),a["values"]):
            metric=self.obs[tag(v)] if isinstance(v,list) else None
            text=(f"共同样本准确率变化 {metric['delta_pp']:+.6g} 个百分点，权重 {v[0]}∶{v[1]}" if metric
                  else f"候选 {v}，未授权引用" if v else "待补" if q else "未决，已停止追问")
            items.append(dict(column=col,value=v,metric=metric,text=col+" · "+text,allowed=False,
                              status="已核" if metric else "候选" if v else "待补" if q else "未决",refs=a["refs"]))
        if self.reply is not None:
            for d in self.decisions:
                initial=d["delivered"]
                if initial and initial["op"]=="ask":
                    for item,old in zip(items,initial["values"]):
                        if old is not None:
                            if item["value"]!=old:
                                raise InputError("补答不可改变已核栏目。")
                            item["refs"]=initial["refs"]
        if self.version>=3:
            for item in items:
                item["refs"]=signed_check.claim_refs(self,item["column"],item["value"])
        text="；".join(x["text"] for x in items)
        if self.s.comparison:
            changes=[]
            for path in self.s.docs:
                if not path.lower().endswith(".md") or path in self.paths.values():
                    continue
                for n,line in enumerate(self.s.project.code(path).splitlines(),1):
                    if "准确率" not in line or len(line)>400:
                        continue
                    matched=[i for i in items if i["column"] in line]
                    if len(matched)==1 and matched[0]["metric"] and len(changes)<12:
                        changes.append(dict(path=path,line=n,original=line,
                                            suggested=matched[0]["text"],refs=matched[0]["refs"]))
            result["revision_preview"]=changes
            result["comparison"].update(text=text,pending=q,complete=all(x["value"] for x in items))
        result["plan"]["outputs"]=columns(self.state)
        result["plan"]["metric"]="accuracy" if self.s.comparison else "f1"
        result.update(claims=items,decisions=self.decisions,pending=q,resolved=all(x["value"] for x in items),
                      next_step=QUESTIONS.get(q),scope=text+"。原始材料仅在本地核验，分项结果不授予引用权。",
                      observations={k:v for k,v in self.obs.items() if k not in self.paths and k!="U"},
                      loop_version=self.version,limit=7)

