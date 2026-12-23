"""Local calculations. The planner cannot provide scores or alter source rows."""
from fractions import Fraction
from .project import InputError
from .claims import ratio


def verify(s):
    if not s.comparison:
        scores={}
        names=[rid for rid,_,_ in s.runs.values()]
        if len(names)!=len(set(names)):
            raise InputError("重复运行编号，无法唯一归属。")
        for h,(rid,t,p) in s.runs.items():
            if not t or not p or t==p:
                s.gaps.append(rid+" 缺少唯一双指纹")
                continue
            try:
                s.calculate("recompute",h)
            except InputError as exc:
                s.gaps.append(str(exc))
                continue
            row=s.scores[h]
            if row["aligned"] and row["verified"] and row["f1"] is not None:
                scores[rid]=row["f1"]
        return {"F":scores}
    c=s.comparison
    for role in ("previous","current"):
        c.run(s,"validate_run",role)
    c.run(s,"join_keys","")
    if not c.rows or c.data["conflicts"]:
        raise InputError("共同样本为空或真值冲突，请核对清册。")
    c.run(s,"group_pairs","")
    c.run(s,"inspect_flips","")
    groups=c.data["groups"]
    if len(groups)!=2 or any(not k.strip() for k in groups):
        raise InputError("当前签单需要两个有效站点。")
    return {"G":dict(order=list(groups),counts=[g["count"] for g in groups.values()])}


def exact_delta(c,weights):
    weights=ratio(weights)
    groups=list(c.data["groups"].values())
    return sum(w*Fraction(g["improved"]-g["regressed"],g["count"])
              for w,g in zip(weights,groups))*100/sum(weights)


def measure(c,weights):
    weights=ratio(weights)
    groups=list(c.data["groups"].values())
    delta=exact_delta(c,weights)
    return dict(weights=weights,counts=[g["count"] for g in groups],delta_pp=round(float(delta),8))
