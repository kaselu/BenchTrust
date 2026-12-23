"""Bounded input, read-only evidence capabilities and public diagnostics."""

import hashlib
import io
import json
import math
import os
import re
import stat
import struct
import unicodedata
import zipfile
from pathlib import Path

MIB = 1024**2
MAX_JSON = 4 * MIB
MAX_FILE = 8 * MIB
MAX_BATCH = 16 * MIB
MAX_NODES = 150_000

# Code -> decision, suggested repair. Diagnostics never interpolate user content.
ERRORS = {
    "INVALID_INPUT": ("review", "按协议检查必填字段、类型、单位和取值，删除未知字段。"),
    "DUPLICATE_KEY": ("fail", "删除重复键或同时出现的中英文同义字段。"),
    "LIMIT": ("review", "缩小输入、行数、精度、层数或解压体积后重试。"),
    "UNSAFE_PATH": ("fail", "使用授权目录内的相对路径和普通文件，移除链接与设备名。"),
    "UNSAFE_ZIP": ("fail", "重新导出无加密、链接、重复路径或嵌套压缩的标准 ZIP。"),
    "NO_ROOT": ("unknown", "由宿主授权独立的只读证据目录。"),
    "MISSING_FILE": ("unknown", "补齐指定文件或确认其读取权限。"),
    "MISSING_EVIDENCE": ("unknown", "提供被引用的证据、原始数据或明确的核对值。"),
    "HASH_MISMATCH": ("fail", "比对可信来源提供的指纹，确认原件及版本。"),
    "EVIDENCE_CONFLICT": ("fail", "核对相同字段的来源、时间、单位与适用范围。"),
    "DUPLICATE_ID": ("fail", "逐一清理重复或归一化后冲突的标识。"),
    "SAMPLE_MISMATCH": ("fail", "补齐两侧样本，确保 ID 集合完全相同。"),
    "LABEL_CONFLICT": ("fail", "核实同一 ID 的真实标签。"),
    "ZERO_DENOMINATOR": ("unknown", "确认分母、基期和正类，未定义值不能按零交付。"),
    "SCOPE_MISMATCH": ("fail", "更换适用于本用途的证据，或更正申报范围。"),
    "CONDITION_UNMET": ("fail", "确认门槛和单位，条件满足后重新核验。"),
    "METRIC_MISMATCH": ("fail", "更正指标值，区分比例、百分数、百分点和相对增幅。"),
    "PROJECT_MISMATCH": ("fail", "提供报告所绑定的原始工程和同一版本数据。"),
    "REPORT_INTEGRITY": ("fail", "恢复原始报告，检查摘要、事件顺序、引用和终态。"),
    "INCOMPLETE": ("review", "调查未完成或授权尚未确认，请补证并重新核查。"),
    "UNSUPPORTED": ("unknown", "仅支持协议列出的结构和格式，请转换后提交或人工复核。"),
    "INTERNAL": ("review", "暂停交付，使用脱敏最小输入复现并联系维护者。"),
}


class Problem(Exception):
    """A safe error code with optional one-based row or evidence location."""

    def __init__(self, code: str, location: str = "") -> None:
        self.code = code
        self.location = location
        super().__init__(code)


def require(ok: object, code: str = "INVALID_INPUT", location: str = "") -> None:
    """Reject without including raw data in the exception."""
    if not ok:
        raise Problem(code, location)


def text(value: object) -> str:
    """Normalize bounded, non-empty identifiers and categorical values."""
    require(type(value) is str and 0 < len(value.strip()) <= 256)
    return unicodedata.normalize("NFC", value.strip())


def shape(obj: dict, required: str, optional: str = "") -> None:
    """Reject unknown keys so misspelled restrictions cannot silently disappear."""
    req = set(required.split())
    require(type(obj) is dict and req <= obj.keys() <= req.union(optional.split()))


def sequence(items: list, limit: int = 128) -> list:
    """Check a non-empty bounded JSON array."""
    require(type(items) is list)
    require(items, "MISSING_EVIDENCE")
    require(len(items) <= limit, "LIMIT")
    return items


def validate_tree(value: object) -> None:
    """Bound structure, aggregate text and finite numbers even for direct SDK calls."""
    stack = [(value, 0)]
    remaining, budget = MAX_NODES, MAX_JSON
    while stack:
        obj, depth = stack.pop()
        remaining -= 1
        require(remaining >= 0 and depth <= 24, "LIMIT")
        if type(obj) in (dict, list):
            require(len(obj) <= remaining, "LIMIT")
            if type(obj) is dict:
                for k in obj:
                    require(type(k) is str and len(k) <= 256)
                    budget -= len(k.encode())
                obj = obj.values()
            stack.extend((item, depth + 1) for item in obj)
        elif type(obj) is str:
            require(len(obj) <= MAX_JSON, "LIMIT")
            budget -= len(obj.encode())
        elif type(obj) is float:
            require(math.isfinite(obj))
        elif type(obj) is int:
            require(obj.bit_length() <= 64, "LIMIT")
        else:
            require(obj is None or type(obj) is bool)
        require(budget >= 0, "LIMIT")


def _unique(pairs: list) -> dict:
    result = dict(pairs)
    require(len(result) == len(pairs), "DUPLICATE_KEY")
    return result


