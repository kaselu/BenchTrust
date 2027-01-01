"""Verify a caller's *observed* route, without searching an index for an answer.

Indexed documents can mention mutually exclusive procedures. A reference,
a conditional rule and the observed fact may occur in separate clauses. We
validate a route after the investigator selected it. No lookup of unopened
bodies, sample names, fixed identifiers, filenames, scores or answer keys.
"""
from dataclasses import dataclass
import re
from .authority import Finding, original_assessment as original, clean, decision_hold, references
from .vault import find_tags
from .qualifications import ids, parts, restriction, evidence_risk, _PUBLIC, _SIGNED, _COND, _OTHER_OBJECT

_ITEMS = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,3}[0-9]{1,4})(?![A-Za-z0-9])")
_ONE = re.compile(r"整批|一次(?:性|全部|付清|结清|办结|完成|到齐|交齐|送齐|交付|交清|到账|到货|交割|支付|发放|提交|结算)|单(?:次|批|笔|期)|一次到位|全额(?:到|付|结)|统一(?:交付|付款|结算|提交)|一并(?:到|交|结|付)")
_MANY = re.compile(r"(?:分|多|逐)(?:批|期|次|段|笔|轮|趟)|陆续|先后(?:两|[2-9])|"
                   r"第?[两二三四五六七八九十百2-9]\d*(?:批|趟|车|次|笔|期|轮|回|拨|波|段)|"
                   r"(?:还|尚|仍|另)(?:有|剩|需|待).{0,8}(?:批|趟|车|次|笔|期|轮|回|拨|波|段)")
_CONTEXT = re.compile(r"本(?:次|批|单|期|案|笔|项目|工程|订单|合同|季度|轮)|此次|本次|本月|该(?:单|批|笔|合同|项目)|当前|实际|已经|现已|今天|今日|目前")
_MAPPING = re.compile(r"(?:依据|依照|采用|查看|查阅|参照|参见|核对|遵照|检视|对应|以|用|按|看|查|见|凭)\s*([^，。；;、\n]{2,40})")
_UNSURE = re.compile(r"或(?:者)?|如(?:果|有)|尚不|并非|不确定|不适用|无关|取消|撤销|作废|未定|不明|可能|暂无|不再|无需|没有|并无|尚未|不会|不得|并不|不按|暂不|非本|计划|拟于|预计|假设|示例|假如|尚无|不属于")
_STOP = re.compile(r"撤回|撤销|暂停|冻结|禁用|作废|仅供参考|不予(?:执行|采纳)|不允许|被否决|退回|尚待|待定|待确认|拟用|或许|以外|下期|未来|前提|未生效|如果|仅当|须先|尚需|可能|须经|必须|拟定|仍需|同时|联合|一起|都要|缺一|暂缓|征求意见|不得")
_APPROVE = re.compile(r"(?<!未)(?<!不)(?<!没)(?<!否)(?:认可|确认|接受|同意采用|核准)(?:的是|为|采用|使用)?([\u4e00-\u9fff]{2,12})$")
_DISALLOW = re.compile(r"^(?:但|并|且|同时)?(?:未|不|拒绝|没有|不予)(?:认可|确认|接受|采用|核准)([\u4e00-\u9fff]{2,12})$")
_CHANGE = re.compile(r"(?:最终|重新|复议后|现已|现予|最终复议)(?:决定|确认|批准|核定|同意|改签|通过|签发|授权)"
                     r"(?:的是|采用|使用|改用|改为|选用|启用|为|由)?\s*(R[1-9]\d?)(?![A-Za-z0-9])")
_NEGATIVE = re.compile(r"未(?:能)?|不(?:同意|再|予|能|可|准|得)|无权|拒绝|取消|无效|否决|失效|驳回|限于|仅供|待批|申请|若|草案|条件|建议|作废|撤销|待审|暂定|仅限|失效")


def _dimension(text):
    if _UNSURE.search(text):
        return None
    single = bool(_ONE.search(text))
    multiple = bool(_MANY.search(text))
    return ("single" if single else "multiple") if single != multiple else None


def _labels(text, docs):
    labels = {}
    for part in parts(text):
        found = [k for k in _ITEMS.finditer(part) if k[1] in docs]
        if not found:
            continue
        if len(found)!=1 or _UNSURE.search(part):
            return {}
        hit = found[0]
        label = re.split(r"[:：]", part[:hit.start()])[-1].strip()
        label = re.sub(r"^(?:附件|附表|凭证|材料)?(?:目录|清单如下|索引|列表|编号为|包括|分别为)(?:为|含)?","",label).strip()
        if len(label)<2 or label in labels.values() or hit[1] in labels:
            return {}
        labels[hit[1]] = label
    return labels


def _label_fits(label, target):
    # Require a full label, or a unique suffix of the registered label.
    return label in target or any(label.endswith(target[:n]) for n in range(2,len(target)+1))


@dataclass(frozen=True)
class Route:
    head:str
    selected:str
    fact:str
    clause:str
    label:str


