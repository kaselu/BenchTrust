"""Interactive field-lab session, independent of the older benchmark CLIs."""
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
import logging
import os
import sys

from benchtrust.project import InputError
from benchtrust.meter import settings


@contextmanager
def model_session():
    """Load the installation-bound credential only for an authorized live run."""
    if not all(find_spec(name) for name in ("openjiuwen", "win32cred", "pywintypes")):
        raise InputError("实时调查需另装 openJiuwen 和 pywin32，请参阅快速说明。")
    saved = {k:v for k,v in os.environ.items() if k.startswith("BENCHTRUST_")}
    cwd, path, level = Path.cwd(), sys.path[:], logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        home = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(home))
        import deepseek_local as config
        if (Path(config.__file__).resolve() != home/"deepseek_local.py" or
                config.HOST != "api.deepseek.com" or config.MODEL != "deepseek-flash"):
            raise InputError("实时服务与预览不一致，已停止。")
        try:
            config.configure(config.read_key())
        except (Exception, SystemExit):
            raise InputError("当前安装目录没有可用的模型凭据，请按快速说明配置。") from None
        os.environ.update(BENCHTRUST_USD_PER_MILLION="0.006,0.30,1.20",
                          BENCHTRUST_USD_LIMIT="0.007", BENCHTRUST_SESSION_USD_LIMIT="0.03")
        limits = settings()
        if (os.environ.get("BENCHTRUST_API_BASE") != "https://api.deepseek.com/v1" or
                os.environ.get("BENCHTRUST_MODEL") != "deepseek-flash" or
                limits["usd_limit"] != .007 or not 0 < limits["max_calls"] <= 7):
            raise InputError("模型地址或计费限制与预览不一致，已停止。")
        yield
    finally:
        for key in set(os.environ) - saved.keys():
            if key.startswith("BENCHTRUST_"):
                del os.environ[key]
        os.environ.update(saved)
        sys.path[:] = path
        os.chdir(cwd)
        logging.disable(level)