def parse(raw: bytes) -> dict:
    """Parse a bounded UTF-8 JSON object, preserving B39 number representation."""
    require(len(raw) <= MAX_JSON, "LIMIT")
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    validate_tree(obj)
    require(type(obj) is dict)
    return obj


def sha(raw: bytes) -> str:
    """Compute a lowercase file fingerprint."""
    return hashlib.sha256(raw).hexdigest()


def digest(obj: object) -> str:
    """Hash the original keys using BenchTrust's compact JSON convention."""
    return sha(
        json.dumps(
            obj,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    )


def fingerprint(value: str) -> str:
    """Validate a claimed SHA-256 value."""
    require(type(value) is str and re.fullmatch("[a-fA-F0-9]{64}", value))
    return value.lower()


def safe_name(name: str) -> list[str]:
    """Reject traversal, alternate streams, device paths and ambiguous segments."""
    require(type(name) is str and 0 < len(name) <= 250, "UNSAFE_PATH")
    parts = name.split("/")
    for part in parts:
        require(
            part
            and part[-1] not in " ."
            and not re.search(r'[\x00-\x1f\\:*?"<>|]', part)
            and not re.fullmatch(
                r"(?i:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])",
                part.split(".")[0].rstrip(),
            ),
            "UNSAFE_PATH",
        )
    return parts


class Files:
    """Only the host can supply the root. Never derive it from the tool payload."""

    def __init__(self, root: str | None = None) -> None:
        self.root = root
        self.left = MAX_BATCH
        self.count = 0

    def read(self, name: str) -> bytes:
        """Open an ordinary, single-link file and verify its identity after open."""
        parts = safe_name(name)
        require(self.root, "NO_ROOT")
        self.count += 1
        require(self.count <= 32, "LIMIT")
        try:
            base = Path(self.root).resolve(strict=True)
            path = base
            for part in parts:
                path = path / part
                info = path.lstat()
                require(
                    not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "UNSAFE_PATH",
                )
            require(
                path.resolve(strict=True).is_relative_to(base)
                and stat.S_ISREG(info.st_mode)
                and info.st_nlink == 1,
                "UNSAFE_PATH",
            )
            limit = min(self.left, MAX_FILE)
            require(info.st_size <= limit, "LIMIT")
            with path.open("rb") as stream:
                current = os.fstat(stream.fileno())
                require(
                    os.path.samestat(info, current) and current.st_nlink == 1,
                    "UNSAFE_PATH",
                )
                raw = stream.read(limit + 1)
            require(len(raw) <= limit, "LIMIT")
            require(len(raw) == info.st_size, "HASH_MISMATCH")
            self.left -= len(raw)
            return raw
        except OSError:
            raise Problem("MISSING_FILE") from None


def archive(raw: bytes) -> dict[str, bytes]:
    """Read bounded ZIP members in memory. No extraction, macros or nested archives."""
    try:
        require(len(raw) <= MAX_FILE, "LIMIT")
        require(raw.startswith(b"PK\x03\x04"), "UNSAFE_ZIP")
        # Reject large central directories before zipfile allocates ZipInfo objects.
        end = raw.rfind(b"PK\x05\x06", max(0, len(raw) - 65557))
        require(end >= 0 and end + 22 <= len(raw), "UNSAFE_ZIP")
        disk, start, here, count, size, offset, comment = struct.unpack_from(
            "<4H2IH", raw, end + 4
        )
        require(
            disk == start == 0
            and here == count
            and offset + size == end
            and end + 22 + comment == len(raw),
            "UNSAFE_ZIP",
        )
        require(count <= 128 and size <= 256 * 1024, "LIMIT")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            require(0 < len(z.filelist) <= 128, "LIMIT")
            seen, result, total = set(), {}, 0
            for entry in z.filelist:
                name = entry.orig_filename
                safe_name(name.removesuffix("/"))
                norm = unicodedata.normalize("NFC", name.rstrip("/")).casefold()
                mode = stat.S_IFMT(entry.external_attr >> 16)
                require(
                    norm not in seen
                    and not entry.flag_bits & 1
                    and mode in (0, stat.S_IFREG, stat.S_IFDIR)
                    and entry.compress_type
                    in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "UNSAFE_ZIP",
                )
                seen.add(norm)
                total += entry.file_size
                require(
                    total <= MAX_BATCH
                    and entry.file_size <= MAX_JSON
                    and entry.file_size <= max(entry.compress_size, 1) * 200,
                    "LIMIT",
                )
                if entry.is_dir():
                    require(entry.file_size == 0, "UNSAFE_ZIP")
                    continue
                require(mode != stat.S_IFDIR, "UNSAFE_ZIP")
                require(
                    norm.endswith(
                        (
                            ".json",
                            ".txt",
                            ".md",
                            ".log",
                            ".csv",
                            ".jsonl",
                            ".parquet",
                            ".xlsx",
                        )
                    ),
                    "UNSAFE_ZIP",
                )
                data = z.read(entry)
                require(
                    len(data) == entry.file_size
                    and (norm.endswith(".xlsx") or not data.startswith(b"PK\x03\x04")),
                    "UNSAFE_ZIP",
                )
                result[name] = data
            require(result, "UNSAFE_ZIP")
            return result
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - malformed compressors can raise backend-specific errors
        raise Problem("UNSAFE_ZIP") from None