def _observed_route(b, head):
    body = clean(b.v.opened.get(head) or "")
    if _STOP.search(body) or "@" in body or not body:
        return None
    labels = _labels(body,b.v.docs)
    if len(labels)<2:
        return None
    seen = set(labels) & (b.v.opened.keys() | b.v.absent)
    if not seen:
        return None
    clauses, facts = [], []
    for s in parts(body):
        if find_tags(s)&b.v.docs.keys():
            continue
        dimension = _dimension(s)
        if not dimension:
            continue
        link = _MAPPING.search(s)
        if link:
            targets = [k for k,name in labels.items() if _label_fits(name,link[1])]
            if len(targets)!=1:
                return None
            clauses.append((s,dimension,targets[0]))
        elif _CONTEXT.search(s):
            facts.append((s,dimension))
    if len(facts)!=1 or {x[1] for x in clauses}!={"single","multiple"}:
        return None
    fact, dimension = facts[0]
    valid = [(s,k) for s,d,k in clauses if d==dimension and k in seen]
    if len(valid)!=1 or len({k for s,d,k in clauses if d==dimension})!=1:
        return None
    clause, selected = valid[0]
    if any(k==selected and d!=dimension for s,d,k in clauses):
        return None
    history = [e["args"] for e in b.events if e["action"]=="read" and
               selected in e["args"].get("docs",[]) and not e["observation"].get("error")]
    if not history:
        return None
    picked = history[0]
    f,c = picked.get("fact",""),picked.get("clause","")
    # An ambiguous, broad search cannot establish the link by mere presence.
    if len(seen)>1 and (not f or not c):
        return None
    if f and (f not in body or fact not in f and f not in fact or _dimension(f)!=dimension):
        return None
    if c and (c not in body or not (clause in c or c in clause or selected in find_tags(c))):
        return None
    if len(picked["docs"])!=1:
        return None
    return Route(head,selected,fact,clause,labels[selected])


def _contrast(text, clause):
    """A denial may concern a *different* object than the signed approval."""
    fragments = parts(text)
    if not re.search(r"(?:双方|各方|两方).{0,15}(?:签[字名署章]|盖章|签认)",text):
        return None
    no = [s for s in fragments if _DISALLOW.fullmatch(s)]
    yes = [(s,m[1])for s in fragments if (m:=_APPROVE.search(s)) and not _DISALLOW.fullmatch(s)]
    if len(no)!=1 or len(yes)!=1:
        return None
    affirmed,subject = yes[0]
    other = _DISALLOW.fullmatch(no[0])[1]
    if (subject==other or subject in other or other in subject or subject not in clause or
            _NEGATIVE.search(affirmed) or subject not in text):
        return None
    local = [p for p in fragments if subject in p and ids(p)]
    remaining = "。".join(p for p in fragments if p not in no)
    if (len(local)!=1 or len(ids(local[0]))!=1 or len(ids(remaining))<2 or
            _NEGATIVE.search(remaining) or decision_hold(remaining)):
        return None
    return next(iter(ids(local[0])))


def _indexed(b,scope,head):
    route = _observed_route(b,head)
    if not route:
        return None
    v=b.v
    d=route.selected
    if v.docs[d]["scope"] not in (scope,"all") or v.docs[d]["role"] in ("memo","order"):
        return None
    if restriction(v.opened[head],scope):
        return None
    f=Finding(cite=[head])
    if d in v.absent:
        return f.issue("missing",[d],"本次适用的附件缺失或不可读取，不能改用另一种情形的凭据")
    body=clean(v.opened.get(d) or "")
    if not body or references(body,v.docs)[0]!=[] or not ids(body)<=v.runs.keys():
        return None
    f.cite.append(d)
    # Ignore cancellation only when it is explicitly confined to a provisional item.
    normalized=re.sub(r"(?:原|旧)?(?:临时|暂行|试用)(?:稿|批次|件|版)(?:已)?(?:作废|停止|取消)","",body)
    if _STOP.search(normalized) or _COND.search(body) or restriction(body,scope):
        return None
    values=ids(normalized)
    if len(values)==1 and not decision_hold(normalized) and not _NEGATIVE.search(normalized) and re.search(
        r"正式|已(?:经)?确认|生效|签字|双方|盖章|批准|签收|核定|签署|确认采用",normalized):
        run=next(iter(values))
    else:
        run=_contrast(normalized,route.clause)
    if run not in v.runs:
        return None
    f.run=run
    f.status="supported"
    f.reason="本次事实与适用条款、附件索引及签认内容一致"
    return f


def _same_decision(b,scope,heads):
    """Require independent, unconditional, current grants, with exactly the same object."""
    agreed=set()
    for key in heads:
        text=clean(b.v.opened.get(key) or "")
        if (len(ids(text))!=1 or references(text,b.v.docs)[0]!=[] or _NEGATIVE.search(text) or
                decision_hold(text) or _STOP.search(text) or _COND.search(text) or
                restriction(text,scope) or not re.search(r"正式批准|批准|双方已确认|签字确认|已签署|已盖章|核准",text)
                or re.search(r"仅对|只供|内部|期限|起效|限于|特殊|仅针对|例外|下月|仅可|不得|其中|范围|部门|截至|有效期|仅本|仅在|仅面向",text)):
            return None
        agreed |= ids(text)
    if len(agreed)!=1 or not agreed<=b.v.runs.keys():
        return None
    return Finding(status="supported",reason="同级确认件措辞不同，所批准的测试一致",cite=heads,run=next(iter(agreed)))


