"""Bounded, allow-listed evidence for the five investigation tools."""
import re
from .claims import bindings,document,columns


WORDS=re.compile(
    r'@[01]|H\d+|周报|年报|附页|正文|增刊|本期|下期|下一期|先|若|其余情形|沿用试算|试算|正式口径|切换为|才改用|'
    r'不超过|不低于|严格超过|超过|低于|至少|至多|大于|小于|达到|下降|降幅|上升|升幅|'
    r'各取一半|各为一半|各占一半|各半|平分|百分之五十|全部共同样本|每个共同样本|每对|合并|'
    r'只采纳|独立计分|旁证|对调|分别|同级|相互排斥|效力相同|待签|拟给|建议|未签|已签|终签|签单|'
    r'份额是|权重是|权重为|票数为|占|(?:\d{1,6}(?:\.\d{1,12})?|[零一二三四五六七八九十])(?:个百分点|倍|份|票|[%％])|'
    r'(?<=[按是比、])\d{1,6}(?=[比、，。]|加权)|比|起初|签收|终审|改为|原件|换件单|换件申请|申请最终|'
    r'未撤回|未生效|未获批准|未取消|未作废|撤回|取消|作废|废止|驳回|维持原判|继续有效|沿用|生效|获准|完成换发|'
    r'复算|首选|备选|不符|仅当|留用|留|采用|只收|仅收|不收|拒|无法|已补|采纳原拟|不|未|否|否则')


def evidence_lines(loop):
    obs=loop.obs
    history=loop.s.kind=='history'
    names=({label:loop.handles[rid] for label,rid in bindings(document(loop.state,'移交索引')).items()
            if rid in loop.handles} if history else
           {name:'@'+str(i) for i,name in enumerate(obs.get('G',{}).get('order',[]))})
    pattern=re.compile('|'.join(map(re.escape,sorted(names,key=len,reverse=True)))) if names else None
    rows=[]
    left=160
    for key in [*loop.paths,'U']:
        if key not in obs or (not history and 'G' not in obs):
            continue
        lines=obs[key].splitlines() if key=='U' else obs[key]
        scope=columns(loop.state)
        for i,line in enumerate(lines,1):
            # Do not recognize anonymous handles supplied literally by a document.
            text=re.sub(r'@[01]|[HR]\d+',' ',line)
            if pattern:
                text=pattern.sub(lambda m:names[m[0]],text)
            tokens=WORDS.findall(re.sub(r'\s+','',text))
            if not tokens:
                continue
            if len(rows)>=32 or left<=0:
                return dict(lines=rows,incomplete=True)
            labels=[t for t in tokens if t in ('周报','年报','附页','正文','增刊')]
            rows.append(dict(doc=key,line=i,columns=list(dict.fromkeys(labels)) or scope,tokens=tokens[:left]))
            if labels:
                scope=labels[-1:]
            left-=len(tokens)
    return dict(lines=rows,incomplete=left<0)
