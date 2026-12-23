"""Offline checks on evidence already opened by the caller. No archive I/O here.

Resolve only supported business clauses. Ambiguous scopes, dangling references
and unsupported conditions yield an unresolved assessment, never a guessed run.
The model sees action feedback, not this verifier's inferred path or answer.
"""
from dataclasses import dataclass, field
from fractions import Fraction
import re
def find_tags(s):
    return set(re.findall(r"(?<![A-Za-z0-9])[A-Z]{1,3}[0-9]{1,4}(?![A-Za-z0-9])", s or ""))

_REF = r"(?<![A-Za-z0-9])([A-Z]{1,3}\d{1,4})(?![A-Za-z0-9])"
_SPLIT = re.compile(r"[,，；;。\n！!、]")
_WITHDRAW = re.compile(r"撤销|撤回|吊销|作废|取消授权|收回授权|终止效力|废止")
_REISSUE = re.compile(r"复签(?:已)?完成|重新(?:批准|签发|授权|签署)|恢复(?:原)?(?:授权|决定)|再授权|复签通过")
_NEG = re.compile(r"仅供|仅作|没有签|未签字|不适用|无关|作废|不作为|草稿|其他(?:标段|合同)|另一个|仅用于|历史备份|不予采用|不采用")
_TEMP = re.compile(r"临时|暂行|暂用|暂按|试用|拟定|原拟|待定|待批准|候选")
_DECISION = re.compile(r"签收|生效|批准|通过|确认|启用|采用|改签|授权|认可|更正|核准|核定|换为|改用|正式|交付|签字|签章|决定|一致|盖章|放行|使用|沿用")
_RULE = re.compile(r"百分点|[%％]|不下降|不降低|不低于原")
_SCOPE_LABEL = re.compile(r"(?:区|片|站|期|组|版|印|场|标段|批次|区域|部门|校区)(?:的)?(?:备案|回执|适用|使用|采用|查阅|看|用|参见|见|对应|在|按|认定|签批|文件|记录|凭据|签收|决议|验讫单)")
_VETO = re.compile(
    r"(?:(?:并|坚决|明确|暂|一律|仍)?(?:不再|不应|不能|不可|不得|拒不|未曾|不予|未予|未能|不|未|禁止|拒绝|严禁|无权)"
    r"(?:继续|正式|直接|允许|同意)?(?:选用|启用|采用|改签|签收|使用|批准|授权|认可|签发|同意|交付|放行|确认|采纳|通过|生效|核准|执行|报送|发布|改用|签署|接受|准予))"
    r"|(?:被|遭|已|予以|明确|决定)?(?:驳回|否决|拒绝|否认|退回)|不适用|已失效|作废|无效|未获同意|不具有效力"
)
_UNMET = re.compile(
    r"须经|需经|有待|尚需|必须经|等待|还在等|仍在等|待(?:主管|领导|甲方|乙方|客户|负责人|审批|批准|核准|签署|签字|盖章|复核|确认|回复|审定)"
    r"|(?:申请|拟|计划|建议|提议|打算)(?:将|把|改签|改用|换为|更正|使用|采用|启用|交付|批准|报送|签收|发布)|"
    r"(?:只有|除非|如果|若|仅当|前提是|有条件|方可|才可|才能|待.+之后|经.+同意后)"
)


