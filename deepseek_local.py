"""Windows launcher for this BenchTrust workspace. Credentials stay in Windows."""
import argparse
import getpass
import hashlib
import http.client
import json
import os
from pathlib import Path
import sys

import pywintypes
import win32cred


APP = Path(__file__).resolve().parent / "BenchTrust"
WORKSPACE = hashlib.sha256(str(APP).casefold().encode()).hexdigest()[:12]
TARGET = "BenchTrust/Astra/DeepSeek/" + WORKSPACE
HOST = "api.deepseek.com"
MODEL = "deepseek-flash"


def read_key():
    try:
        entry = win32cred.CredRead(TARGET, win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error as exc:
        if exc.winerror == 1168:
            raise SystemExit("未找到本工作区的凭据，请参照快速说明使用 --set-key 配置。") from None
        raise
    return entry["CredentialBlob"].decode("utf-16-le")


def save_key():
    if not sys.stdin.isatty():
        raise SystemExit("请在本机交互终端中输入密钥。")
    key = getpass.getpass("DeepSeek API Key（输入时不显示）> ").strip()
    if not key.startswith("sk-") or len(key) < 16 or not key.isascii() or not key.isprintable() or " " in key:
        raise SystemExit("密钥格式不正确，未更改凭据。")
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC,
        "TargetName": TARGET,
        "UserName": "BenchTrust",
        "CredentialBlob": key,
        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
    })
    if read_key() != key:
        raise SystemExit("凭据回读失败。")
    print("已保存到当前用户的 Windows 凭据管理器。", TARGET)


def check_models(key):
    # Send only the authentication header to the official host. Never follow redirects.
    conn = http.client.HTTPSConnection(HOST, timeout=15)
    try:
        conn.request("GET", "/models", headers={"Authorization": "Bearer " + key})
        response = conn.getresponse()
        if response.status != 200:
            raise SystemExit(f"DeepSeek 模型列表请求返回 HTTP {response.status}。")
        data = json.loads(response.read(1024 * 1024))
        models = {item.get("id") for item in data["data"]}
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"读取模型列表失败（{type(exc).__name__}，系统码 {getattr(exc, 'errno', None)}）。") from None
    finally:
        conn.close()
    if MODEL not in models:
        raise SystemExit(f"鉴权成功，但模型列表中没有 {MODEL}。请核对模型名称。")
    print(f"鉴权成功，模型列表包含 {MODEL}。未调用推理接口。")


def main():
    parser = argparse.ArgumentParser(description="BenchTrust 本地 DeepSeek 配置")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--set-key", action="store_true", help="在本机隐藏输入并保存密钥")
    mode.add_argument("--models", action="store_true", help="只请求 DeepSeek 模型列表")
    args = parser.parse_args()
    if args.set_key:
        return save_key()
    key = read_key()
    if args.models:
        return check_models(key)


def configure(key):
    """Apply this workspace's existing model and budget to the current process."""
    os.chdir(APP)
    sys.path.insert(0, str(APP))
    os.environ.update({
        "BENCHTRUST_API_BASE": f"https://{HOST}/v1",
        "BENCHTRUST_MODEL": MODEL,
        "BENCHTRUST_API_KEY": key,
        "BENCHTRUST_POLICY": "adaptive",
        "BENCHTRUST_THINKING": "disabled",
        "BENCHTRUST_MAX_TOKENS": "1024",
        "BENCHTRUST_MAX_CALLS": "7",
        # Peak USD per million tokens. The application checks estimates between calls.
        "BENCHTRUST_USD_PER_MILLION": "0.0028,0.14,0.28",
        "BENCHTRUST_USD_LIMIT": "0.05",
        "BENCHTRUST_SESSION_USD_LIMIT": "0.50",
    })


if __name__ == "__main__":
    try:
        main()
    except pywintypes.error as exc:
        raise SystemExit(f"Windows 凭据管理器操作失败（系统码 {exc.winerror}）。") from None
    except KeyboardInterrupt:
        raise SystemExit("操作已取消。") from None