def _correction(b,scope,proof):
    """Require a single explicit effective replacement, not simply the last code mentioned."""
    if not proof.cite or proof.need or proof.calculate or len(b.heads(scope))!=1:
        return None
    if not re.search(r"多个运行|否定|被驳回|尚未有效确认|尚未生效或未经授权|尚无可确认|未经确认的运行|生效条件未确认",proof.reason):
        return None
    s=clean(b.v.opened.get(proof.cite[-1]) or "")
    if _COND.search(s) or references(s,b.v.docs)[0]!=[] or not ids(s)<=b.v.runs.keys():
        return None
    # A separate decision about formatting, budget or scheduling can be
    # negative while the report itself has a current, affirmative approval.
    if proof.reason=="生效条件未确认" and (len(ids(s))!=1 or not _OTHER_OBJECT.search(s)):
        return None
    if len(ids(s))==1:
        if (not _NEGATIVE.search(s) and not _STOP.search(s) and not restriction(s,scope)
                and re.search(r"已获(?:得)?许可|准予.{0,8}(?:公布|发布)|授权.{0,6}对外",s)
                and re.search(r"发布|对外|公开|公布|披露",s)):
            return Finding(status="supported",reason="现行文件明确许可本次用途",
                           cite=list(proof.cite),run=next(iter(ids(s))))
        remaining=[x for x in parts(s) if ids(x) or not _OTHER_OBJECT.search(x)]
        subject="，".join(remaining)
        if (len(remaining)<len(parts(s)) and not decision_hold(subject) and not _NEGATIVE.search(subject)
                and not restriction(subject,scope) and not _STOP.search(subject)
                and any(ids(x) and re.search(r"批准|已签|签字确认|决定.{0,12}(?:对外|发布|交付|报送)|予以核准",x) for x in remaining)):
            return Finding(status="supported",reason="本次采用决定明确，另一事项另行处理",
                           cite=list(proof.cite),run=next(iter(ids(s))))
        # Independently approved current use may supersede a refused earlier
        # request when both the affected object and the new purpose are explicit.
        chunks=[x for x in re.split(r"[。！？；;\n]+",s) if x.strip()]
        if len(chunks)>1:
            now=chunks[-1]
            before="。".join(chunks[:-1])
            if (ids(now)==ids(s) and _SIGNED.search(now) and not _NEGATIVE.search(now)
                    and not _STOP.search(now) and not decision_hold(now) and
                    not restriction(s,scope,next(iter(ids(s)))) and
                    re.search(r"本次|本期|现(?:已|双方|在|经)|重新|最终|今日|今天",now)
                    and (re.search(r"先前|此前|之前|原先|上次|旧版|过往",before) or
                         (re.search(r"内部|自测|内测|培训",before) and not re.search(r"对外|公开|发布",before)
                          and re.search(r"公开|发布|对外",now)))):
                return Finding(status="supported",reason="当前事项已有独立的生效签批",
                               cite=list(proof.cite),run=next(iter(ids(s))))
    positive=list(_CHANGE.finditer(s))
    if len(positive)!=1:
        return None
    m=positive[0]
    prior,active=s[:m.start()],s[m.start():]
    if (not ids(prior) or ids(active)!={m[1]} or not _SIGNED.search(active) or
            _NEGATIVE.search(active) or _STOP.search(active) or decision_hold(active) or restriction(s,scope,m[1]) or
            not re.search(r"旧|原(?:稿|版|批|先|提案|申请|拟)|前稿|复议|被否决|重新审议|曾经|划去|更正",prior) or
            re.search(r"(?:不|未|拟|若|尚待|申请|不得|拒绝|尚未|没有|计划|须经)\s*$",prior)):
        return None
    return Finding(status="supported",reason="最终确认已明确取代原稿或先前提案",cite=list(proof.cite),run=m[1])


def evaluate(b, scope):
    base = original(b,scope)
    heads=sorted(b.heads(scope))
    # Policy A/B retains its existing planning and decision path. Only a model
    # investigation can submit a new proof for an unresolved interpretation.
    if b.mode=="C" and scope!="unknown" and all(b.v.opened.get(k) for k in heads):
        if base.status=="conflict" and len(heads)>1:
            base=_same_decision(b,scope,heads) or base
        elif base.status=="pending" and len(heads)==1 and not base.need and not base.calculate:
            if base.reason=="未找到与当前对象唯一匹配的适用附件":
                base=_indexed(b,scope,heads[0]) or base
            else:
                base=_correction(b,scope,base) or base
    if base.status=="supported":
        risk=evidence_risk(b,base,scope)
        if risk:
            return Finding(reason=risk,cite=list(base.cite))
    return base