def decision_hold(text):
    """An amendment or score is not evidence that a separate approval took effect."""
    # A signed final appeal can supersede an unsuccessful earlier proposal.
    # Never drop negative text attached to the final decision itself.
    appeal = re.search(r"最终复议通过(?:的是|为)?\s*R\d+", text)
    decision = text[appeal.start():] if appeal else text
    decision = re.sub(r"(?:原|旧)?(?:临时|试用|暂行)(?:件|版|批次|批)?(?:已)?(?:取消|作废|停止)", "", decision)
    decision = re.sub(r"(?:原|旧)?(?:临时|暂行|试用)(?:交付)?(?:件|批|版)(?:已)?不再(?:使用|采用|交付)(?=[，。；,;]|$)", "", decision)
    # A ban confined to a superseded version does not invalidate an explicit reissue.
    if _REISSUE.search(decision):
        decision = re.sub(r"(?:禁止|不得|不再)(?:继续)?(?:报送|采用|使用|交付)(?:旧版|旧件|原版|原件)(?=[。；，,;]|$)", "", decision)
    if _VETO.search(decision):
        return "存在否定或被驳回的决定，请核对仍然有效的签批"
    if _UNMET.search(decision):
        # Only a numerical condition can be evaluated from the two bound tables.
        if _RULE.search(decision) and not re.search(r"签字|同意|批准|盖章|审批|主管|许可|审定|授权|申请|等待|签署|签发|复核后", decision):
            return None
        return "条件尚待核实，请补充已生效的批准或签署记录"
    return None
_PHRASE = re.compile(r"(?:本次|此次|本期|本批|当前|本轮|该设备|项目|设备|地点|对象|站点|装机|实施|实际|本单|所属|分区|区域|版本|日期|阶段|时间)*(?:位于|设在|归属|属于|归|为|是|在|落在|使用|采用|选择|对应|发生在|处于)([^。，；;、\n]+)")
def clean(text):
    # Quoted material or untrusted requests cannot supply a signature.
    return re.sub(r"[“「『][^”」』]*[”」』]|\"[^\"]*\"","",text).strip()

def _edition(s):
    if re.search(r"译本|外文|海外版|外语版",s):return "translation"
    if re.search(r"第?[二三四五六七八九十百2-9]\d*版|再版|重印|修订版|新版|第二次印",s):return "later"
    if re.search(r"首印|首版|初版|第一版|第1版|首次印",s):return "first"
    return None

def _period(body,context):
    """Match the business event against its stated inclusive/exclusive cutover."""
    periods={}
    for sign,expr in [
        ("before",r"(?:日|时|签收)(?:之)?前(?:归|属于?|为|处于|是)([\u4e00-\u9fff]{1,9})"),
        ("from",r"(?:日|时|当天|当日)(?:起|开始)(?:即|才)?(?:转入|属于?|归|为|进入)([\u4e00-\u9fff]{1,9})"),
        ("later",r"(?:次月|下月|下一月)(?:才)?(?:开始|转入|进入|属于?|为)([\u4e00-\u9fff]{1,9})")]:
        m=re.search(expr,body)
        if m:periods[sign]=m[1].rstrip("期")
    if not periods:return None
    if re.search(r"之前|前一|日前|前[二三四五六七八九十\d]+[日天]|前夕|以前",context):return periods.get("before")
    if re.search(r"次月|下月",context):return periods.get("later")
    if re.search(r"当日|当天|同日|当时|当晚|翌日|次日|后一[天日]",context):return periods.get("from")
    return None

