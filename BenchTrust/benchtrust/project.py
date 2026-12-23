"""Validate ZIP inputs and build the project manifest without extracting files."""
import csv
import hashlib
import io
import json
import stat
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

MAX_ZIP = 20 * 1024 * 1024
MAX_MEMBER = 12 * 1024 * 1024
MAX_TOTAL = 50 * 1024 * 1024
MAX_ROWS = 100_000
TABLE = {".csv", ".parquet"}
ALLOWED = TABLE | {".py", ".json", ".yaml", ".yml", ".txt", ".md", ".jsonl", ".log"}
ROLE_NAMES = {
    "train": {"train", "training", "train_data"},
    "validation": {"val", "valid", "validation", "dev"},
    "test": {"test", "testing", "test_data"},
    "predictions": {"predictions", "prediction", "preds", "y_pred"},
}
AVERAGES = ("binary", "macro", "micro", "weighted")


class InputError(ValueError):
    pass


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise InputError("文本编码无法识别。请转换为 UTF-8。")


def load_zip(raw):
    if len(raw) > MAX_ZIP:
        raise InputError("ZIP 超过 20 MiB。")
    files = {}
    seen = set()
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if len(members) > 120:
                raise InputError("ZIP 条目数超过 120。")
            if sum(m.file_size for m in members) > MAX_TOTAL:
                raise InputError("ZIP 解压后总体积超过 50 MiB。")
            for item in members:
                path = item.orig_filename
                parts = path.rstrip("/").split("/")
                if (not path or "\x00" in path or "\\" in path or ":" in path
                        or any(part in {"", ".", ".."} for part in parts)
                        or stat.S_ISLNK(item.external_attr >> 16)):
                    raise InputError("ZIP 含不安全路径或链接。")
                if item.is_dir() or "__MACOSX" in parts or any(p.startswith(".") for p in parts):
                    continue
                if len(path) > 260:
                    raise InputError("ZIP 文件路径超过 260 个字符。")
                key = path.casefold()
                if key in seen:
                    raise InputError("ZIP 含重复文件路径。")
                seen.add(key)
                if PurePosixPath(path).suffix.lower() not in ALLOWED:
                    continue
                if item.file_size > MAX_MEMBER or item.flag_bits & 1:
                    raise InputError("单文件超过 12 MiB 或处于加密状态。")
                with archive.open(item) as stream:
                    content = stream.read(MAX_MEMBER + 1)
                if len(content) > MAX_MEMBER:
                    raise InputError("单文件解压后超过 12 MiB。")
                files[path] = content
    except (BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise InputError("无法读取 ZIP，请检查文件完整性及压缩方法。") from exc
    if not files:
        raise InputError("ZIP 中没有可识别的项目材料。")
    return files


def read_table(path, raw):
    if PurePosixPath(path).suffix.lower() == ".parquet":
        try:
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise InputError("请安装 requirements-formats.txt 以读取 Parquet。") from exc
        try:
            source = pq.ParquetFile(io.BytesIO(raw))
            columns = source.schema_arrow.names
            if source.metadata.num_rows > MAX_ROWS or len(columns) > 200:
                raise InputError("Parquet 超过 100000 行或 200 列。")
            if sum(source.metadata.row_group(i).total_byte_size for i in
                   range(source.num_row_groups)) > MAX_TOTAL:
                raise InputError("Parquet 展开后体积超过 50 MiB。")
            if len(set(columns)) != len(columns):
                raise InputError("Parquet 列名重复。")
            rows = []
            for index, row in enumerate(source.read().to_pylist(), 1):
                if any(isinstance(value, (bytes, list, dict, tuple)) for value in row.values()):
                    raise InputError("Parquet 仅支持标量列。")
                rows.append((index, {key: "" if val is None else str(val) for key, val in row.items()}))
            return columns, rows, "Parquet 数据行（从 1 起）"
        except (ValueError, OSError, TypeError) as exc:
            if isinstance(exc, InputError):
                raise
            raise InputError("无法解析 Parquet 表。") from exc

    reader = csv.reader(io.StringIO(decode(raw), newline=""), strict=True)
    try:
        columns = [value.strip() for value in next(reader, [])]
        if not columns or len(columns) > 200 or "" in columns or len(set(columns)) != len(columns):
            raise InputError("CSV 表头为空、重复或超过 200 列。")
        rows = []
        while True:
            start = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            if not row:
                continue
            if len(row) != len(columns):
                raise InputError(f"CSV 第 {start} 行列数与表头不一致。")
            if len(rows) >= MAX_ROWS:
                raise InputError("单张表超过 100000 行。")
            rows.append((start, dict(zip(columns, row))))
        return columns, rows, "CSV 物理起始行（含表头）"
    except csv.Error as exc:
        raise InputError(f"CSV 格式有误，位置约为第 {reader.line_num} 行。") from exc


def load_config(path, raw):
    if len(raw) > 128 * 1024:
        raise InputError("配置文件超过 128 KiB。")
    text = decode(raw)
    try:
        config = json.loads(text)
    except (ValueError, RecursionError) as exc:
        if path.lower().endswith(".json"):
            raise InputError("JSON 配置格式有误。") from exc
        try:
            import yaml
        except ImportError as err:
            raise InputError("常规 YAML 需安装 requirements-formats.txt。") from err
        try:
            # Audit configuration is flat and small. Aliases are unnecessary.
            if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(text, Loader=yaml.SafeLoader)):
                raise InputError("配置文件中的 YAML 别名不受支持。")
            config = yaml.safe_load(text)
        except (yaml.YAMLError, RecursionError) as err:
            raise InputError("YAML 配置格式有误。") from err
    if not isinstance(config, dict):
        raise InputError("审计配置需要一个映射对象。")
    return config


