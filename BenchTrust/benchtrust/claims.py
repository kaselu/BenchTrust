"""Pure, evidence-driven policy. No file or network access."""
import re
from math import gcd
from fractions import Fraction

ROLES={"history":("移交索引","签收簿"),"comparison":("交接说明","计分签单")}


def columns(s):
    history=s["task"]=="history"
    names=re.findall("正文|增刊" if history else "周报|年报|附页",s["goal"])
    return list(dict.fromkeys(names)) or ["正文" if history else "周报"]


def document(s,role):
    return "\n".join(line for k,v in s["index"].items() if v==role
                     for line in s["observations"].get(k,[]))


def bindings(text):
    pairs=re.findall(r"([\w-]+)(?:取自|来自|源于)\s*(R\d+)",text)
    pairs.extend((label,rid) for rid,label in re.findall(r'(R\d+)\s*(?:的成果贴标|对应)[“"]([^”"]+)',text))
    return {k:v for k,v in pairs if len({r for a,r in pairs if a==k})==1}


def scoped(text,col,pattern):
    # Unlabelled continuations belong to the preceding column. Keep shared preambles.
    chunks=re.split('(?='+pattern+')',re.sub(r'\s+','',text))
    return chunks[0]+''.join(t for t in chunks[1:] if t.startswith(col))


def receipt(s,col):
    obs=s["observations"]
    names=bindings(document(s,"移交索引"))
    note=document(s,"签收簿")
    reply=obs.get("U","") if col in s.get("reply_columns",[col]) else ""
    if col in reply and re.search("终审|签收",reply) and not re.search("不|未|无法|拒",reply):
        note=reply
    note=scoped(note,col,'正文|增刊')
    if re.search(r'(?:原件|原签收(?:结果)?|签收凭单|签单|签收结果|终审凭单)(?:现|已|被)*(?:取消|撤回|作废|废止)',note):
        return None
    target=s.get("target",1)
    if not names or re.search("同级|待签|未签|未注明|尚未",note):
        return None
    if target is None:
        return None
    if "首选包" in note and "备选包" in note and "复算" in note:
        primary=names.get("首选包")
        if primary not in obs["F"]:
            return None
        rid=primary if obs["F"][primary]==target else names.get("备选包")
    else:
        labels=sorted(names,key=len,reverse=True)
        hits=re.findall("|".join(map(re.escape,labels)),note)
        if "换" in note:
            if len(set(hits))!=2 or len(hits)!=2 or col not in note:
                return None
            first,second=map(re.escape,hits)
            if not re.search(r'(?:起初签收|送达的是)[“"]?'+first+r'.*?(?:改为|申请以)[“"]?'+second,note):
                return None
            status=note[note.rfind(hits[1])+len(hits[1]):]
            if re.search(r'并非|不是|未曾|未予|没有|不再|未维持|未沿用|未完成',status):
                return None
            old=bool(re.search(r'(?:换件单|换件申请|申请最终)(?:已|被)*(?:撤回|取消|驳回|未获批准|未生效)|维持原判|沿用原件|原签收结果继续有效',status))
            new=bool(re.search(r'(?:换件单|换件申请|申请最终)(?:已)?(?:生效|获准)|(?<!未)完成换发',status))
            if old==new:
                return None
            rid=names[hits[int(new)]]
        else:
            chosen={names[x] for clause in re.split("[，。；\n]",note)
                    if col in clause and re.search("留|收|采用",clause) and not re.search("不收|撤|拒",clause)
                    for x in labels if x in clause}
            rid=next(iter(chosen)) if len(chosen)==1 else None
    return rid if obs["F"].get(rid)==target else None


def candidate(s,col):
    return receipt(s,col)


