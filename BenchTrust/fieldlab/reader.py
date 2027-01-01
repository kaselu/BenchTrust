"""User-facing import and inspection only. No change to model decisions or local scoring."""
import csv
import io
import json
import re
from hashlib import sha256
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
from benchtrust.project import decode, read_table
from benchtrust.lineage_index import column_map
from .vault import Vault, require, MAX_ZIP
from .workspace import ROOT, verify_product, presentation
from .ledger import load

SAMPLES = ROOT / "演示资料"
MANIFEST_HASH = "3914c94dd4581d6e18b12d7f2cd8b9259a531e84c23190246e11b5907e7176f8"
TRUTH = {"label", "y_true", "truth", "target", "真实值"}
GUESS = {"prediction", "y_pred", "pred", "预测值"}


def demo(key, group="C"):
    index = (SAMPLES / "核验清单.json").read_bytes()
    require(sha256(index).hexdigest() == MANIFEST_HASH, "示例清单有变化，请重新解压。")
    manifest = json.loads(index)
    require(isinstance(key, str) and key in manifest and group in ("A", "B", "C"), "请选择已有示例。")
    raw = (SAMPLES / (key + ".zip")).read_bytes()
    report = load(SAMPLES / (key + "-" + group + ".json"))
    require(sha256(raw).hexdigest() == manifest[key]["archive"] and
            report.get("arm") == group and report.get("digest") == manifest[key][group], "示例材料与报告不配套。")
    return raw, verify_product(raw, report)


def comparison(key):
    rows = []
    for arm in ("A", "B", "C"):
        raw, r = demo(key, arm)
        rows.append(dict(arm=arm, report=r, view=presentation(raw, r)))
    return dict(rows=rows)


def roles(raw):
    v = Vault(raw)
    return {k: d["role"] for k, d in v.docs.items()}


def sample_glossary(v,key):
    """Synthetic labels only for the example archive or its edits, with the same answer table."""
    source=SAMPLES/"示例留言.json"
    if not source.is_file():
        return {}
    data=load(source)
    if data.get("archive")==v.archive:
        return data
    from .copies import info
    if (info(v) or {}).get("base")!=data.get("archive"):
        return {}
    manifest=(SAMPLES/"核验清单.json").read_bytes()
    if sha256(manifest).hexdigest()!=MANIFEST_HASH:
        return {}
    for sample,item in json.loads(manifest).items():
        if item["archive"]==data.get("archive"):
            original=(SAMPLES/(sample+".zip")).read_bytes()
            if sha256(original).hexdigest()==data["archive"]:
                baseline=Vault(original)
                if key in baseline.runs and baseline.runs[key][0]==v.runs[key][0]:
                    return data
    return {}


def rows(raw, report, errors=True, page=0):
    """Display only the approved pair after re-verifying the original report and its counts."""
    require(type(page) is int and 0 <= page <= 10000 and type(errors) is bool, "请重新选择页码。")
    verify_product(raw, report)
    r = report["result"]
    a = r.get("answer") or {}
    require(presentation(raw, report).get("deliverable") and a.get("counts", {}).get("n"),
            "还没确认采用哪次测试，暂时不能显示表格。")
    key = a["run"]
    v = Vault(raw)
    v.compute([key])
    require(v.bindings.get(key) == r.get("bindings", {}).get(key) and v.measured[key] == a["counts"],
            "原表与报告不一致，请使用生成报告时的资料。")
    p, q = v.bindings[key]["paths"]
    gold_table, prediction_table = (read_table(path, v._zip.read(path)) for path in (p,q))
    target = column_map(gold_table, TRUTH)
    predicted = column_map(prediction_table, GUESS)
    require(target and target.keys() == predicted.keys(), "两张表里的编号不一致。")
    ids = sorted(k for k, value in target.items() if not errors or value != predicted[k])
    # A display-only glossary is permitted for this team's archived, synthetic dataset.
    glossary = sample_glossary(v,key)
    page_size = 10
    page = min(page, max(0, (len(ids) - 1) // page_size))
    data = []
    for k in ids[page * page_size:(page + 1) * page_size]:
        data.append(dict(id=k, truth=target[k], prediction=predicted[k], correct=target[k] == predicted[k],
                         example=glossary.get("examples", {}).get(k, "")))
    selected = {item["id"] for item in data}
    def at(table):
        fields, entries, _ = table
        key, = (name for name in fields if name.lower() in {"id", "sample_id", "样本id"})
        return {record[key].strip(): line for line,record in entries if record[key].strip() in selected}
    left, right = at(gold_table), at(prediction_table)
    locations = [[left[item["id"]],right[item["id"]]] for item in data]
    return dict(rows=data, total=len(ids), count=len(target), page=page, pageSize=page_size,
                errors=errors, names=glossary.get("labels", {}), locations=locations,
                line_units=[gold_table[2],prediction_table[2]])


def verify_receipt(computed, text):
    """Match every field of a prior receipt against a fresh exact-table recomputation."""
    from .vault import parse
    from benchtrust.project import InputError
    require(isinstance(text,str) and 0 < len(text) <= 524288, "请提供一个有效的补表回执。")
    try:
        saved = parse(text.encode("utf-8"))
        def encode(value):
            return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",",":"))
        require(isinstance(saved,dict) and saved.get("schema")=="B36-exact-tables","请选择补表时下载的回执。")
        require(saved.get("parent")==computed["parent"] and saved.get("archive")==computed["archive"],
                "回执与当前任务不匹配。请核对补表前的资料包和记录。")
        require(encode(saved)==encode(computed), "回执内容与重新计算的结果不一致。")
    except InputError:
        raise
    except (TypeError,ValueError,RecursionError,UnicodeError):
        raise InputError("无法解析补表回执，请使用原始文件。") from None


