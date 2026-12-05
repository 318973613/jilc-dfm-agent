"""Local, read-only environment diagnostics; never echo API credentials."""

import importlib
import importlib.metadata
import io
import os
import re
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from dfm_agent import __version__
from dfm_agent.agent.client import VENDORS
from dfm_agent.desktop import find_cli

OPTIONAL_MODULES = ("mcp", "cairosvg")
API_KEY_ENVS = ("OPENAI_API_KEY", *(vendor["key_env"] for vendor in VENDORS.values()))


def _desktop_path():
    explicit = os.environ.get("LCEDA_PRO_PATH")
    if explicit:
        # An explicit but invalid override should be visible, not silently ignored.
        return find_cli(explicit)
    found = find_cli()
    if found:
        return found
    candidates = (
        "/opt/lceda-pro/lceda-pro",
        "/opt/嘉立创EDA专业版/lceda-pro",
        "/opt/easyeda-pro/easyeda-pro",
        "/usr/local/bin/lceda-pro",
        "/Applications/嘉立创EDA专业版.app/Contents/MacOS/lceda-pro",
        "/Applications/JLCEDA Pro.app/Contents/MacOS/lceda-pro",
        "/Applications/EasyEDA Pro.app/Contents/MacOS/easyeda-pro",
        "~/LCEDA-Pro/lceda-pro",
        "~/.local/share/lceda-pro/lceda-pro",
    )
    for name in candidates:
        path = Path(name).expanduser()
        if path.is_file():
            return str(path.resolve())
    return None


def _codex_check():
    executable = shutil.which("codex")
    if not executable:
        return {"name": "codex", "status": "warn", "detail": "PATH 中未找到 codex（仅 agent --backend codex-cli 需要）"}
    try:
        completed = subprocess.run(
            [executable, "--version"], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {"name": "codex", "status": "warn", "detail": "codex --version 无法运行或超时"}
    # Only extract a version, never relay arbitrary subprocess diagnostics.
    match = re.search(r"(?m)^codex(?:-cli)?\s+v?(\d+\.\d+\.\d+(?:[-+][\w.-]+)?)\s*$", completed.stdout)
    if completed.returncode or not match:
        return {"name": "codex", "status": "warn", "detail": "codex --version 失败或未返回有效版本"}
    return {"name": "codex", "status": "pass", "detail": f"{executable} ({match[1]})"}


def diagnose():
    """Return JSON-compatible checks with pass/warn/fail and an aggregate status.

    Missing optional capabilities are warnings: offline DFM does not need them.
    Python < 3.10 fails; an unavailable/broken Codex CLI only warns in the environment check.
    """
    checks = [{
        "name": "python", "status": "pass" if sys.version_info[:2] >= (3, 10) else "fail",
        "detail": ".".join(map(str, sys.version_info[:3])) + " (requires >=3.10)",
    }]
    try:
        version = importlib.metadata.version("dfm-agent")
    except importlib.metadata.PackageNotFoundError:
        version = __version__ + " (source tree)"
    checks.append({"name": "dfm-agent", "status": "pass", "detail": version})
    for module in OPTIONAL_MODULES:
        try:
            # Keep JSON/table output clean even if an optional import prints.
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                importlib.import_module(module)
        except Exception:
            checks.append({"name": f"optional:{module}", "status": "warn", "detail": "不可导入（可选）"})
        else:
            checks.append({"name": f"optional:{module}", "status": "pass", "detail": "可导入"})
    checks.append(_codex_check())
    desktop = _desktop_path()
    checks.append({
        "name": "lceda-pro", "status": "pass" if desktop else "warn",
        "detail": desktop or "未找到桌面客户端；可设置 LCEDA_PRO_PATH",
    })
    for name in API_KEY_ENVS:
        present = bool(os.environ.get(name))
        checks.append({"name": name, "status": "pass" if present else "warn", "detail": "set" if present else "unset"})
    examples = Path(os.environ.get("DFM_EXAMPLE_PROJECTS", "~/LCEDA-Pro/example-projects")).expanduser()
    try:
        available = examples.is_dir() and os.access(examples, os.R_OK | os.X_OK) and any(examples.iterdir())
    except OSError:
        available = False
    checks.append({
        "name": "example-projects", "status": "pass" if available else "warn",
        "detail": f"{examples}（{'可用' if available else '不可用或为空；可设置 DFM_EXAMPLE_PROJECTS'}）",
    })
    status = "fail" if any(row["status"] == "fail" for row in checks) else (
        "warn" if any(row["status"] == "warn" for row in checks) else "pass"
    )
    return {"status": status, "checks": checks}


def format_table(report):
    """Render the same checks as a plain Markdown table."""
    def cell(value):
        return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    lines = ["| 检查项 | 状态 | 详情 |", "| --- | --- | --- |"]
    lines.extend("| " + " | ".join(cell(row[key]) for key in ("name", "status", "detail")) + " |"
                 for row in report["checks"])
    lines.append(f"总状态：{report['status']}（有 fail 退出 1，否则 0；warn 不阻止离线功能）")
    return "\n".join(lines)
