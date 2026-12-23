"""Read-only classification audit for small CSV bundles and indexed experiments."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from html import escape
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, BadZipFile
import argparse, csv, io, json, re, stat, sys, unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rules import assess

LIMIT = 1024 * 1024
SCOPES = ("acceptance", "release", "regression")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSON 存在重复键")
    return obj


def text(value):
    return unicodedata.normalize("NFC", value.strip())


def decode(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("gb18030")


def index_table(raw, role):
    rows = csv.reader(io.StringIO(decode(raw), newline=""), strict=True)
    head = [text(c).lower() for c in next(rows, [])]
    require(1 <= len(head) <= 200 and all(head) and len(head) == len(set(head)), "表头为空或重名")
    def column(options, required=True):
        hits = [i for i, name in enumerate(head) if name in options]
        require(len(hits) == 1 or (not hits and not required), f"{role} 的列不明确，请检查 ID 和标签列")
        return hits[0] if hits else None
    ident = column({"id", "sample_id", "样本id"})
    truth = {"label", "y_true", "truth", "target", "真实值"}
    pred = {"prediction", "y_pred", "pred", "预测值"}
    value = None if role == "train" else column(truth if role == "test" else pred)
    other = column(truth, False) if role == "pred" else None
    data, labels = {}, {}
    for row in rows:
        if not row:
            continue
        require(len(row) == len(head) and len(data) < 100000, f"{role} 第 {rows.line_num} 行列数有误或超限")
        key = text(row[ident])
        require(key and key not in data, f"{role} 第 {rows.line_num} 行 ID 重复或为空")
        data[key] = text(row[value]) if value is not None else "-"
        require(data[key], f"{role} 第 {rows.line_num} 行标签或预测为空")
        if other is not None:
            labels[key] = text(row[other])
    require(data, "输入表没有数据")
    return data, labels


def metrics(left, right):
    actual, _ = index_table(left, "test")
    guess, embedded = index_table(right, "pred")
    require(actual.keys() == guess.keys(), f"缺少预测 {len(actual.keys()-guess.keys())} 条，多余预测 {len(guess.keys()-actual.keys())} 条")
    require(not embedded or embedded == actual, "预测表内的真值与测试表不一致")
    hits = Counter(y for i, y in actual.items() if guess[i] == y)
    support = Counter(actual.values()) + Counter(guess.values())
    acc = Fraction(sum(hits.values()), len(actual))
    f1 = sum(Fraction(2*hits[y], support[y]) for y in support) / len(support)
    return dict(correct=sum(hits.values()), n=len(actual), exact_percent=str(100*acc),
                accuracy_pct=round(100*float(acc), 6), macro_f1=round(float(f1), 8),
                classes=len(support)), actual.keys()


def digest(raw):
    return sha256(raw).hexdigest()


def safe_members(z):
    infos = z.infolist()
    require(len(infos) <= 120 and sum(x.file_size for x in infos) <= 50*LIMIT, "文件数量或展开大小超过限制")
    seen = set()
    for i in infos:
        name = i.orig_filename
        require(0 < len(name) <= 250 and not i.flag_bits & 1 and not stat.S_ISLNK(i.external_attr >> 16)
                and i.file_size <= 12*LIMIT and not any(ch in name for ch in ("\\", ":", "\0"))
                and all(k not in ("", ".", "..") for k in name.rstrip("/").split("/"))
                and name.casefold() not in seen, "不安全的 ZIP 路径、重名、链接、加密或超大成员")
        seen.add(name.casefold())
    return {i.filename for i in infos if not i.is_dir()}


def ordinary(z, names, result):
    def locate(choices, optional=False):
        found = sorted(n for n in names if PurePosixPath(n).name.lower() in choices)
        require(len(found)==1 or (not found and optional), "需提供名称唯一的 test.csv、predictions.csv 和可选的 train.csv")
        return found[0] if found else None
    left, right = locate({"test.csv"}), locate({"predictions.csv", "pred.csv"})
    train = locate({"train.csv"}, True)
    x, y = z.read(left), z.read(right)
    scores, keys = metrics(x, y)
    result.update(mode="tables", sources=[dict(role=role, sha256=digest(blob)) for role,blob in (("test",x),("pred",y))])
    if train is not None:
        data = z.read(train)
        train_ids, _ = index_table(data, "train")
        result["sources"].append(dict(role="train",sha256=digest(data)))
        result["split_overlap"] = len(train_ids.keys() & keys)
    if result["split_overlap"]:
        result.update(status="review", reason="训练和测试 ID 有交集，复算值仅供排查，需核对数据划分。", diagnostic=scores)
    else:
        result.update(status="recomputed", reason="唯一 ID 已配对，已复算测试表上的分类指标。", metrics=scores)


def note(raw, filename):
    require(len(raw) <= 16384, "文书过大")
    body = decode(raw)
    suffix = PurePosixPath(filename).suffix.lower()
    require(suffix in (".txt", ".md", ".log", ".csv", ".json", ".jsonl"), "该文书格式需要人工检查")
    if suffix in (".json", ".jsonl"):
        parts = [body] if suffix==".json" else [x for x in body.splitlines() if x.strip()]
        rows = [json.loads(x, object_pairs_hook=unique) for x in parts]
        require(all(isinstance(r,dict) and set(r)=={"note"} and isinstance(r["note"],str) for r in rows), "文书 JSON 格式错误")
        body = "\n".join(r["note"] for r in rows)
    require(0 < len(body.strip()) <= 500, "文书为空或超出 500 字")
    return body.strip()


class Evidence:
    def __init__(self, meta):
        self.v = self
        self.docs, self.runs = meta["documents"], meta["runs"]
        self.opened, self.measured, self.absent = {}, {}, set()
        require(isinstance(self.docs,dict) and 0<len(self.docs)<=36 and isinstance(self.runs,dict) and 0<len(self.runs)<=20, "目录规模有误")
        used = set()
        for k,d in self.docs.items():
            require(re.fullmatch(r"(?!R\d+$)[A-Z]{1,3}\d{1,4}",k) and d["scope"] in (*SCOPES,"all")
                    and type(d["seq"]) is int and 0 <= d["seq"] <= 99999999 and isinstance(d["path"],str)
                    and d["path"].casefold() not in used and d["role"] in
                    ("order","memo","annex","receipt","review","seal","log","check","change","record"),"文书目录无效")
            used.add(d["path"].casefold())
        for k,pair in self.runs.items():
            require(re.fullmatch(r"R[1-9]\d?",k) and isinstance(pair,list) and len(pair)==2 and len(set(pair))==2
                    and all(re.fullmatch(r"[a-f0-9]{64}",h) for h in pair), "底表指纹无效")
        tables = meta["tables"]
        require(isinstance(tables,list) and len(tables)<=50 and len(set(tables))==len(tables)
                and all(isinstance(t,str) and t.lower().endswith(".csv") and t.casefold() not in used for t in tables),"仅支持独立的 CSV 底表")

    def heads(self, scope):
        orders = {k:v["seq"] for k,v in self.docs.items() if v["role"]=="order" and v["scope"] in (scope,"all")}
        return [k for k in orders if orders[k]==max(orders.values())]


def indexed(z, names, manifest, scope, result):
    result.update(mode="indexed", scope=scope, evidence=[], sources=[])
    require(scope in SCOPES, "索引工程需要指定 --scope acceptance、release 或 regression")
    require(z.getinfo(manifest).file_size<48000,"目录文件过大")
    meta=json.loads(decode(z.read(manifest)),object_pairs_hook=unique)
    b=Evidence(meta)
    paths={}
    def measure(rid):
        if rid in b.measured:
            return
        require(len(b.measured)<3 and rid in b.runs,"需要额外的运行或未知运行")
        if not paths:
            for name in meta["tables"]:
                require(name in names,"目录声明的表格缺失")
                paths[digest(z.read(name))]=name
        a,c=b.runs[rid]
        require(a in paths and c in paths,"缺少指纹匹配的原始底表")
        b.measured[rid],_=metrics(z.read(paths[a]),z.read(paths[c]))
        result["sources"].append(dict(run=rid,test_sha256=a,prediction_sha256=c))
    for _ in range(6):
        f=assess(b,scope)
        if f.need:
            k=f.need[0]
            require(len(b.opened)+len(b.absent)<3,"三份文书用尽，需人工核对其余凭据")
            path=b.docs[k]["path"]
            if path not in names:
                b.absent.add(k)
                continue
            require(z.getinfo(path).file_size<=16384,"文书超过限制")
            data=z.read(path)
            b.opened[k]=note(data,path)
            result["evidence"].append(dict(id=k,sha256=digest(data),role=b.docs[k]["role"]))
            continue
        if f.calculate and not all(k in b.measured for k in f.calculate):
            for k in f.calculate:
                measure(k)
            continue
        if f.status!="supported":
            result.update(status="review",reason=f.reason,issue=f.status,refs=f.refs)
            return
        measure(f.run)
        result.update(status="recomputed",run=f.run,reason=f.reason,metrics=b.measured[f.run],
                      references=f.cite, comparison=f.comparison)
        return
    raise ValueError("可用证据不足，请人工核对")


def audit(raw, scope=None):
    require(0 < len(raw) <= 20*LIMIT,"ZIP 大小须在 20 MiB 内")
    result=dict(schema="benchtrust-audit/2.0", archive_sha256=digest(raw), split_overlap=None,
                authorization="人工复核", evaluation_scope="按唯一 ID 配对的测试样本。宏 F1 按真实或预测出现的类别等权平均。")
    with ZipFile(io.BytesIO(raw)) as z:
        names=safe_members(z)
        indexes=[p for p in names if p.lower().endswith(".btindex.json")]
        require(len(indexes)<=1,"仅允许一份公开目录")
        try:
            if indexes:
                indexed(z,names,indexes[0],scope,result)
            else:
                ordinary(z,names,result)
        except ValueError as e:
            result.update(status="review",reason=str(e))
    return result


def html_report(r):
    m=r.get("metrics") or r.get("diagnostic")
    title="已复算，签批待人核对" if r["status"]=="recomputed" else "请先补证或核查"
    metric=""
    if m:
        metric=("<h2>"+("仅供排查" if "diagnostic" in r else "复算值")+"</h2>"
                f"<p>{m['correct']} / {m['n']} 条正确，准确率 {m['accuracy_pct']}%，宏 F1 为 {m['macro_f1']}。</p>")
    overlap="未检查训练集交集" if r["split_overlap"] is None else f"训练与测试 ID 交集为 {r['split_overlap']} 条"
    docs=" → ".join(v["id"] for v in r.get("evidence",[]))
    run=("，候选运行 "+r["run"]) if r.get("run") else ""
    return ("<!DOCTYPE html><html lang='zh-CN'><meta charset='utf-8'><title>实验复核</title>"
            "<style>body{max-width:800px;margin:6vh auto;padding:0 24px;font:17px/1.7 system-ui;color:#19332f}h1,h2{color:#08634e}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef6f3;padding:18px}</style>"
            f"<body><small>BenchTrust / Astra</small><h1>{title}</h1><p>{escape(r['reason'])}</p>"
            + (f"<p>文书顺序　{escape(docs+run)}</p>" if docs else "")+metric
            +f"<p>{overlap}。{escape(r['evaluation_scope'])}</p><p>本结果仅核查所提供的文件。签批效力、数据来源和划分策略须人工复核。</p>"
            +f"<details><summary>证据编号、指纹与复算口径</summary><pre>{escape(json.dumps(r,ensure_ascii=False,indent=2))}</pre></details></body></html>")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--scope",choices=SCOPES)
    args=ap.parse_args()
    try:
        with args.project.open("rb") as fp:
            r=audit(fp.read(20*LIMIT+1),args.scope)
        s=json.dumps(r,ensure_ascii=False,indent=2)
        args.output.mkdir(parents=True,exist_ok=True)
        outputs=[args.output/"audit.json",args.output/"audit.html"]
        require(not any(p.exists() for p in outputs),"报告已存在，请改用新的输出目录")
        for p,content in zip(outputs,[s,html_report(r)]):
            with p.open("x",encoding="utf8") as f:
                f.write(content)
        print(s)
        return int(r["status"]!="recomputed")
    except (ValueError,TypeError,KeyError,OSError,BadZipFile,RuntimeError,RecursionError,csv.Error,AttributeError,IndexError) as exc:
        ap.error(str(exc) if type(exc) is ValueError else "无法安全读取输入或写入结果，请检查 ZIP 及文件格式")


if __name__=="__main__":
    raise SystemExit(main())
