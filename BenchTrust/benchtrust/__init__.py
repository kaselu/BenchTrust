"""BenchTrust, reproducible audits for tabular classification."""
from importlib.util import find_spec

VERSION = "2.0.0"
ENGINES = ("offline", "openjiuwen", "react", "auto")


def resolve_engine(requested):
    """Resolve auto mode without making the offline demo depend on the SDK."""
    if requested == "auto":
        return "openjiuwen" if find_spec("openjiuwen") else "offline"
    if requested not in ENGINES:
        raise ValueError(f"未知运行模式：{requested}")
    return requested
