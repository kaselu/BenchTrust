"""Shared release checks. Work on observed evidence and already bound tables only.

These checks can withhold a proposed report. They never supply a document,
choose a test for the caller, read an unopened document or contact a model.
"""
import re
from hashlib import sha256

from benchtrust.lineage_index import column_map
from benchtrust.project import InputError, read_table
from .authority import clean, decision_hold
from .vault import find_tags


_RUN = re.compile(r"(?<![a-zA-Z0-9])R[1-9]\d?(?![a-zA-Z0-9])")
_END = re.compile(r"[。！？!?\n；;]+")
_PART = re.compile(r"[。，！？!?、,；;\n]+")
_ONLY = r"(?:仅|只|限|专)(?:同意|批准|授权|限于|供|准|适用|能|限|用于|于|作|可供|允许|限在|做|可用于|用在|用于本|供本)?"
_PRIVATE = re.compile(_ONLY + r"(?:本公司|部门|公司|项目组|本组|单位|本单位|企业|研发)?(?:内部|内测|回归|自测|试验|演练|测试组)")
_EXTERNAL = re.compile(r"发布|外发|对外|公布|公开|外传|客户可见|披露|报送")
_SIGNED = re.compile(r"已(?:经)?(?:完成)?(?:签[发字章署收名]|确认|同意|盖章|核准|批准|授予)|"
                     r"双方.{0,10}(?:签[字署章收名]|确认|同意|盖章|核准|认可)|"
                     r"(?:正式|最终|本期|现已|现|再次)(?:决定)?(?:批准|改签|许可|确认|签[发字署收]|授权|通过)|"
                     r"签署完成|签字确认|签发即生效|复签(?:已)?完成|复议通过|加盖公章|双方盖章|批准(?:本期|本次|对外|采用|使用)")
_DENIED = re.compile(
    r"(?:没有|还没|尚没|未曾|仍未|尚未|暂未|暂不|未|没|不予|拒绝|未能|仍需|还需|仍须|需要|等待|等候|有待|待)"
    r"(?:获准|得到|取得|办理|通过|经|正式|补|完成|获|盖|收到|办理完|最后|到)?"
    r"(?:客户|双方|甲方|乙方|上级|主管|领导|负责人|法务|最终|总监|部门|审批人|对方)?"
    r"(?:的|书面)?(?:签[字章署发名]?|盖章|审核|批准|审批|批复|核准|授权|同意|许可|放行|确认|获批|签发|生效|用印|盖|续签|续期)|"
    r"签字栏.{0,5}(?:空|未填)|公章.{0,4}(?:没盖|未盖)|(?:审批|终审|最终意见).{0,7}(?:未|没|中$|待定)|"
    r"(?:被|已|予以|明确)?(?:驳回|否决|拒签|拒批)|尚未通过|未获通过|未过审|不批准|未获准|"
    r"(?:仍|还|另|必须|尚)(?:须|需|要|报).{0,12}(?:签字|同意|签章|盖章|批准|审批|许可|授权)|"
    r"(?:同意|授权|批准|盖章|签字).{0,6}(?:方能|方可|才可|才能)|(?:审批|批准|签字|盖章)(?:前|之前)(?:不|禁)|"
    r"(?:暂未|尚未|仍未|未曾|还没)收到|(?:签收|收到|收悉).{0,6}申请(?:书|材料|人)?|申请(?:已)?签收")
_TIME = re.compile(
    r"(?:已经|早已|现已|已|目前|当前|上月|昨日|昨天)(?:到期|过期|期满|失效|届满)|"
    r"(?:许可|权限|授权|签批|有效期|批准函|使用权|发布权)(?:现已|已经|现|已|刚刚)?(?:过期|到期|失效|冻结|暂停|终止|届满)|"
    r"(?:有效期|有效|许可|使用权|授权|仅|只)(?:仅|只)?(?:到|至|截至)(?:昨天|昨日|上月|去年)|"
    r"(?:从|自|等到)?(?:下(?:一)?(?:周|个?月|年|季|期)|明年(?:[一二三四五六七八九十\d]+月)?|明天|翌日)"
    r"(?:才|起|方|开始|以后|之后|后|可|正式|允许|准予|对外|可以|能|方可){0,6}(?:生效|有效|可用|启用|使用|发布|执行|报送)|"
    r"尚未生效|不在有效期|待生效|已经超出有效期|(?:尚未|还未|未|未到)续(?:签|期)?$|"
    r"(?:从|自)?\d{4}[-年/.]\d{1,2}(?:[-月/.]\d{1,2}日?)?(?:起|止|前|后|到期|开始|生效)")
