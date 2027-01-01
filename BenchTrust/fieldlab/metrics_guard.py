"""User-facing hand-off to the bundled Evidence Guard. No model, file writes or outbound data."""
import importlib
import importlib.machinery
import importlib.util
import math
import sys
from fractions import Fraction
from threading import Lock

from benchtrust.lineage_index import column_map
from benchtrust.project import InputError, read_table
from .reader import GUESS, TRUTH
from .vault import Vault, require
from .workspace import ROOT, presentation, verify_product

_PACKAGE = "_benchtrust_guard_tools"
_TOOLS = ROOT / "plugins/benchtrust-evidence-guard/tools"
_loader = Lock()


def _engine():
    # Pin the package path to the installed application, never a user archive.
    with _loader:
        require((_TOOLS/"engine.py").is_file(),"未找到随附的复算插件。请恢复 plugins 文件夹。")
        if _PACKAGE not in sys.modules:
            spec=importlib.machinery.ModuleSpec(_PACKAGE,loader=None,is_package=True)
            spec.submodule_search_locations=[str(_TOOLS)]
            sys.modules[_PACKAGE]=importlib.util.module_from_spec(spec)
        return importlib.import_module(_PACKAGE+".engine").check


def _verify(raw,report,claim):
    verify_product(raw,report)
    view=presentation(raw,report)
    require(view.get("deliverable"),"还没有确认可以采用的成绩，暂时不能复查指标。")
    r=report["result"]
    comp=view.get("comparison")
    keys=[comp["base"],comp["candidate"]] if comp else [r["answer"]["run"]]
    v=Vault(raw)
    v.compute(keys)
    engine=_engine()
    out=dict(available=True,scores=[],claims=[],ok=True)
    ratios=[]
    for key in keys:
        m=v.measured[key]
        require(m.get("n") and m==r["measured"].get(key) and v.bindings[key]==r["bindings"].get(key),
                "原表或计算值与留存记录不一致，请用原资料包复查。")
        require(m["n"]<=20000,"插件支持最多 2 万条记录。本次只保留工作台的复算结果。")
        g,p=v.bindings[key]["paths"]
        labels=column_map(read_table(g,v._zip.read(g)),TRUTH)
        predictions=column_map(read_table(p,v._zip.read(p)),GUESS)
        data=dict(truth=[dict(id=i,label=a) for i,a in labels.items()],
                  predictions=[dict(id=i,prediction=a) for i,a in predictions.items()])
        expected=float(Fraction(m["exact_percent"])/100)
        checked=engine("recalculate_metrics",dict(data=data,expected=dict(accuracy=expected)))
        require(checked["status"]=="pass" or any(i.get("code")=="METRIC_MISMATCH" for i in checked["issues"]),
                "本次表格超出插件的输入范围。可在原表中继续核对。")
        actual=checked["computed_value"]["accuracy"]
        ratios.append(actual)
        match=checked["status"]=="pass" and all(checked["counts"][k]==m[k] for k in ("n","correct"))
        out["scores"].append(dict(run=key,percent=round(actual*100,8),correct=checked["counts"]["correct"],
                                  n=checked["counts"]["n"],matches=match,input_sha256=checked["input_sha256"]))
        out["ok"] &= match
    if comp:
        tests=[dict(metric="percentage_points",value=float(Fraction(comp["pp"])))]
        if comp["relative_percent"] is not None:
            tests.append(dict(metric="relative_percent",value=float(Fraction(comp["relative_percent"]))))
        if claim is not None:
            require(type(claim) is dict and set(claim)=={"metric","value"} and
                    claim["metric"] in ("percentage_points","relative_percent") and
                    type(claim["value"]) in (int,float) and math.isfinite(claim["value"]) and
                    abs(claim["value"])<=1e8,"请填入有限的增幅和对应单位。")
            tests=[claim]
        for t in tests:
            test=engine("evaluate_claim",dict(claim=dict(t,source="tested"),
                        evidence=[dict(id="tested",data=dict(before=ratios[0],after=ratios[1]))]))
            code=next((x["code"] for x in test.get("issues",[])),None)
            require(test["status"]=="pass" or code in ("METRIC_MISMATCH","ZERO_DENOMINATOR"),
                    "插件未能复核增幅。请检查精度和基数。")
            value=(test.get("computed_value") or {}).get(t["metric"])
            out["claims"].append(dict(t,actual=value,code=code,matches=test["status"]=="pass",
                                      input_sha256=test["input_sha256"]))
            out["ok"] &= test["status"]=="pass"
    else:
        require(claim is None,"这份报告只采用了一次测试，没有两次测量供比较。")
    return out


def review(raw,report,claim=None):
    try:
        return _verify(raw,report,claim)
    except InputError as exc:
        return dict(available=False,ok=False,message=str(exc)[:128])
    except (ImportError,AttributeError,TypeError,KeyError,ValueError,OverflowError,OSError):
        return dict(available=False,ok=False,message="复算插件暂不可用。请检查插件目录与版本。")