class Project:
    def __init__(self, raw, name="project.zip"):
        self.files = load_zip(raw)
        self.name = name
        self.archive_hash = sha256(raw)
        self.tables = {}
        self.manifest = []
        self.warnings = []
        self.roles = dict.fromkeys(ROLE_NAMES)
        candidates = {role: [] for role in ROLE_NAMES}
        configs = []
        for path, data in sorted(self.files.items()):
            name = PurePosixPath(path)
            suffix = name.suffix.lower()
            entry = {"path": path, "type": suffix[1:], "bytes": len(data), "sha256": sha256(data)}
            self.manifest.append(entry)
            if suffix in TABLE:
                for role, stems in ROLE_NAMES.items():
                    if name.stem.lower() in stems:
                        candidates[role].append(path)
                try:
                    columns, rows, location = self.table(path)
                    entry.update(columns=columns, row_count=len(rows), location=location)
                except InputError as exc:
                    entry["issue"] = str(exc)
            if suffix in {".json", ".yaml", ".yml"} and name.stem.lower() in {"config", "benchtrust", "audit"}:
                configs.append(path)
        for role, paths in candidates.items():
            if len(paths) == 1:
                self.roles[role] = paths[0]
            elif paths:
                self.warnings.append(f"{role} 有多个候选文件，请手动选定。")
        self.config_path = configs[0] if len(configs) == 1 else None
        self.config = {}
        if len(configs) > 1:
            self.warnings.append("发现多份配置文件，请在运行前手动设置参数。")
        if self.config_path:
            try:
                self.config = load_config(self.config_path, self.files[self.config_path])
            except InputError as exc:
                self.warnings.append(str(exc))
        self.invalid_roles = {}
        self.candidates = candidates
        self.invalid_config = bool(self.warnings and configs and not self.config)
        configured_roles = self.config.get("roles")
        if isinstance(configured_roles, dict):
            for role, path in configured_roles.items():
                if role in self.roles and isinstance(path, str) and path in self.tables:
                    self.roles[role] = path
                elif role in self.roles:
                    self.roles[role] = None
                    self.invalid_roles[role] = str(path)
                    self.warnings.append(f"{role} 路径 {path} 无效。候选 {candidates[role]}，请手动选择。")
                else:
                    self.warnings.append(f"未知文件角色 {role}。")
        elif "roles" in self.config:
            self.invalid_config = True
            self.warnings.append("roles 应为对象，请修订配置。")
        self.defaults = {
            "run_id":"", "task":"", "model":"", "dataset":"", "split":"",
            "entity_key":"", "time_column":"", "fold_column":"", "run_column":"",
            "digits":3, "log_path":"", "eval_path":"",
            "sample_id": "", "label": "label", "ignore": ["id", "sample_id"], "true_label": "y_true",
            "prediction_label": "y_pred", "score": "", "positive": "1", "average": "",
            "threshold": 0.5, "tolerance": 0.0005, "mapping": {}, "declared": {},
        }
        for k in self.config:
            if k not in self.defaults and k != "roles":
                self.warnings.append(f"未识别配置项 {k}，已忽略。")
        base_defaults = self.defaults.copy()
        self.defaults.update({k: v for k, v in self.config.items() if k in self.defaults})
        try:
            self.defaults = self.parameters({})
            self.defaults.pop("roles")
            self.defaults.pop("confirmed")
            self.defaults.pop("claim_index")
        except InputError as exc:
            self.invalid_config = True
            self.defaults = base_defaults
            self.warnings.append(f"配置参数无效，已恢复默认值。请手动修正后运行。{exc}")

    def table(self, path):
        if path not in self.tables:
            self.tables[path] = read_table(path, self.files[path])
        return self.tables[path]

    def scripts(self):
        return [item["path"] for item in self.manifest if item["type"] == "py"]

    def claims(self):
        choices=[]
        for path,(cols,rows,_) in self.tables.items():
            if PurePosixPath(path).name!="claims.csv": continue
            for line,row in rows[:100]:
                claim={k:row[k].strip() for k in ("run_id","task","model","dataset","split","average","positive","threshold","digits")
                       if row.get(k,"").strip()}
                values={k:row[k] for k in ("f1","accuracy","precision","recall") if row.get(k,"").strip()}
                if values: choices.append(dict(path=path,line=line,params=dict(claim,declared=values)))
        return choices

    def profile(self):
        return {"name": self.name, "archive_sha256": self.archive_hash, "files": self.manifest,
                "roles": self.roles, "params": self.defaults, "config_path": self.config_path,
                "claims":self.claims(),"invalid_roles": self.invalid_roles, "candidates":self.candidates, "warnings": self.warnings, "scripts": self.scripts()}

    def parameters(self, overrides):
        import math

        if not isinstance(overrides, dict):
            raise InputError("审计参数应为对象。")
        index=overrides.get("claim_index")
        if index is not None:
            if type(index)!=int or not 0<=index<len(self.claims()): raise InputError("无效的声明索引。")
            overrides=overrides|self.claims()[index]["params"]
        values = self.defaults | {k: v for k, v in overrides.items() if k in self.defaults}
        values["claim_index"]=index
        confirmed = overrides.get("confirmed", [])
        if not isinstance(confirmed,list) or any(k not in ("score","truth","task","run","encoding") for k in confirmed):
            raise InputError("无效的人工确认项。")
        values["confirmed"] = sorted(set(confirmed))
        if not str(values["digits"]).isdigit() or len(str(values["digits"]))>2 or not 0 <= int(values["digits"]) <= 12:
            raise InputError("申报小数位须为 0 到 12。")
        values["digits"] = int(values["digits"])
        roles = overrides.get("roles", self.roles)
        if not isinstance(roles, dict):
            raise InputError("文件角色应为对象。")
        roles = self.roles | roles
        selected = {}
        for role in self.roles:
            path = roles.get(role)
            if path and (not isinstance(path, str) or path not in self.files
                         or PurePosixPath(path).suffix.lower() not in TABLE):
                raise InputError(f"{role} 对应的表文件不存在。")
            selected[role] = path or None
        paths = [path for path in selected.values() if path]
        if len(paths) != len(set(paths)):
            raise InputError("同一文件只能分配给一个角色。")
        values["roles"] = selected
        for key in ("sample_id", "label", "true_label", "prediction_label", "score", "positive", "average",
                    "run_id","task","model","dataset","split","entity_key","time_column","fold_column",
                    "run_column","log_path","eval_path"):
            value = values[key]
            if not isinstance(value, (str, int)) or isinstance(value, bool):
                raise InputError(f"{key} 应为文本。")
            values[key] = str(value).strip()
        for k in ("log_path","eval_path"):
            if values[k] and values[k] not in self.files:
                raise InputError(f"证据文件 {values[k]} 不存在。")
        if values["average"] not in ("", *AVERAGES):
            raise InputError("不支持此平均方式。")
        if not isinstance(values["ignore"], list) or not all(isinstance(v, str) for v in values["ignore"]):
            raise InputError("忽略字段应为文本列表。")
        values["ignore"] = sorted({value.strip() for value in values["ignore"] if value.strip()})
        for key in ("threshold", "tolerance"):
            value = values[key]
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise InputError(f"{key} 应为数值。") from exc
            if isinstance(value, bool) or not math.isfinite(number) or not 0 <= number <= 1:
                raise InputError(f"{key} 应在 0 到 1 之间。")
            values[key] = number
        mapping = values["mapping"]
        if not isinstance(mapping, dict) or any(
            not isinstance(k, (str, int)) or not isinstance(v, (str, int)) or not str(v).strip()
            for k, v in mapping.items()
        ):
            raise InputError("标签映射应为原标签到目标标签的对象。")
        if any(not str(k).strip() for k in mapping):
            raise InputError("空标签不能通过映射变成有效类别。")
        values["mapping"] = {str(k).strip(): str(v).strip() for k, v in mapping.items()}
        declared = values["declared"]
        if not isinstance(declared, dict):
            raise InputError("申报指标应为对象。")
        numeric = {}
        for key, value in declared.items():
            if str(key).lower() not in {"accuracy", "precision", "recall", "f1"}:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise InputError("申报指标应为 0 至 1 的小数。") from exc
            if isinstance(value, bool) or not math.isfinite(number) or not 0 <= number <= 1:
                raise InputError("申报指标应为 0 至 1 的小数。")
            numeric[str(key).lower()] = number
        values["declared"] = numeric
        return values

    def code(self, path):
        return decode(self.files[path])
