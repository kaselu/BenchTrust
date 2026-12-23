"""Shared, service-free alignment kernel. Inputs are (columns, numbered rows, location)."""
from collections import Counter, defaultdict
from unicodedata import normalize as unicode_normalize


def norm(value):
    return unicode_normalize("NFC", str(value).strip())


def collapses(values, mapping):
    values = {norm(x) for x in values} - {""}
    return len({mapping.get(x, x) for x in values}) < len(values)


def pair(test, pred, key="", label="label", truth="y_true", prediction="y_pred",
         mapping=None, fold="", use_test=False, pred_id=""):
    tc, tr, tl = test
    pc, pr, pl = pred
    mapping = {norm(k):norm(v) for k,v in (mapping or {}).items()}
    common = [k for k in ("id","sample_id") if k in tc and k in pc]
    key = key or (common[0] if len(common)==1 else "")
    pk = pred_id or key
    meta = dict(schema="alignment/1.0", test_rows=len(tr), prediction_rows=len(pr),
                test_location=tl, prediction_location=pl, sample_id=key or None,
                prediction_id=pk or None, counts={}, evidence=[], paired=0, verified=0,
                raw_equal=0, raw_different=0, encoding_equal=0, duplicate_lines=[],
                label_examples=[], affected_ids=0, labels_exist=False)
    def done(status,summary):
        return dict(meta,status=status,summary=summary)
    if not tr and not pr:
        return done("uncovered","测试集和预测表均为空。")
    if (not key or key not in tc or pk not in pc or key==label or pk in {truth,prediction}
        or (fold and (fold not in tc or fold not in pc or fold in {label,truth,prediction,key,pk}))):
        if len(tr)!=len(pr):
            return done("suspected",f"测试集 {len(tr)} 行，预测表 {len(pr)} 行，记录数不同，缺少可用的共同 ID 列。")
        return done("note",f"两表均有 {len(tr)} 行。请核实共同 ID 和折号，无法验证样本对应关系。")
    counts, groups, affected = Counter(), defaultdict(list), set()
    def flag(reason, token, left=None, right=None):
        if token:
            affected.add(token)
        counts[reason]+=1
        if len(groups[reason])<15:
            groups[reason].append(dict(issue=reason,test_line=left,prediction_line=right))
    def index(rows, col, side):
        out=defaultdict(list)
        for n,row in rows:
            token=(norm(row[fold]) if fold else "-",norm(row[col]))
            if not all(token):
                flag(side+" ID 为空",None,n if side=="测试" else None,n if side=="预测" else None)
            else:
                out[token].append((n,row))
        return out
    left,right=index(tr,key,"测试"),index(pr,pk,"预测")
    has_t=label in tc
    has_p=truth in pc
    meta["labels_exist"]=has_t and has_p
    a_set={norm(r[label]) for _,r in tr} if has_t else set()
    b_set={norm(r[truth]) for _,r in pr} if has_p else set()
    collapsed=collapses(a_set,mapping) or collapses(b_set,mapping)
    # A many-to-one map within either source destroys evidence of class identity.
    meta["collapsed"]=collapsed
    meta["class_counts"]={k:[len(v),len({mapping.get(x,x) for x in v})] for k,v in
                          (("test",a_set),("predictions",b_set))}
    for token in dict.fromkeys([*left,*right]):
        l,r=left.get(token,[]),right.get(token,[])
        ln=l[0][0] if l else None
        rn=r[0][0] if r else None
        if len(l)>1 or len(r)>1:
            if len(meta["duplicate_lines"])<15:
                meta["duplicate_lines"].append(dict(test=[n for n,_ in l[:15]],prediction=[n for n,_ in r[:15]]))
            for n,_ in l[1:]: flag("测试 ID 重复",token,n,rn)
            for n,_ in r[1:]: flag("预测 ID 重复",token,ln,n)
        if not r: flag("缺少预测",token,ln)
        if not l: flag("额外预测",token,None,rn)
        if len(l)!=1 or len(r)!=1: continue
        meta["paired"]+=1
        if not has_t or not (has_p or use_test): continue
        a=norm(l[0][1][label])
        b=norm(r[0][1][truth]) if has_p else a
        x,y=mapping.get(a,a),mapping.get(b,b)
        if not a or not b:
            flag("标签为空",token,ln,rn)
            continue
        if has_p:
            meta["raw_equal" if a==b else "raw_different"]+=1
        if a!=b and len(meta["label_examples"])<15:
            meta["label_examples"].append(dict(test_line=ln,prediction_line=rn,raw=[a,b],mapped=[x,y]))
        if x!=y or (a!=b and collapsed):
            flag("真实标签不一致",token,ln,rn)
        else:
            meta["encoding_equal"]+=int(a!=b)
            meta["verified"]+=1
    from itertools import zip_longest
    examples=[e for row in zip_longest(*groups.values()) for e in row if e][:15]
    meta.update(counts=dict(counts),affected_ids=len(affected),evidence=examples,
                truncated=sum(counts.values())>len(examples))
    if counts:
        return done("suspected",f"按 {key} 配对发现"+"、".join(f"{k} {v} 处" for k,v in counts.items())+"。")
    if collapsed:
        return done("note","类别发生合并，请确认新任务定义。保留原始标签核验结果。")
    if not meta["labels_exist"]:
        if has_t and use_test:
            meta["truth_source"]="test"
            return done("clear",f"{len(tr)} 条唯一配对，按人工确认使用测试集标签，预测表未提供独立真值。")
        return done("note",f"{meta['paired']} 个 ID 一一对应，缺少真实标签，请核对标签来源。")
    return done("clear",f"按 {key} 核对，{meta['verified']} 条测试记录均有唯一预测，真实标签按当前编码一致。")