_EXCLUDE = re.compile(r"(?:不得|不可|不含|不包括|严禁|禁止|不允许|未允许|不可以|不能|未获准|无权|未经批准不得|无权向|不准)"
                      r"(?:对|向|再|正式|用于|对外|直接|擅自|外部|任何人|客户){0,4}(?:发布|对外|公开|公布|外发|外传|发给|提供|报送|展示|披露|交付|转发)|"
                      r"(?:客户|外部).{0,4}(?:不能看|不可看|不得看)|(?:对外|公开|外发).{0,6}(?:受限|禁止|冻结|暂停|另报|不允许)")
_OTHER_OBJECT = re.compile(r"(?:原始(?:数据|表|底表)|底表|排版|预算|格式|封面|投标|开票|费用|(?:延迟|延期|推迟|延后|取消|暂停|暂缓)(?:发布|披露|提交|交付|报送|公示|公布)(?:的)?(?:提案|申请|建议|动议))")
_PAST = re.compile(r"(?:原(?:稿|版|有|决定|申请|提案|许可|权限|授权|批复)|旧(?:版|件|稿|决定|许可|授权)|曾经|此前|之前|上次|先前|上一期|曾批准|原先)")
_CURRENT = re.compile(r"本次|本期|本月|本轮|即日|今天|今日|当前|现(?:已|在|予|批准|决定)|正式|最终|重新|改签|复签|生效|改用|更正")
_PUBLIC = re.compile(r"(?:确认|批准|同意|授权|签发|准予|许可|决定|认可|核准|批准|已获许可|正式(?:批次|版本|编号|测试|采用|选用|交付|发布|启用)|签字|采用|交付|改签|更正|签收|启用|放行|盖章|签章|签名|复议通过|达成一致)")
_BATCH = re.compile(r"(?:同一(?:个|批|组|套|份)?|同批|同组|同套|同份|相同|一致)(?:的)?(?:评测|测试|验证|评估|抽查)?(?:数据|样本|案例|题目|用例|记录|编号)|"
                    r"(?:样本|数据集|题目|样本编号|测试集|记录编号)(?:的)?(?:集合|范围|批次)?(?:须|必须|应|应当|要求|需|要)?(?:保持)?(?:完全)?(?:相同|一致|同批)|"
                    r"(?:不得|不许|禁止)(?:更换|替换|增减)(?:题目|样本|测试集)")
_UNCERTAIN = re.compile(r"暂定|曾经|草拟|尚待|打算|拟定|提议|计划|稍后|待批|拟用|暂按|拟采用|未确认|没有签|仍待|不得|未批准|暂行|临时|候选")
_KEEP = re.compile(r"维持|沿用|原(?:有|批|件|来|计划|版|决定)|延续|不变|继续|下(?:一轮|期|次)|拒绝签|拒签|未签|签名才|缺一")
_COND = re.compile(r"百分点|[%％]|不下降|不降低|不低于原")
_GAPS = {
    "effective_date":re.compile("日期|时间|生效日|到期|失效|过期|有效期|年月|期间|时点|时段|起止|期限|哪天|何时|本月|下月|次月|当日|本期才|下一期"),
    "applicable_object":re.compile("归属|范围|适用|地区|所在|位置|所属|对象|负责|站点|部门|地点|分区|版本|标段|用途|仅供|内测|内部|只限|对外|公开|类别|实际"),
    "prerequisite":re.compile("必须|条件|前提|须经|需经|尚需|仅当|才可|方可|只有|除非|如果|若|证明|达标|满足|达到|附带|须先|待提供|要先|文件齐全"),
}


def ids(text):
    return set(_RUN.findall(text))


def parts(text):
    return [s.strip() for s in _PART.split(clean(text)) if s.strip()]


