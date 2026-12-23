"""Local release verification. Requires official source checkouts and a WorkSwarm host."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import venv
import zipfile
from importlib.metadata import version
from pathlib import Path

from install_local import BASE, PACKAGE, PLUGIN, unpack

REPORTS = BASE / "reports"


def save(name: str, obj: object) -> None:
    """Write only safe summary values."""
    (REPORTS / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def run(
    cwd: Path,
    *args: object,
    python: Path | str = sys.executable,
    env: dict | None = None,
    allowed: tuple = (0,),
) -> str:
    """Run isolated subprocesses, storing no raw framework logs in public reports."""
    result = subprocess.run(
        [str(python), "-B", "-X", "utf8", *map(str, args)],
        cwd=cwd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=env or os.environ,
        timeout=240,
    )
    if result.returncode not in allowed:
        raise RuntimeError((result.stdout + "\n" + result.stderr)[-2000:])
    return result.stdout + result.stderr


def verify(args: argparse.Namespace, tmp: Path) -> None:
    """Check the same artifact across official loaders, clean Python and local reviews."""
    tools, hub = args.official.resolve(), args.marketplace.resolve()
    scripts = BASE / "scripts"
    os.environ.update(
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        JIUWENSWARM_DATA_DIR=str(tmp / "validator"),
    )
    REPORTS.mkdir(exist_ok=True)
    status = {
        "python": sys.version.split()[0],
        "openjiuwen": version("openjiuwen"),
        "workswarm": version("workswarm"),
        "model_api_calls": 0,
        "published": False,
    }
    print("Checking official package and build", flush=True)
    source = BASE / PLUGIN
    result = run(tmp, tools / "validate.py", source, "--require-hot-load")
    assert "RESULT: PASS" in result, result[-700:]
    status["official_validation"] = [
        l.strip() for l in result.splitlines() if "PASS" in l or l.startswith("---- L")
    ]
    # Use official build_zip(pkg_dir, output_dir) without modifying the official checkout.
    build = (
        "import runpy,sys,pathlib; b=runpy.run_path(sys.argv[1]); "
        "b['build_zip'](pathlib.Path(sys.argv[2]),pathlib.Path(sys.argv[3]))"
    )
    PACKAGE.parent.mkdir(exist_ok=True)
    for folder in (PACKAGE.parent, tmp):
        run(tmp, "-c", build, tools / "build.py", source, folder)
    assert PACKAGE.read_bytes() == (tmp / PACKAGE.name).read_bytes()
    status.update(
        zip_sha256=hashlib.sha256(PACKAGE.read_bytes()).hexdigest(),
        zip_bytes=PACKAGE.stat().st_size,
        reproducible=True,
    )
    with zipfile.ZipFile(PACKAGE) as z:
        status["members"] = z.namelist()
        assert z.testzip() is None
    status["hub"] = json.loads(run(tmp, scripts / "hub_check.py", hub, PACKAGE))
    print("Testing a clean Python install", flush=True)
    venv.EnvBuilder(with_pip=False).create(tmp / "python")
    py = tmp / ("python/Scripts/python.exe" if os.name == "nt" else "python/bin/python")
    pkg = unpack(tmp / "独立 运行")
    env = dict(os.environ, GUARD_PACKAGE=str(pkg))
    log = run(
        tmp,
        "-I",
        "-m",
        "unittest",
        "discover",
        "-s",
        BASE / "tests",
        "-v",
        python=py,
        env=env,
    )
    assert re.search(r"\nOK\s*$", log)
    (REPORTS / "unit.txt").write_text(log.strip() + "\n", encoding="utf-8")
    status["unit_tests"] = int(re.search(r"Ran (\d+) tests", log).group(1))
    cli = json.loads(
        run(
            tmp,
            "-E",
            "-S",
            pkg / "guard.py",
            "evaluate_claim",
            BASE / "examples/01_model.json",
            python=py,
            allowed=(1,),
        )
    )
    assert cli["status"] == "fail" and cli["computed_value"]["accuracy"] == 0.75
    status["standalone"] = {
        "venv_pip": False,
        "package_matches_source": True,
        "cli_wrong_accuracy": "blocked",
    }
    text = run(
        tmp,
        "-I",
        BASE / "examples/run.py",
        "--package",
        pkg,
        "--html",
        BASE / "离线演示.html",
        python=py,
    )
    (REPORTS / "examples.txt").write_text(text, encoding="utf-8")
    run(tmp, "-I", scripts / "holdout.py", pkg, REPORTS / "holdout.json", python=py)
    if args.history:
        run(
            tmp,
            "-I",
            scripts / "history_test.py",
            pkg,
            args.history.resolve(),
            REPORTS / "history.json",
            python=py,
        )
    print("Checking WorkSwarm registry and DeepAgent.invoke", flush=True)
    host = tmp / "host"
    local = run(tmp, scripts / "install_local.py", host)
    assert "LOCAL_INSTALL_OK" in local and "RESULT: PASS" in local
    status["workswarm_validation"] = [
        l.strip()
        for l in local.splitlines()
        if "PASS" in l or "已绑定" in l or "installed:" in l or l.startswith("---- L")
    ]
    target = host / "domain/agent/workspace/plugins/plugin_packages/local" / PLUGIN
    logs = run(
        tmp,
        scripts / "agent_smoke.py",
        target,
        env=dict(os.environ, JIUWENSWARM_DATA_DIR=str(host)),
    )
    status["agent"] = json.loads(
        next(
            l.split("GUARD_RESULT ", 1)[1]
            for l in logs.splitlines()
            if l.startswith("GUARD_RESULT ")
        )
    )
    if args.browser:
        save(
            "browser.json",
            json.loads(
                run(
                    tmp,
                    scripts / "browser_test.py",
                    BASE / "离线演示.html",
                    tmp / "demo.png",
                )
            ),
        )
    save("acceptance.json", status)
    print("PASS", status["unit_tests"], status["zip_sha256"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--official", type=Path, required=True, help="agent-plugin/scripts"
    )
    cli.add_argument(
        "--marketplace", type=Path, required=True, help="skillhub/marketplace"
    )
    cli.add_argument("--history", type=Path, help="Astra 发布工作 directory, optional")
    cli.add_argument(
        "--browser", action="store_true", help="Requires Playwright and Edge"
    )
    with tempfile.TemporaryDirectory(prefix="eg-") as folder:
        verify(cli.parse_args(), Path(folder))