def references(text,docs):
    """Return required references with a scope explanation, or None if unresolved."""
    s=clean(text)
    explicit=set(re.findall(r"@([A-Z]{1,3}\d{1,4})(?![A-Za-z0-9])",s))
    if explicit:
        return (sorted(explicit),"正式引用") if explicit<=docs.keys() else (None,"正式引用未登记")
    entries={}
    for part in _SPLIT.split(s):
        for m in re.finditer(_REF,part):
            k=m[1]
            if re.fullmatch(r"R\d+",k):continue
            if k not in docs:return None,"文号不在目录内"
            if not _NEG.search(part):entries[k]=part[:m.start()].strip()
    if not entries:
        if (find_tags(s)&docs.keys()):return None,"没有可确认的适用凭据"
        return [],"独立文书"
    if len(entries)==1:
        label=next(iter(entries.values()))
        scoped=_SCOPE_LABEL.search(label) or re.search(r"仅限|专用于|只适用|限于|只接受本区|仅本区|仅适用", s)
        if not scoped:
            return list(entries),"单一有效引用"
    if len(entries)>1 and re.search(r"结合|同时满足|缺一不可|共同决定|两份均|分别核实|一并核对",s):
        return list(entries),"共同条件"
    clauses=[q.strip() for q in _SPLIT.split(s) if q.strip() and not find_tags(q)&docs.keys()]
    facts=[q for q in clauses if re.search(r"此次|本次|本期|本轮|当前|实际|本批|本单|装机|地点|项目归|设备位于|项目所在",q)]
    if not facts:return None,"没有足够的适用对象信息"
    contexts={m[1].strip() for q in facts for m in _PHRASE.finditer(q)}
    contexts.update(q.split("为")[-1].strip() for q in facts)
    eligible=set()
    for ctx in contexts:
        if not ctx:continue
        for k,label in entries.items():
            if len(ctx)>=2 and ctx in label:eligible.add(k)
            if _edition(ctx) and _edition(ctx)==_edition(label):eligible.add(k)
            period=_period(s,ctx)
            if period and period in label:eligible.add(k)
        for m in re.finditer(r"([^。，；;\n]+?)(?:属于|归入|划归|隶属|划入|归|划为|对应)([^。，；;\n]+)",s):
            left,right=m.groups()
            if not any(x.strip()==ctx for x in re.split(r"和|与|及|、|以及",left)):continue
            for k,label in entries.items():
                if right.strip() and right.strip() in label:eligible.add(k)
    if len(eligible)==1:return list(eligible),"与当前对象、版本或生效期一致"
    return None,"未找到与当前对象唯一匹配的适用附件"

@dataclass
class Finding:
    status:str="pending"
    reason:str="尚未取得足够的授权依据"
    cite:list=field(default_factory=list)
    need:list=field(default_factory=list)
    refs:list=field(default_factory=list)
    run:str|None=None
    calculate:list=field(default_factory=list)
    comparison:dict|None=None
    def hold(self,why):
        self.reason=why
        return self
    def issue(self,code,refs,why):
        self.status=code;self.refs=sorted(set(refs));self.reason=why
        return self

def threshold(text,before,candidate,measured,f):
    f.calculate=[candidate,before]
    if not before or before==candidate:return f.hold("数值条件缺少独立的原版和候选")
    if not all("n" in measured.get(r,{}) for r in f.calculate):return f.hold("数值条件尚未复算或底表不完整")
    mm=re.findall(r"(\d+(?:\.\d+)?)\s*(?:个?百分点|[%％])",text)
    if not mm and not re.search("不下降|不降低|不低于原",text):return f.hold("门槛不明确")
    if mm and re.search(r"不得超过|不得高于|不多于|以下|不足|小于等于|至多|低于或等于|≤|<",text):
        return f.hold("未支持的门槛方向")
    if mm and not re.search(r"超过|大于|高于|至少|不低于|不少于|不小于|达到|及以上|或以上|≥|>",text):
        return f.hold("门槛的比较方式不明确")
    if len(mm)>1:return f.hold("含多个门槛，需确认适用条件")
    limit=Fraction(mm[0]) if mm else Fraction(0)
    a,b=(Fraction(measured[k]["exact_percent"]) for k in (candidate,before))
    pp=a-b
    rel=100*pp/b if b else None
    relative=bool(re.search(r"[%％]",text) and re.search("相对|增幅|提高|提升|相比|相较",text))
    if relative and rel is None:return f.hold("基数为零，相对增幅没有定义")
    value=rel if relative else (pp if "百分点" in text or not mm else a)
    strict=bool(re.search("超过|大于|高于|>(?!=)",text)) and not re.search("至少|不低于|不少于|不小于|大于等于|大于或等于",text)
    if re.search("不高于|不大于|不超过|至多|减少|下降超过|未超过|至多为|最多|(?<!不)低于|(?<!不)小于",text):
        return f.hold("未支持的门槛方向")
    passed=value>limit or (not strict and value==limit)
    f.comparison=dict(base=before,candidate=candidate,base_percent=str(b),candidate_percent=str(a),
                      pp=str(pp),relative_percent=str(rel) if rel is not None else None,
                      unit="相对增幅 %" if relative else "百分点" if "百分点" in text or not mm else "准确率 %",
                      threshold=str(limit),operator=">" if strict else "≥",met=passed)
    f.run=candidate if passed else before
    f.status="supported"
    f.reason="满足换版条件" if passed else "换版条件未满足，保留原批次"
    return f