def _restriction(fragment, scope):
    if (_TIME.search(fragment) or
            re.search(r"(?:自|从)?(?:下(?:一)?(?:个)?(?:季度|月|周|年度|半年|期)|明天|明年|未来|次月).{0,12}(?:生效|对外|允许|授权|方可|执行|准予)",fragment)
            or re.search(r"(?:现|已|即日|目前|暂时)?(?:暂停|中止|停止|冻结|失去|收回).{0,12}(?:用[于作]|授权|权限|资格|发布|对外|报送|使用)|(?:生效|开始执行)(?:日期|时间|日)?(?:是|为|在).{0,4}(?:明天|次月|下周|下一|下月|明年)",fragment)):

        return "请核对这项许可的生效日期和本次报告期间。"
    if (_DENIED.search(fragment) or re.search(
        r"(?:申请|报批|递交|送审).{0,10}(?:收到|收悉|签收|送达|收件)|"
        r"(?:批复|申请|签字|审批|授权|审核|评审|核准|复审).{0,6}(?:正在|尚未|还没|未完|待定|待办|办理中|另行|尚无|仍未)|"
        r"(?:仍|另|还|尚|必须)(?:需要|需|须|要).{0,14}(?:核准|签字|盖章|同意|复核|批准|确认|审批|审议|审定|许可|授权)|"
        r"(?:是否|能否|可否|可不可以).{0,7}(?:对外|发布|使用|公开|采用|批准)|"
        r"(?:申请人|提交人|制表人|经办人)(?:已)?(?:经)?签[字章名]|"
        r"(?:决定|批复|结果|审批).{0,3}(?:将在|将于|另行|日后|以后)|"
        r"(?:暂无|尚无|尚缺|缺少|未有|未获)(?:任何|正式|有效)?(?:授权|许可|签批|批复|签署|同意)|"
        r"签名栏.{0,3}(?:空|未)|(?:仅属|仍是|目前是)(?:计划|提案|意向|申请|草案)",fragment)):

        return "确认件里仍有未完成的审批、签署或否决记录，请核对生效的决定。"
    if scope in ("release","acceptance") and _PRIVATE.search(fragment):
        return "文件只允许内部使用，请提供本次用途的确认件。"
    if scope == "release" and (_EXCLUDE.search(fragment) or
            re.search(r"(?:不许|不得|禁止|不可|严禁|不能|拒绝|不准).{0,10}(?:发布|公开|外发|报送|传阅|披露|外传|提供|向外|引用|公布|交付)|"
                      r"(?:另报|另行|另作|单独)(?:审批|申请|决定|报批|批准|确认|核准|签署)|"
                      r"(?:内部|研发|公司内|内网)(?:评估|试验|专项|测试|验收|专用|自研|核对|自测|联调|演练|使用)(?:采用|专用|使用)?",fragment)
            and not re.search(r"另(?:行)?(?:正式)?(?:已|批准|同意|授权).{0,14}(?:对外|公开|公布)|(?:除|和|及|以及|同时)(?:了)?(?:对外|公开)",fragment) or
            re.search(r"(?:只|仅|限)(?:发给|面向|可供|供|用于|限|用作|允许)?(?:研发|测试组|项目组|验收|内部|内网)|(?:研发自测|内部演练|内部专用)",fragment)):
        return "文件未授予本次对外发布许可，请核对使用范围。"
    if scope == "acceptance" and re.search(r"(?:仅限|只限|仅供|仅用于)(?:对外|发布|演示|公开|内部)",fragment):
        return "这份决定的适用范围与客户验收不符。"
    return None


def restriction(text, scope, run=None):
    """Associate an exclusion with its subject, time and a later effective grant.

    A separate approval must be affirmative and explicitly current. Merely
    naming a run or having a higher score cannot cancel an earlier restriction.
    """
    pieces = parts(text)
    for i, fragment in enumerate(pieces):
        problem = _restriction(fragment,scope)
        if not problem:
            continue
        # A separate data-sharing restriction or an unrelated budget,
        # typography or meeting item does not grant or revoke report rights.
        if (run and not ids(fragment) and re.search(r"(?:旧|原|上一)(?:版|件|稿|决定|批次|批准|授权)$",fragment)
                and not re.search(r"新版|本次|本期|新旧|新、旧|全部|所有",fragment)
                and re.search(r"复签.{0,4}完成|重新(?:签发|签署|批准)|改签|替换|更正为",text)):
            continue
        if (re.search(r"原始(?:数据|表格|底表)|底表原文",fragment)
                and not ids(fragment) and not re.search(r"报告|分数|结果|准确率|成绩|指标|整份|全部|一律|以及|和|同时|包含|包括|须先|才可",fragment)):
            continue
        if _OTHER_OBJECT.search(fragment) and not ids(fragment) and not re.search(r"许可|权限|签发|试验结果|准确率|报告本身|达到|必须|前提|只有|方可|须先",fragment):
            continue
        # Rules for an explicitly different item are not exceptions for this item.
        # An internal-only clause cannot be cleared just by adding “正式采用”.
        later = "，".join(pieces[i+1:])
        earlier = "，".join(pieces[:i+1])
        outside_grant = (_EXTERNAL.search(later) and _SIGNED.search(later)
                         and re.search(r"内部|部门|试用|研发|培训|内测|自测",fragment) and
                         not re.search(r"对外|发布|公开|外发|禁止",fragment))
        if (later and run and run in ids(later) and _SIGNED.search(later)
                and _CURRENT.search(later) and not _restriction(later,scope)
                and (_PAST.search(earlier) or outside_grant or (ids(fragment) and run not in ids(fragment)))
                and (not (_PRIVATE.search(fragment) or _EXCLUDE.search(fragment)) or _EXTERNAL.search(later))):
            continue
        return problem
    return None


