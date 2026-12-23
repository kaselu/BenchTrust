"""Install the audited local ZIP into a new WorkSwarm data directory. No Hub writes."""

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
PLUGIN = "benchtrust-evidence-guard"
PACKAGE = BASE / "dist" / f"{PLUGIN}-1.0.0.zip"


def unpack(local: Path) -> Path:
    """Only install files matching the source tree, with no overwrite or links."""
    target = local / PLUGIN
    if target.exists() or target.is_symlink():
        raise FileExistsError("目标插件已存在，请选择空白测试目录。")
    source = BASE / PLUGIN
    allowed = {
        p.relative_to(source).as_posix(): p
        for p in source.rglob("*")
        if p.is_file() and p.suffix in (".md", ".json", ".png", ".py")
    }
    with zipfile.ZipFile(PACKAGE) as z:
        assert z.testzip() is None
        entries = z.namelist()
        if sorted(entries) != sorted(PLUGIN + "/" + key for key in allowed):
            raise ValueError("ZIP 文件清单与发行源码不一致。")
        for key, path in allowed.items():
            if z.read(PLUGIN + "/" + key) != path.read_bytes():
                raise ValueError("ZIP 与发行源码字节不一致。")
        target.mkdir(parents=True)
        for key in allowed:
            file = target / key
            file.parent.mkdir(exist_ok=True, parents=True)
            with file.open("xb") as stream:
                stream.write(z.read(PLUGIN + "/" + key))
    return target


def install(data: Path) -> None:
    """Validate with the installed WorkSwarm creator before registering locally."""
    spec = importlib.util.find_spec("jiuwenswarm")
    if not spec or not spec.origin:
        raise RuntimeError("请使用已安装 WorkSwarm 的 Python 解释器。")
    scripts = Path(spec.origin).parent / (
        "resources/agent/workspace/skills/workswarm-builtin/references/"
        "capabilities/plugin-creator/scripts"
    )
    if not all(
        (scripts / f).is_file() for f in ("validate_plugin.py", "register_plugin.py")
    ):
        raise RuntimeError("当前 WorkSwarm 版本没有对应的官方校验与注册脚本。")
    data = data.resolve()
    if data.exists() and any(data.iterdir()):
        raise ValueError("只允许新的隔离数据目录，避免改写其他插件和账号配置。")
    local = data / "domain/agent/workspace/plugins/plugin_packages/local"
    unpack(local)
    env = dict(
        os.environ,
        JIUWENSWARM_DATA_DIR=str(data),
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    for step in ("validate_plugin.py", "register_plugin.py"):
        run = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(scripts / step), PLUGIN],
            env=env,
            cwd=data,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        print(run.stdout, flush=True)
        if run.returncode or (
            step.startswith("validate") and "RESULT: PASS" not in run.stdout
        ):
            raise RuntimeError(f"{step} 未通过。" + run.stderr[-500:])
    market = json.loads((local.parent / "marketplace.json").read_text(encoding="utf-8"))
    if not any(r["id"] == PLUGIN and r["installed"] is True for r in market["plugins"]):
        raise RuntimeError("未发现已安装记录。")
    print("LOCAL_INSTALL_OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    install(parser.parse_args().data_dir)