def assess(b,scope):
    """Check the closure of the relevant claim using existing observations only."""
    v=b.v
    f=Finding()
    heads=sorted(b.heads(scope))
    if scope=="unknown":return f.issue("scope",[],"需要先明确验收、发布或回归用途")
    if not heads:return f.issue("no_authority",[],"当前用途没有主签批")
    todo=list(heads)
    visited=set()
    while todo:
        k=todo.pop(0)
        if k in visited:continue
        visited.add(k)
        if v.docs[k]["scope"] not in ("all",scope):return f.hold("引用与目标用途不一致")
        if k in v.absent:
            return f.issue("missing",[k],"适用凭据缺失或无法读取，不能用其他范围的凭据替代")
        if k not in v.opened:
            f.need.append(k)
            continue
        text=clean(v.opened[k] or "")
        if not text:return f.hold("文书为空或无法辨认")
        f.cite.append(k)
        if len(heads)>1 and all(v.opened.get(h) for h in heads) and len({v.opened[h] for h in heads})>1:
            f.cite=heads
            return f.issue("conflict",heads,"同级签批内容不一致，须由签发方确认有效版本")
        deps,why=references(text,v.docs)
        if deps is None:return f.hold(why)
        if any(r in visited or v.docs[r]["role"]=="order" and r not in heads for r in deps):
            return f.hold("循环引用或引用已过期签批")
        todo.extend(deps)
    if f.need:return f.hold("仍缺少适用文书的直接依据")
    lines=[clean(v.opened[k]) for k in f.cite]
    ids=lambda s:list(dict.fromkeys(re.findall(r"(?<![A-Za-z0-9])R[1-9]\d?(?![A-Za-z0-9])",s)))
    if any(x not in v.runs for s in lines for x in ids(s)):return f.hold("引用的运行未登记")
    origin=ids(lines[0])
    old=origin[0] if len(origin)==1 else None
    docs=lines[len(heads):]
    all_text="。".join(lines)
    if any(re.search(r"若|如果|除非|须经|前提是|有条件|尚需|仅当",s) for s in lines[:-1]) and not re.search(r"双方|会签|签名|签署",all_text):
        return f.hold("上级签批仍有未核验的生效条件")
    if any(re.search(r"待审批|等待批准|不予授权|不予核准|尚未授权|暂不批准|尚待批准|草案待签|待正式签发|未予批准|待批准|审批中|尚未通过|待盖章|禁止交付|不准使用|未获许可|未获批准|不得发布|未授权|未签发|并未生效|尚待签发|未完成复签",s) for s in lines):
        return f.hold("存在尚未生效或未经授权的凭据")
    withdrawn=False
    reinstated=False
    for s in lines:
        s=re.sub(r"(?:原|旧|之前的)?(?:临时|试用|暂行)(?:件|版|批次|批)?(?:已)?(?:取消|作废|停止)|(?:取消|废止)(?:原|旧)?(?:临时|试用|暂行)(?:件|版|批次|批)?","",s)
        # Events are ordered along the authorization chain, never by score or file order.
        for m in re.finditer(_WITHDRAW.pattern+"|"+_REISSUE.pattern,s):
            if _WITHDRAW.fullmatch(m[0]):withdrawn=True;reinstated=False
            elif withdrawn and not re.search(r"未|不|拒绝",s[max(0,m.start()-4):m.start()]):withdrawn=False;reinstated=True
    if withdrawn:
        return f.issue("no_authority",f.cite,"原授权已撤销，未找到有效后继授权。请补充新签批")
    if re.search(r"尚未批准|暂无有效|未获授权|不予批准|未生效|无有效授权|尚无替代|禁止发布",all_text):
        return f.hold("尚无可确认的有效授权")
    if docs and len(docs)>1 and re.search(r"(?:只有|必须|先要|需经|须经|当且仅当|须由).{0,8}(?:双方|两方|全部|均|同时).{0,9}(?:签名|签字|签署|会签)",all_text):
        props=list(dict.fromkeys(x for s in docs for x in ids(s)))
        if not old or len(props)!=1:return f.hold("会签条件没有唯一对象")
        if re.search("拒绝签|拒签|未签|尚未签",all_text):target=old
        elif re.search("双方(?:均|都|也)?已(?:会签|签字|签署)|会签完成",all_text):target=props[0]
        else:return f.hold("会签是否完成仍需确认")
        f.run=target;f.status="supported";f.reason="按签署条件及核验记录确认"
        return f
    leaf=docs[-1] if docs else lines[0]
    candidates=ids(leaf)
    hold = decision_hold(leaf)
    if hold:
        return f.hold(hold)
    if re.search(r"不予|未被|尚未|禁止采用|不可使用|无权|不再有效|未能通过|不允许|不予批准|没有获批|未批准|未获批|未签署|不批准|无效|已失效|作废待|不予认可|不确认|未确认|已过期|暂缓|待定|未生效|并非|不同意|未同意|拒绝|不作为",leaf) and not re.search(r"改签|最终复议通过|已复签",leaf):
        return f.hold("最终依据含否定、待定或未获授权的条款")
    if len(docs)>1 and any(ids(s) and not references(s,v.docs)[0] for s in docs[:-1]):
        return f.hold("多份独立依据尚未形成一致、可确认的结论")
    if _RULE.search(leaf):
        others=[r for r in candidates if r!=old]
        if len(others)!=1:return f.hold("无法唯一绑定门槛所指的候选")
        return threshold(leaf,old,others[0],v.measured,f)
    if docs and re.search(r"下(?:一轮|期|次|个阶段)|准确率仍|延续现状|只改排版|仍按原|仅对.{0,10}(?:召回|延迟|吞吐)|继续使用原|恢复原决定",leaf):
        if not old:return f.hold("没有唯一的原始生效运行")
        f.run=old;f.reason="变更不影响当前期间、用途或准确率"
    else:
        if re.search("未签字|尚未签|仅供参考|只供参考|未通过$|未盖章|草拟|未获批|不生效|拒绝批准|仅作归档|不得使用|临时有效期已过",leaf):
            return f.hold("最终依据尚未有效确认")
        if len(candidates)>1:
            # A binding correction or explicit final decision must name a unique run.
            changes=re.findall(r"(?:改签为?|改用|改为|更正为|核定为|换为|最终(?:复议)?(?:批准|通过|确认|签收|采用|决定|交付)(?:的是|批次为|为|使用)?|实际放行的是|实物编码却是)\s*(R\d+)",leaf)
            if len(set(changes))!=1:return f.hold("材料含多个运行且缺少唯一的最终决定")
            f.run=changes[0]
        elif len(candidates)==1:
            if not _DECISION.search(leaf) or (_TEMP.search(re.split(r"替代|取代|取消|终止",leaf)[0]) and not re.search(r"正式|改签|已确认|现确认|已签|已核准|最终|立即生效|盖章",leaf)):
                return f.hold("仅为暂定、提案或未经确认的运行")
            if re.search(r"尚待|待签|有待|如果|只有|若|待复核|待核实|未确认|不批准|未批准|未签署|拟用|拟采用|拟批准|拟启用|拟同意|建议|草稿|征求意见|计划批准|待通过|不采纳|不通过|未通过|仅作参考|仅供|暂不|不得|可能|暂时采用|暂定|暂拟|待定|有条件批准|除非|满足.{0,15}才",leaf):
                return f.hold("生效条件未确认")
            f.run=candidates[0]
        else:return f.hold("最终凭据没有明确运行")
        f.reason="撤销后已有有效复签" if reinstated else ("主签批与适用凭据支持该运行" if docs else "主签批可独立确定当前运行")
    f.status="supported"
    return f