_AUTHORITY = r"(?:总经理|总监|经理|客户|法务|财务|审计|主管|领导|负责人|上级|甲方|乙方|委员会|董事会|签发人|采购方)"
_APPROVAL = r"(?:同意|签字|盖章|批准|核准|批复|签署|授权|许可|审定|通过审核|复核)"
_NEEDS_SIGNOFF = re.compile(
    r"(?:仅当|如获|只有|必须(?:经|由)?|须经|需经|须由|尚需|仍需|还需|待|须待|经|如经|取得|得到)"
    r"(?:获得|得到|取得|经|由)?(?P<who>"+_AUTHORITY+r")?(?:的|书面|正式|另行|完成|最终|亲自){0,4}"
    r"(?P<what>"+_APPROVAL+r")(?P<then>之后|以后|后|前|方可|才可|才能|方能)?"
)


def _prerequisite(docs):
    # A signature by unnamed parties cannot discharge a named person's obligation.
    for text in docs:
        for match in _NEEDS_SIGNOFF.finditer(text):
            who,what=match["who"],match["what"]
            if not who:
                if match[0].startswith(("如获","如经","仅当","须经","须由","经")) and match["then"]:
                    return "仍需核实文书中列明的审批前提是否已经满足。"
                continue
            if match[0].startswith("经") and not match["then"]:
                continue
            grant=re.compile(re.escape(who)+r"(?:已|现已|正式|已经|确认|完成|均已){1,3}(?:签字|盖章|书面|正式)?"+re.escape(what))
            if not any(grant.search(p) and not _DENIED.search(p) and
                       not re.search("若|如果|假设|如获|尚未|未曾|未必|据称|预计|待定|此前|旧版|曾经",p)
                       for s in docs for p in parts(s)):
                return "尚未找到"+who+"已"+what+"的正式依据。"
    return None


def evidence_risk(b, proof, scope):
    """Do not let a numerical improvement override an approval or a population constraint."""
    docs = [clean(b.v.opened.get(k) or "") for k in proof.cite]
    if not docs:
        return None
    condition = _prerequisite(docs)
    if condition:
        return condition
    for i, text in enumerate(docs):
        # Conditional revision can legitimately retain the already selected run.
        # Its rejected proposal alone cannot invalidate the original approval.
        if (i and proof.run and proof.run not in ids(text) and
                re.search(r"会签|沿用原|继续原|延续现状|仍按原|缺一|拒绝签署提案",text)):
            continue
        # A separate attachment explicitly described as unsigned is not
        # the signature of a different attachment selected for this report.
        if i+1<len(docs):
            relevant=[]
            for fragment in parts(text):
                named=find_tags(fragment)&b.v.docs.keys()
                if (named and named.isdisjoint(proof.cite) and not ids(fragment) and
                      re.search(r"备份|备查|存档|留档|归档|草稿|参考",fragment) and
                      not re.search(r"必须|须经|条件|不得|仍需|须由|同时|除非",fragment)):
                    continue
                relevant.append(fragment)
            text="，".join(relevant)
        risk = restriction(text,scope,proof.run)
        if risk:
            return risk
    if scope=="release" and not proof.comparison and len(docs)==1 and proof.run:
        text=docs[0]
        # A prospective mention, a request or a bare code is not a publication grant.
        if (re.search(r"提议|暂用|临时|拟用|申请|意向|登记|征求|打算|计划|准备|预计|待审|试用|暂定",text)
                and not _SIGNED.search(text) and not re.search(r"正式(?:批准|交付|发布|启用|改签|采用)|已核准",text)):
            return "当前只找到提议或办理记录，请核实正式批准和适用范围。"
    if proof.comparison and any(_BATCH.search(s) for s in docs):
        return population_risk(b.v, proof.comparison)
    return None


