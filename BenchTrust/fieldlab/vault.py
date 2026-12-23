"""Lazy engineering archive. Only the separate public catalog is read at construction."""
from fractions import Fraction
from hashlib import sha256
from pathlib import PurePosixPath
from zipfile import ZipFile, BadZipFile
import io,json,re,stat
from benchtrust.project import decode,read_table,InputError,MAX_ZIP,MAX_TOTAL,MAX_MEMBER
from benchtrust.lineage_index import column_map,SEC,SCOPES

ROLES=("order","memo","annex","receipt","review","seal","log","check","change","record")
DOC=re.compile(r"(?!R\d+$)[A-Z]{1,3}[0-9]{1,4}")
RUN=re.compile(r"R[1-9]\d?")
FILETYPES={".txt",".md",".json",".jsonl",".log",".csv",".xlsx"}

def require(test,msg):
    if not test:
        raise InputError(msg)

def number(m):
    x=Fraction(100*m["correct"],m["n"])
    return {"percent":round(float(x),8),"exact_percent":str(x)}

def find_tags(text):
    return set(re.findall(r"(?<![A-Za-z0-9])[A-Z]{1,3}\d{1,4}(?![A-Za-z0-9])",text))

def parse(raw):
    def checked(pairs):
        if len(dict(pairs))!=len(pairs):
            raise InputError("JSON 键重复")
        return dict(pairs)
    return json.loads(decode(raw),object_pairs_hook=checked)

def sheet(raw):
    # No formulas, external links, macros or unbounded workbooks.
    with ZipFile(io.BytesIO(raw)) as f:
        files=f.infolist()
        require(len(files)<=100 and sum(x.file_size for x in files)<=4*1024**2,"Excel 展开超限")
        require(not any("externalLinks" in x.filename or x.filename.endswith(".bin") for x in files),"Excel 含外部链接或宏")
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise InputError("此环境未安装 openpyxl，请导出 CSV。") from None
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    try:
        require(len(book.worksheets)==1,"Excel 需单工作表，请导出必要页。")
        ws=book.worksheets[0]
        require((ws.max_column or 1)<=12 and (ws.max_row or 1)<=64,"Excel 文书最多 64 行 12 列")
        lines=[]
        for row in ws.iter_rows(max_row=64,max_col=12):
            for c in row:
                if c.value is None:continue
                require(c.data_type!="f","文书不执行公式")
                lines.append(c.coordinate+" "+str(c.value))
        return "\n".join(lines),ws.title
    finally:
        book.close()