def short_result(raw, document):
    """Summarise a previously verified report without promoting a historical result."""
    view = presentation(raw, document)
    a = document["result"].get("answer") or {}
    c = a.get("counts") or {}
    if view.get("deliverable") and c.get("n"):
        return f"采用 {a['run'][1:]} 号测试，{c['correct']}/{c['n']} 条正确（{c['percent']:g}%）。"
    if view.get("legacy"):
        return "历史记录，仅供复查。"
    return {"files":"缺少表格，尚未算分。", "missing":"还需要对应的确认文件。",
            "clarification":"仍有事项需要签发人确认。", "conflict":"确认文件相互矛盾。",
            "no_authority":"原授权已撤销，需要新的批准。"}.get(a.get("issue"),"尚未确定可以采用的测试。")


def table_difference(old_raw, old, new_raw, new):
    """Compare only two verified, deliverable results. Never open unrelated runs."""
    pairs = []
    for raw, document in ((old_raw,old),(new_raw,new)):
        verify_product(raw,document)
        if not presentation(raw,document).get("deliverable"):
            return {"status":"unavailable"}
        r = document["result"]
        a = r["answer"]
        pairs.append((r["scope"],a["run"],a["counts"],r["bindings"][a["run"]]))
    (scope1,key1,before,bt),(scope2,key2,after,at) = pairs
    if scope1 != scope2:
        return {"status":"scope"}
    if key1 != key2:
        return {"status":"run","old":key1,"new":key2}
    if bt["sha256"] == at["sha256"]:
        return {"status":"unchanged"}
    def values(raw, binding, index):
        v = Vault(raw)
        path = binding["paths"][index]
        bits = v._zip.read(path)
        require(sha256(bits).hexdigest()==binding["sha256"][index],"表格与记录不匹配，无法对比。")
        return column_map(read_table(path,bits), TRUTH if index==0 else GUESS)
    if bt["sha256"][0]!=at["sha256"][0]:
        a,b = values(old_raw,bt,0),values(new_raw,at,0)
        if a.keys()!=b.keys():
            return {"status":"population","added":len(b.keys()-a.keys()),"removed":len(a.keys()-b.keys())}
        if a!=b:
            return {"status":"labels"}
        del a,b
    a,b = values(old_raw,bt,1),values(new_raw,at,1)
    require(a.keys()==b.keys(),"样本范围变化，请分别核对两份报告。")
    diff = sorted(i for i in a if a[i]!=b[i])
    return {"status":"predictions","count":len(diff),"ids":diff[:10],
            "before":before["correct"],"after":after["correct"],"n":before["n"]}