def population_risk(v, comparison):
    """Compare the labels as well as the IDs. No unmeasured run or raw row goes to the model."""
    def truth(r):
        if not v.measured.get(r,{}).get("n"):
            raise InputError("缺少复算结果")
        name = v.bindings[r]["paths"][0]
        data = v._zip.read(name)
        if sha256(data).hexdigest()!=v.runs[r][0]:
            raise InputError("标准答案与测试记录不符")
        return column_map(read_table(name,data),{"label","y_true","truth","target","真实值"})
    try:
        old, new = (truth(comparison[k]) for k in ("base","candidate"))
    except (KeyError,ValueError,TypeError,InputError,OSError):
        return "两次测试的样本范围无法复查，请检查对应的标准答案表。"
    if old.keys()!=new.keys():
        return "文件要求同批比较，但两次测试的样本编号不同。请使用同一批样本重新核对。"
    if old!=new:
        return "相同编号的标准答案有变化，请先确认比较采用哪一版标注。"
    return None


def gap_matches(b,p,proof):
    text = clean(p.get("excerpt",""))
    key = p.get("source")
    if not text or not key or key not in proof.cite or text not in (b.v.opened.get(key) or ""):
        return False
    if p["gap"]=="approval":
        return bool(_DENIED.search(text) or _PRIVATE.search(text) or _EXCLUDE.search(text) or
                    re.search(r"申请|驳回|否决|撤回|待签|未签|签字待|暂不批准|不采用|无有效|没有.{0,8}签批|未授权|尚无.{0,7}批准|未获准|拒绝|作废|尚未通过|待复核",text))
    if p["gap"]=="effective_date" and not _TIME.search(text) and _DENIED.search(text):
        return False
    return bool(_GAPS[p["gap"]].search(text))


def quote_risk(b,p,proof):
    """Only report the kind of mismatch. Do not send the verifier's preferred outcome."""
    q = clean(p["decision"])
    linked = [k for k in proof.cite if q and q in clean(b.v.opened.get(k) or "")]
    if not linked:
        return "请逐字引用当前决定所依据的文书原句。"
    kind, target = p["effect"], p["run"]
    if kind in ("condition_met","condition_failed"):
        comp = proof.comparison
        if not comp or comp["met"]!=(kind=="condition_met"):
            return "提交的条件判断与已完成的比较不一致。请核对是否有条件以及比较结果。"
        if not _COND.search(q) or comp["candidate"] not in ids(q):
            return "请保留原文中的比较对象、数值条件和比较方式。"
        if not any(re.sub(r"\s","",q).strip("。；") in re.sub(r"\s","",b.v.opened[k]) and
                   _COND.search(b.v.opened[k]) and all(x in q for x in re.findall(r"\d+(?:\.\d+)?\s*(?:%|％|个?百分点)",b.v.opened[k])) for k in linked):
            return "引用缺少完整的门槛原文。"
    elif proof.comparison:
        return "已按数值条件复算，请明确比较条件是否成立。"
    elif kind=="retain":
        if not _KEEP.search(q) or not any(target in ids(b.v.opened.get(k) or "") for k in b.heads(p["scope"])):
            return "声称沿用原决定时，请核对原批准和继续有效的依据。"
    elif kind in ("signed","revision"):
        # A label alone, or a clause merely pointing to another file, is insufficient.
        if target not in ids(q) or not _PUBLIC.search(q) or not any(
                not (set(find_tags(q)) & set(b.v.docs)) or k == proof.cite[-1] for k in linked):
            return "请引用既包含测试编号又说明最终决定的原句，保留签认或更正措辞。"
        if len(proof.cite)>1 and proof.cite[-1] not in linked and len(b.heads(p["scope"]))==1:
            return "请区分指向附件的条款和确认实际选择的原句。"
        effective = re.sub(r"(?:原|旧)?(?:临时|试用|暂行)(?:稿|件|版|批次)(?:已)?(?:取消|作废|停止)", "", q)
        effective = "，".join(x for x in parts(effective) if target in ids(x) or not _OTHER_OBJECT.search(x))
        if _UNCERTAIN.search(effective) and not re.search(r"改签|复议通过|最终|双方.{0,4}(?:已|签|盖)|复签完成|更正",effective):
            return "引用仍指向临时或待确认的安排，请核对实际生效的原句。"
    else:
        return "请核对所述依据类型与引用内容是否一致。"
    return None