def ratio(pair):
    a,b=pair
    if not all(type(x)==int and x>=0 for x in pair) or not a+b:
        raise ValueError("invalid_weight")
    d=gcd(a,b)
    return [a//d,b//d]


def tag(w):
    return "M%d_%d"%tuple(ratio(w))


CONDITION=r'(下降|降幅|上升|升幅)(?:严格)?(不超过|不低于|超过|低于|至少|至多|大于|小于|达到)(\d{1,6}(?:\.\d{1,12})?)个百分点'
CONFLICT=r'同级|相互排斥|效力相同|未注明'
VOID=r'(?<![未不])(?:废止|作废|撤回|取消)|未生效|未签|待签|拟给|建议'


def scoring_text(s,col):
    note=re.sub(r'\s+','',document(s,'计分签单'))
    note=re.sub(r'下(?:一)?期[^。；]*?(?=本期|[。；]|$)','',note)
    reply=s['observations'].get('U','') if col in s.get('reply_columns',[col]) else ''
    part=scoped(note,col,'周报|附页|年报')
    if col in reply and re.search('已补|已签|终签',reply) and not re.search('拒|无法|未签',reply):
        if '采纳原拟' in reply:
            part=part.replace(col+'待签',col).replace('拟给','给').replace('建议','')
        else:
            part=scoped(reply,col,'周报|附页|年报')
    return part,note


def fixed_weights(part,note,groups):
    x,y=map(re.escape,groups['order'])
    unit=r'(\d{1,6}|[零一二三四五六七八九十])'
    def number(n):
        return int(n) if n.isdigit() else '零一二三四五六七八九十'.index(n)
    choices=[]
    if re.search('各取一半|各为一半|各占一半|各半|平分|各占百分之五十',part):
        choices.append([1,1])
    if re.search('每对|全部共同样本|合并所有配对|每个共同样本',part):
        choices.append(groups['counts'])
    for i,(a,b) in enumerate(((x,y),(y,x))):
        if re.search(a+'站独立计分|只采纳'+a+'站',part):
            choices.append([1-i,i])
        for n in re.findall(a+r'(?:站)?的?(?:份额|票数|权重)[是为]'+b+r'(?:站)?的?'+unit+'倍',part):
            choices.append([1,number(n)] if i else [number(n),1])
        swapped='对调' in part
        for pair in re.findall(a+'、?'+b+r'(?:两站按|的票数分别是)(\d{1,6})[、比](\d{1,6})',note if swapped else part):
            weights=list(map(int,pair))
            choices.append(weights[::-1] if bool(i)!=swapped else weights)
    for suffix in ('[份票]','[%％]'):
        hits=[re.findall(n+'(?:站)?(?:占)?'+unit+suffix,part) for n in (x,y)]
        if any(hits):
            if any(len(h)!=1 for h in hits):
                return None
            pair=[number(h[0]) for h in hits]
            if '%' in suffix and sum(pair)!=100:
                return None
            choices.append(pair)
    if not choices or not all(any(w) for w in choices):
        return None
    unique={tuple(ratio(w)) for w in choices}
    return list(unique.pop()) if len(unique)==1 else None


def scoring_rule(s,col):
    """Return required measurements in order and whether the branch is determined."""
    obs=s['observations']
    part,note=scoring_text(s,col)
    if not part or re.search(CONFLICT+'|'+VOID,part) or re.search('并非|不是|不按|不再|禁止|不得|尚未|没有|不采用',part):
        return [],False
    if not re.search('若|如果|试算|降幅|升幅|下降|上升|超过|低于|切换|才改|条件|否则|仅当',part):
        pair=fixed_weights(part,note,obs['G'])
        return ([pair],True) if pair else ([],False)
    matches=list(re.finditer(CONDITION,part))
    if len(matches)!=1:
        return [],False
    match=matches[0]
    before,after=part[:match.start()],part[match.end():]
    if (not re.search('各取一半|各占一半|各半|各占百分之五十',before)
            or re.search('不$|未$|并非$|不是$|除非|只要不',before)
            or not re.fullmatch(r'[，,]?(?:正式口径)?(?:切换为|才改用|改用|改为)(?:汇总)?(?:全部共同样本|每个共同样本)(?:一票|的结果)?(?:[；，。](?:否则|其余情形)沿用试算)?[。.]?',after)):
        return [],False
    trial=obs.get('M1_1')
    if trial is None:
        return [[1,1]],False
    direction,op,n=match.groups()
    delta=s.get('exact_trial',Fraction(str(trial['delta_pp'])))
    amount=-delta if direction in ('下降','降幅') else delta
    limit=Fraction(n)
    switch=amount>0 and {'超过':amount>limit,'大于':amount>limit,'不超过':amount<=limit,
        '至多':amount<=limit,'不低于':amount>=limit,'至少':amount>=limit,'达到':amount>=limit,
        '低于':amount<limit,'小于':amount<limit}[op]
    weights=ratio(obs['G']['counts'])
    return ([[1,1],weights] if switch and weights!=[1,1] else [[1,1]]),True


def weighting(s,col):
    steps,_=scoring_rule(s,col)
    return steps[-1] if steps else None


def choose(state):
    obs=state["observations"]
    ids=[k for k,v in state["index"].items() if v in ROLES[state["task"]] and k not in obs]
    if ids:
        return dict(op="read",ids=ids[:3])
    history=state["task"]=="history"
    if ("F" if history else "G") not in obs:
        return dict(op="verify")
    if not all(role in state["index"].values() for role in ROLES[state["task"]]):
        return dict(op="finish",values=[None]*len(columns(state)),refs=list(obs))
    if not document(state,ROLES[state["task"]][0]).strip():
        return dict(op="finish",values=[None]*len(columns(state)),refs=list(obs))
    vals=[]
    question=None
    for col in columns(state):
        value=candidate(state,col) if history else weighting(state,col)
        if not history and value:
            if not any(value):
                return dict(op="finish",values=[None]*len(columns(state)),refs=list(obs))
            value=ratio(value)
            if tag(value) not in obs:
                return dict(op="measure",weights=value)
        vals.append(value)
        if value is None and not question:
            question="receipt" if history else "appendix" if col=="附页" else "scope"
    result=dict(op="finish",values=vals,refs=list(obs))
    if question and "U" not in obs:
        result.update(op="ask",question=question)
    return result