def as_csv(text, expected):
    """Normalize two pasted columns for the existing input format. Preserve the user's cell values."""
    require(isinstance(text, str) and 0 < len(text) <= 1100000, "请粘贴两列表格，每张不超过 110 万个字符。")
    text = text.removeprefix("\ufeff").strip("\r\n")
    mark = "\t" if "\t" in text.split("\n")[0] else ","
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=mark, strict=True)
        header = [s.strip().lower() for s in next(reader, [])]
        aliases = (TRUTH | {"正确分类", "标准答案", "应转给", "正确去向"}) if expected else (GUESS | {"模型预测", "预测结果", "实际转给", "系统结果"})
        require(len(header) == 2 and header[0] in {"id","编号","样本编号","sample_id","样本id"} and header[1] in aliases,
                "请保留第一行表头，按示例从表格复制两列。" + ("标准答案表需要“编号、标准答案”。" if expected else "测试结果表需要“编号、预测结果”。"))
        seen = set()
        buf = io.StringIO(newline="")
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["id", "label" if expected else "prediction"])
        for i, row in enumerate(reader, 2):
            if not row:
                continue
            require(len(row) == 2 and all(c.strip() for c in row), f"第 {i} 行缺少编号或分类，或列数不对。")
            k, value = (s.strip() for s in row)
            require(k not in seen, f"第 {i} 行编号“{k[:36]}”重复，请保留一条或更正编号。")
            require(len(seen) < 100000 and len(k) <= 160 and len(value) <= 256, "表格行数、编号或分类文字过长。")
            require(not any(s.startswith(("=", "+", "@")) or "\x00" in s or "\n" in s or "\r" in s for s in (k, value)),
                    f"第 {i} 行含公式或控制字符。请粘贴纯文本。")
            seen.add(k)
            writer.writerow([k, value])
        require(seen, "只有表头，还没有要核对的数据。")
        return buf.getvalue().encode("utf-8"), seen
    except csv.Error:
        require(False, "请检查表格中的引号、分隔符和换行。")


def prepare(q):
    """Build a ZIP from a short original decision and 1–3 tabular predictions. No decision inferred."""
    scope = q.get("scope")
    note = q.get("note")
    predictions = q.get("predictions")
    require(scope in ("acceptance", "release", "regression"), "请选择报告用途。")
    require(isinstance(note, str) and 0 < len(note.strip()) <= 500 and "\x00" not in note,
            "请贴入一份不超过 500 字的确认原文。")
    require(type(predictions) is list and 1 <= len(predictions) <= 3, "请提供一到三张预测表。")
    from benchtrust.project import InputError
    try:
        target, ids = as_csv(q.get("truth"), True)
    except InputError as e:
        raise InputError("标准答案表，"+str(e)) from None
    files = {"approval.txt": note.encode("utf-8"), "truth.csv": target}
    index = {"documents": {"D1": {"role":"order","path":"approval.txt","scope":scope,"seq":1}},
             "tables":["truth.csv"], "runs":{}}
    for row in predictions:
        require(isinstance(row, dict), "请核对测试编号。")
        num = row.get("number")
        require(type(num) is int and 1 <= num <= 99, "测试编号应为 1 到 99 的整数。")
        run = "R" + str(num)
        require(run not in index["runs"], "两份测试的编号相同，请检查。")
        try:
            data, seen = as_csv(row.get("text"), False)
        except InputError as e:
            raise InputError(f"{num} 号预测表，"+str(e)) from None
        if seen!=ids:
            def short(values):
                return "、".join(k[:18] for k in sorted(values)[:3])
            desc=(f"缺少 {len(ids-seen)} 个，例如 {short(ids-seen)}。" if ids-seen else "")
            desc+=(f"多出 {len(seen-ids)} 个，例如 {short(seen-ids)}。" if seen-ids else "")
            raise InputError(f"{num} 号预测表与标准答案的编号不一致。"+desc+"请检查前导零和缺漏行。")
        name = "test-" + run + ".csv"
        files[name] = data
        index["tables"].append(name)
        index["runs"][run] = [sha256(target).hexdigest(), sha256(data).hexdigest()]
    require(any(re.search(r"(?<![A-Za-z0-9])"+k+r"(?![A-Za-z0-9])", note) for k in index["runs"]),
            "确认文件中未找到对应的测试编号。请核对原文件和表格的编号，例如 R2 代表 2 号测试。不要自行改写批准内容。")
    files["public.btindex.json"] = json.dumps(index, ensure_ascii=False).encode("utf-8")
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for path, data in files.items():
            z.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED)
    raw = buf.getvalue()
    require(len(raw) <= MAX_ZIP, "资料包过大。")
    Vault(raw)
    return raw, len(ids)


def import_summary(raw,q):
    """Show the user's actual headers and category vocabulary before running."""
    v=Vault(raw)
    def label(text):
        line=text.removeprefix("\ufeff").strip("\r\n").splitlines()[0]
        return [x.strip()[:40] for x in next(csv.reader([line],delimiter="\t" if "\t" in line else ","))]
    def values(name,aliases):
        return column_map(read_table(name,v._zip.read(name)),aliases)
    truth=values("truth.csv",TRUTH)
    labels=set(truth.values())
    rows=[]
    for item in q["predictions"]:
        key="R"+str(item["number"])
        pred=values("test-"+key+".csv",GUESS)
        extra=sorted(set(pred.values())-labels)
        rows.append(dict(run=key,fields=label(item["text"]),unseen=[x[:48] for x in extra[:4]],
                         disjoint=labels.isdisjoint(pred.values()),n=len(pred)))
    return dict(truth=label(q["truth"]),example=next(iter(truth)),rows=rows)
