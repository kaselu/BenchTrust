"""Explicit user edits in a new in-memory archive. No model action can call these functions."""
import csv
import io
import json
import re
from hashlib import sha256
from pathlib import PurePosixPath
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from benchtrust.lineage_index import column_map
from benchtrust.project import decode, read_table, MAX_MEMBER
from .vault import Vault, require, parse, MAX_ZIP
from .reader import GUESS, TRUTH, sample_glossary

STAMP = "BenchTrust-edit.json"
TEXT = (".md",".txt",".log")


def info(v):
    if STAMP not in v.paths:
        return None
    try:
        if v._zip.getinfo(STAMP).file_size>1024:
            return None
        obj=parse(v._zip.read(STAMP))
        if (obj.get("format")=="benchtrust-edit-1" and len(obj)==5 and
                all(re.fullmatch("[a-f0-9]{64}",obj[k]) for k in ("base","parent")) and
                obj["operation"] in ("document","remove","prediction","reverse") and
                obj["target"] in set(v.runs)|set(v.docs)):
            return obj
    except (TypeError,ValueError,KeyError,AttributeError,RecursionError):
        return None


def choices(raw):
    v=Vault(raw)
    return dict(archive=v.archive,edited=info(v),runs=sorted(v.runs,key=lambda x:int(x[1:])),
                docs=[dict(id=k,role=d["role"],present=d["path"] in v.paths)
                      for k,d in v.docs.items() if PurePosixPath(d["path"]).suffix.lower() in TEXT])


def _doc(v,key):
    require(isinstance(key,str) and key in v.docs,"请选择目录中已有的文件编号。")
    p=v.docs[key]["path"]
    require(PurePosixPath(p).suffix.lower() in TEXT,"仅能编辑文本、Markdown 或日志文件。")
    require(p not in v.paths or v._zip.getinfo(p).file_size<=16384,"文书过长，请在原工程中修改。")
    return p


def _table(v,key):
    require(isinstance(key,str) and key in v.runs,"请选择目录中已有的测试。")
    v.compute([key])
    require(v.measured[key].get("n"),"这次测试的表格缺失或编号无法配对。请先补齐原表。")
    gold,pred=v.bindings[key]["paths"]
    require(pred.lower().endswith(".csv"),"编辑副本仅支持 CSV 预测表，请用原工程更新此格式。")
    truth=column_map(read_table(gold,v._zip.read(gold)),TRUTH)
    guesses=column_map(read_table(pred,v._zip.read(pred)),GUESS)
    return gold,pred,truth,guesses