class Vault:
    def __init__(self,raw,limit=3,calculations=3):
        require(len(raw)<=MAX_ZIP,"ZIP 超过 20 MiB")
        self.archive=sha256(raw).hexdigest()
        self._zip=ZipFile(io.BytesIO(raw))
        self.io=[]
        names=set()
        members=self._zip.infolist()
        require(len(members)<=120 and sum(x.file_size for x in members)<=MAX_TOTAL,"ZIP 体积或条目超限")
        self.paths=set()
        for x in members:
            n=x.orig_filename
            require(n and len(n)<=250 and ":" not in n and "\\" not in n and "\x00" not in n and
                    all(t not in ("",".","..") for t in n.rstrip("/").split("/")) and
                    not stat.S_ISLNK(x.external_attr>>16) and not x.flag_bits&1 and
                    x.file_size<=MAX_MEMBER and n.casefold() not in names,"ZIP 路径、链接、大小或重复条目非法")
            names.add(n.casefold())
            if not x.is_dir():self.paths.add(n)
        idx=[n for n in self.paths if n.lower().endswith(".btindex.json")]
        require(len(idx)==1,"需要唯一公开目录 *.btindex.json")
        require(self._zip.getinfo(idx[0]).file_size<48000,"目录超限")
        meta=parse(self._zip.read(idx[0]))
        require(isinstance(meta,dict) and set(meta)=={"documents","runs","tables"},"公开目录仅允许 documents、runs、tables")
        self.docs=meta["documents"]
        self.runs=meta["runs"]
        self.tables=meta["tables"]
        require(isinstance(self.docs,dict) and 1<=len(self.docs)<=36 and isinstance(self.runs,dict) and
                1<=len(self.runs)<=20 and isinstance(self.tables,list) and len(self.tables)<=50,"目录数量错误")
        used=set()
        for k,d in self.docs.items():
            require(DOC.fullmatch(k) and isinstance(d,dict) and set(d)=={"scope","role","seq","path"} and
                    d["role"] in ROLES and d["scope"] in (*SCOPES,"all") and
                    type(d["seq"]) is int and 0<=d["seq"]<=99999999 and isinstance(d["path"],str) and
                    PurePosixPath(d["path"]).suffix.lower() in FILETYPES and not d["path"].startswith("/") and "//" not in d["path"] and "\x00" not in d["path"] and d["path"].casefold() not in used and
                    d["path"] not in idx and not re.search(r"(^|/)\.\.?(/|$)|[:\\]",d["path"]),"目录中的文书项无效")
            used.add(d["path"].casefold())
        for k,pair in self.runs.items():
            require(RUN.fullmatch(k) and isinstance(pair,list) and len(pair)==2 and all(
                isinstance(h,str) and re.fullmatch("[a-f0-9]{64}",h) for h in pair),"运行双指纹无效")
        require(all(type(x)==str for x in self.tables) and len(set(self.tables))==len(self.tables),"底表重复或格式无效")
        for path in self.tables:
            require(isinstance(path,str) and path in self.paths and path.casefold() not in used and
                    PurePosixPath(path).suffix.lower() in (".csv",".parquet"),"底表与文书必须相互独立")
        self.limit=limit
        self.calculations=calculations
        self.opened={}
        self.measured={}
        self.sources={}
        self.hashes=None
        self.bindings={}
        self.absent=set()

    def public(self):
        return {k:[v["scope"],v["role"],v["seq"]] for k,v in sorted(self.docs.items())}

    def left(self):
        return dict(documents=self.limit-len(self.opened),runs=self.calculations-len(self.measured))

    def lookup(self,role,scope):
        return {d:v for d,v in self.public().items() if (scope=="any" or v[0] in (scope,"all")) and
                (role=="any" or v[1]==role)}

    def read(self,ids,share=True):
        if not share:return dict(error="sharing_not_authorized")
        if not ids or len(set(ids))!=len(ids) or not set(ids)<=self.docs.keys():
            return dict(error="unauthorized_reference")
        if len(self.opened.keys()|set(ids))>self.limit:
            return dict(error="document_budget")
        notes={}
        issues={}
        for d in ids:
            if d in self.opened or d in self.absent:
                continue
            path=self.docs[d]["path"]
            if path not in self.paths:
                self.absent.add(d)
                issues[d]="missing"
                continue
            self.opened[d]=None
            self.io.append(["document",d])
            try:
                suffix=PurePosixPath(path).suffix.lower()
                require(self._zip.getinfo(path).file_size<=(1024**2 if suffix==".xlsx" else 16384),"文书过大")
                raw=self._zip.read(path)
                location={"path":path,"sha256":sha256(raw).hexdigest()}
                if suffix==".xlsx":
                    text,title=sheet(raw)
                    location["sheet"]=title
                elif suffix in (".json",".jsonl"):
                    values=[parse(raw)] if suffix==".json" else [parse(s.encode()) for s in decode(raw).splitlines() if s.strip()]
                    require(all(isinstance(row,dict) and isinstance(row.get("note"),str) and
                                set(row)=={"note"} for row in values),"文书 JSON 应只有 note 字段")
                    text="\n".join(row["note"] for row in values)
                else:
                    text=decode(raw)
                require(0<len(text.strip())<=500,"文书为空或正文超过 500 字")
                location["lines"]=[1,len(text.splitlines())]
                self.sources[d]=location
                self.opened[d]=notes[d]=SEC.sub("[已隐藏]",text.strip())
            except (Exception,):
                issues[d]="unreadable"
                self.absent.add(d)
        return dict(notes=notes,issues=issues,repeated=[d for d in ids if d not in notes and d not in issues])

    def compute(self,refs):
        if not 1<=len(refs)<=3 or not set(refs)<=self.runs.keys() or len(refs)!=len(set(refs)):
            return dict(error="unknown_run")
        if len(self.measured.keys()|set(refs))>self.calculations:
            return dict(error="calculation_budget")
        if self.hashes is None:
            self.hashes={}
            for n in sorted(self.tables):
                self.io.append(["table_hash",n])
                self.hashes.setdefault(sha256(self._zip.read(n)).hexdigest(),n)
        fresh={}
        for r in refs:
            if r in self.measured: continue
            ah,bh=self.runs[r]
            a,b=self.hashes.get(ah),self.hashes.get(bh)
            self.bindings[r]=dict(paths=[a,b],sha256=[ah,bh])
            m={"issue":"files"}
            if a and b and ah!=bh:
                try:
                    self.io.append(["measure",r])
                    x=column_map(read_table(a,self._zip.read(a)),{"label","y_true","truth","target","真实值"})
                    y=column_map(read_table(b,self._zip.read(b)),{"prediction","y_pred","pred","预测值"})
                    require(x and x.keys()==y.keys(),"样本不一致")
                    m=dict(correct=sum(v==y[k] for k,v in x.items()),n=len(x))
                    m.update(number(m))
                except Exception:
                    m=dict(issue="rows")
            self.measured[r]=fresh[r]=m
        out=dict(measurements=fresh,observed={r:self.measured[r] for r in refs})
        if len(refs)==2 and all("n" in m for m in out["observed"].values()):
            a,b=refs
            x,y=(Fraction(self.measured[r]["exact_percent"]) for r in refs)
            out["difference"]={a+" minus "+b:dict(pp=str(x-y),relative_percent=str(100*(x-y)/y) if y else None),
                               b+" minus "+a:dict(pp=str(y-x),relative_percent=str(100*(y-x)/x) if x else None)}
        return out
