"""Content-addressed run evidence. No policy choices or labels in this module."""
import json
import re
from pathlib import PurePosixPath
from .project import decode, InputError, sha256

SCOPES = ("release", "acceptance", "regression")
KINDS = ("approve", "withdraw", "proposal", "memo", "check", "draft")
ID = re.compile(r"[\w.-]{1,64}")
SEC = re.compile(r"(?i)sk-[\w-]{8,}|bearer\s+\S+|https?://\S+|[\w.-]+@[\w.-]+|\d{11,}|(?:token|secret|password|密钥)\s*[:=]\s*\S+")


def records(project):
    for path, raw in sorted(project.files.items()):
        ext = PurePosixPath(path).suffix.lower()
        if ext not in (".jsonl", ".log", ".json", ".md", ".txt"):
            continue
        try:
            lines = [decode(raw)] if ext == ".json" else decode(raw).splitlines()
        except InputError:
            continue
        for line, text in enumerate(lines, 1):
            if not text.strip().startswith(("{", "[")):
                continue
            try:
                obj = json.loads(text)
            except (ValueError, RecursionError):
                if "run_id" in text or '"scope"' in text:
                    raise InputError("请检查运行或决议记录的 JSON 格式。") from None
                continue
            for pos, item in enumerate(obj if isinstance(obj, list) else [obj], 1):
                if isinstance(item, dict):
                    yield [path, line, pos], item


def column_map(table, names):
    fields, rows, _ = table
    def unique(options):
        found = [x for x in fields if x.lower() in options]
        if len(found) != 1:
            raise InputError("列缺失或存在歧义。")
        return found[0]
    key = unique({"id", "sample_id", "样本id"})
    col = unique(names)
    result = {}
    for _, row in rows:
        k, v = row[key].strip(), row[col].strip()
        if not k or not v or k in result:
            raise InputError("空值或重复 ID。")
        result[k] = v
    return result


class Index:
    def __init__(self, project):
        self.project = project
        self.paths = {}
        self.logs = {}
        self.sources = {}
        self.events = {}
        todo = []
        for path, data in sorted(project.files.items()):
            if path in project.tables:
                self.paths.setdefault(sha256(data), []).append(path)
        for loc, item in records(project):
            run = item.get("run_id", "")
            pair = tuple(item.get(k) for k in ("test_sha256", "prediction_sha256"))
            if any(pair):
                if not isinstance(run, str) or not ID.fullmatch(run):
                    raise InputError("运行标识无效。")
                if not all(isinstance(x, str) and re.fullmatch("[0-9a-fA-F]{64}", x) for x in pair):
                    raise InputError("缺少完整的两份文件指纹。")
                self.logs.setdefault(run, []).append((loc, tuple(x.lower() for x in pair)))
            if "scope" in item and ("seq" in item or "kind" in item):
                if (item.get("scope") not in (*SCOPES, "all") or item.get("kind") not in KINDS
                        or type(item.get("seq")) is not int or not 0 <= item["seq"] <= 10**7
                        or not isinstance(run, str) or run and not ID.fullmatch(run)
                        or not isinstance(item.get("note", ""), str) or len(item.get("note","")) > 300):
                    raise InputError("决议记录字段或长度无效。")
                todo.append((loc, run, item))
        names = sorted(set(self.logs) | {r for _, r, _ in todo if r})
        if not names or len(names) > 20 or len(todo) > 36:
            raise InputError("溯源支持 1 至 20 个运行和最多 36 条决议。")
        self.alias = {r: "R"+str(i) for i,r in enumerate(names, 1)}
        self.runs = {v:k for k,v in self.alias.items()}
        for i, (loc, r, item) in enumerate(todo, 1):
            key = "D"+str(i)
            self.sources[key] = loc
            note = item.get("note", "")
            # Replace declared run identifiers in one pass, never recursively.
            pattern = "|".join(re.escape(x) for x in sorted(names, key=len, reverse=True))
            note = re.sub(r"(?<![a-zA-Z0-9_.-])(?:"+pattern+r")(?![a-zA-Z0-9_.-])",
                          lambda m: self.alias[m[0]], note)
            self.events[key] = dict(seq=item["seq"], scope=item["scope"], kind=item["kind"],
                                    run=self.alias.get(r,"-"), note=SEC.sub("[隐藏]",note))
        self.cache = {}

    def manifest(self):
        return {k: [v["seq"], v["scope"], v["kind"], v["run"]] for k,v in self.events.items()}

    def measure(self, ref):
        if ref in self.cache:
            return self.cache[ref]
        logs = self.logs.get(self.runs[ref], [])
        pairs = set(pair for _, pair in logs)
        result = {"issue":"binding" if not pairs else "conflict"}
        if len(pairs) == 1:
            a,b = next(iter(pairs))
            result = {"issue":"files"}
            if a in self.paths and b in self.paths and a != b:
                try:
                    truth = column_map(self.project.tables[self.paths[a][0]], {"label","y_true","truth","target","真实值"})
                    pred = column_map(self.project.tables[self.paths[b][0]], {"prediction","y_pred","pred","预测值"})
                    if not truth or truth.keys() != pred.keys():
                        raise InputError("配对失败。")
                    result = {"correct":sum(v == pred[k] for k,v in truth.items()), "n":len(truth)}
                except InputError:
                    result = {"issue":"rows"}
        self.cache[ref] = result
        return result

    def provenance(self, ref):
        return [{"log":loc, "tables":[self.paths.get(h,[]) for h in pair], "sha256":list(pair)}
                for loc, pair in self.logs.get(self.runs[ref], [])]