def selection(raw,key,kind,page=0,wrong=False,query=""):
    v=Vault(raw)
    if kind=="document":
        p=_doc(v,key)
        text=decode(v._zip.read(p)) if p in v.paths else ""
        require(len(text.strip())<=500,"文书正文超过 500 字，请使用新的完整资料包。")
        return dict(text=text,present=p in v.paths,path=p)
    require(kind=="prediction" and type(page) is int and 0<=page<=10000 and
            type(wrong) is bool and isinstance(query,str) and len(query)<=160,"请重新选择要修改的记录。")
    _,p,truth,guesses=_table(v,key)
    ids=[k for k in sorted(truth) if (not wrong or truth[k]!=guesses[k]) and query in k]
    page=min(page,max(0,(len(ids)-1)//25))
    glossary=sample_glossary(v,key)
    return dict(path=p,page=page,count=len(ids),total=len(truth),labels=glossary.get("labels",{}),
                rows=[dict(id=k,truth=truth[k],prediction=guesses[k],example=glossary.get("examples",{}).get(k,""))
                      for k in ids[page*25:(page+1)*25]])


def _rewrite(v,key,action,q):
    gold,p,truth,guesses=_table(v,key)
    original=decode(v._zip.read(p))
    delim="\t" if "\t" in original.split("\n",1)[0] else ","
    try:
        records=list(csv.reader(io.StringIO(original,newline=""),delimiter=delim,strict=True))
    except csv.Error:
        require(False,"无法识别表格。请用原工程更新这份表。")
    header=[x.strip().lower() for x in records[0]]
    idcol,=[i for i,n in enumerate(header) if n in ("id","sample_id","样本id")]
    col,=[i for i,n in enumerate(header) if n in GUESS]
    rows=[r for r in records[1:] if r]
    require(all(len(r)==len(header) for r in rows),"请先修正列数不一致的行。")
    expected=dict(guesses)
    if action=="reverse":
        require(len(rows)>1,"只有一条记录，无法调换行序。")
        rows.reverse()
    else:
        k,value=q.get("id"),q.get("value")
        require(type(k) is str and k in guesses,"请先选择表中的记录。")
        require(type(value) is str and 0<len(value.strip())<=256 and
                not value.strip().startswith(("=","+","@","-")) and
                not re.search(r"[\x00-\x1f\x7f]",value),"请填入不含公式和控制字符的预测类别。")
        value=value.strip()
        require(guesses[k]!=value,"预测结果没有变化，请修改后再核对。")
        expected[k]=value
        for r in rows:
            if r[idcol].strip()==k:
                r[col]=value
    dest=io.StringIO(newline="")
    writer=csv.writer(dest,lineterminator="\n",delimiter=delim)
    writer.writerow(records[0])
    writer.writerows(rows)
    data=dest.getvalue().encode()
    require(len(data)<=MAX_MEMBER and column_map(read_table(p,data),GUESS)==expected,
            "变动范围与预期不符，已停止保存。")
    return p,data


def duplicate(raw,q):
    v=Vault(raw)
    require(q.get("archive")==v.archive,"当前资料已切换，请重新打开副本。")
    key,op=q.get("key"),q.get("action")
    require(isinstance(key,str) and op in ("document","remove","prediction","reverse"),"请选择修改方式。")
    stamp=info(v)
    require(all(p.casefold()!=STAMP.casefold() for p in v.paths) or stamp,
            "工程包含与编辑记录重名的文件，无法创建副本。")
    members={n:v._zip.read(n) for n in sorted(v.paths)}
    idx,=[n for n in members if n.lower().endswith(".btindex.json")]
    meta=parse(members[idx])
    if op in ("document","remove"):
        p=_doc(v,key)
        if op=="remove":
            require(p in members,"原资料里已经缺少这份文件。")
            del members[p]
        else:
            text=q.get("text")
            require(type(text) is str and 0<len(text.strip())<=500 and "\x00" not in text,
                    "请输入 1 至 500 字原文。若要移除文件，请使用移除选项。")
            require(p not in members or decode(members[p]).strip()!=text.strip(),"文件原文没有变化。")
            members[p]=text.encode()
    else:
        p,data=_rewrite(v,key,op,q)
        old=v.runs[key][1]
        refs=sum(x.count(old) for x in v.runs.values())
        if refs>1:
            # Several runs may point to byte-identical predictions. Isolate the selected run.
            unique="edited/"+key+"-"+sha256(data).hexdigest()[:16]+".csv"
            if unique not in members:
                require(len(meta["tables"])<50,"表格数量已达上限，无法单独保存这份预测。")
                meta["tables"].append(unique)
            else:
                require(members[unique]==data and unique in meta["tables"],"副本路径与原资料冲突。")
            p=unique
        members[p]=data
        meta["runs"][key][1]=sha256(data).hexdigest()
        members[idx]=json.dumps(meta,ensure_ascii=False,separators=(",",":")).encode()
    members[STAMP]=json.dumps(dict(format="benchtrust-edit-1",parent=v.archive,
                              base=stamp["base"] if stamp else v.archive,operation=op,target=key)).encode()
    buffer=io.BytesIO()
    with ZipFile(buffer,"w") as z:
        for p,body in members.items():
            z.writestr(ZipInfo(p),body,compress_type=ZIP_DEFLATED)
    bits=buffer.getvalue()
    require(len(bits)<=MAX_ZIP,"副本超过 20 MiB，请减少无关附件。")
    new=Vault(bits)
    if op in ("prediction","reverse"):
        new.compute([key])
        require(new.measured[key].get("n")==v.measured[key]["n"],"新表无法按原编号核对，已停止。")
    return bits
