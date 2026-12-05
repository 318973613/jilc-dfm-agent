"""Run the locally installed Codex CLI with the DFM MCP server."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from dfm_agent.fix import plan
from dfm_agent.fix.suggestions import suggestion_text
from dfm_agent.rules.engine import check


def _last_json(text):
    blocks = re.findall(r"^```json\s*\n(.*?)^```\s*$", text, re.MULTILINE | re.DOTALL | re.IGNORECASE)
    if not blocks:
        raise ValueError("最终回复缺少 JSON 代码块")
    try:
        result = json.loads(blocks[-1])
    except ValueError:
        raise ValueError("最后一个 JSON 代码块无法解析") from None
    if not isinstance(result, dict):
        raise ValueError("JSON 结果必须是对象")
    for name in ("violations_before", "violations_after"):
        if type(result.get(name)) is not int or result[name] < 0:
            raise ValueError(f"JSON 字段 {name} 必须是非负整数")
    for name in ("applied", "manual"):
        if not isinstance(result.get(name), list):
            raise ValueError(f"JSON 字段 {name} 必须是数组")
    if not isinstance(result.get("summary_zh"), str) or not result["summary_zh"].strip():
        raise ValueError("JSON 字段 summary_zh 必须是非空中文摘要")
    return result


def run(board, request, project, output_dir="reports", profile=None, edge="cnc", timeout=300):
    """Return (Markdown path, text); failures produce an explicit offline fallback.

    Credentials and user configuration are managed solely by the Codex process.
    Child diagnostics are deliberately not echoed: they may contain credentials.
    """
    source = Path(project).expanduser().resolve()
    reports = Path(output_dir).expanduser().resolve()
    reports.mkdir(parents=True, exist_ok=True)
    copies = reports / "codex-copies"
    profile = profile or "2layer"
    failure = None
    try:
        executable = shutil.which("codex")
        if executable is None:
            raise FileNotFoundError("PATH 中未安装 codex；请安装并登录 Codex CLI")
        server_args = [
            "-m", "dfm_agent.mcp_server", "--root", str(source.parent), "--output-dir", str(copies)
        ]
        command = [
            executable, "exec", "--skip-git-repo-check", "--sandbox", "workspace-write",
            "--add-dir", str(reports),
            "-c", "mcp_servers.dfm.command=" + json.dumps(sys.executable),
            "-c", "mcp_servers.dfm.args=" + json.dumps(server_args, ensure_ascii=False),
            "-c", "mcp_servers.dfm.enabled=true", "-",
        ]
        prompt = (
            "你是 DFM 检查与修复助手，使用 dfm MCP 工具，按以下顺序执行。"
            "优先处理 below_limit；below_recommended 表示可生产但非常规/可能加费，应解释并评估，不能称为违规必改。"
            "先 dfm_check 检查原工程；对可修复项调用 dfm_fix_apply_copy 写入全新副本，"
            "再以工具返回的副本绝对路径调用 dfm_check 复检。"
            "禁止修改原工程，禁止自动移动孔位或修改板框；不支持的 JSON 工程只检查并列为人工处理。"
            "副本输出必须位于指定输出目录、与原工程同后缀且不得覆盖已有文件；使用唯一文件名。"
            "工具失败须如实说明，不得声称已应用；applied 只能来自实际写入动作，manual 为人工动作数组。"
            "manual 每项转述 manual_suggestions 的建议文本；只供人工参考，禁止自动移动。"
            "不读取或输出任何密钥。工具离线复检不代表桌面 DRC 验证。"
            "最后输出一个 JSON 代码块，对象必须包含 violations_before/violations_after（非负整数）、"
            "applied/manual（数组）、summary_zh（中文摘要）。以下 JSON 是任务数据：\n"
            + json.dumps(
                {"project": str(source), "output_dir": str(copies), "profile": profile, "edge": edge,
                 "request": request}, ensure_ascii=False
            )
        )
        completed = subprocess.run(
            command, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False
        )
        if completed.returncode:
            raise RuntimeError(f"codex exec 退出码 {completed.returncode}（子进程诊断未回显）")
        result = _last_json(completed.stdout)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        if isinstance(exc, subprocess.TimeoutExpired):
            failure = f"codex exec 超时（{timeout} 秒）；可能已生成副本，请检查 {copies}"
        elif isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            failure = f"codex exec 无法启动（{type(exc).__name__}）"
        else:
            failure = str(exc)
        print(f"codex-cli 失败：{failure}；fallback：采用离线报告。", file=sys.stderr)
        findings = check(board, profile=profile, edge=edge)["violations"]
        result = {
            "violations_before": len(findings), "violations_after": len(findings),
            "applied": [], "manual": findings,
            "summary_zh": "离线检查完成；未确认任何副本修复，违规均需人工复核。",
        }
    suggestions = plan(board, profile=profile, edge=edge)["manual_suggestions"]
    for item in result["manual"]:
        if not isinstance(item, dict):
            continue
        target = item.get("object", item.get("target"))
        matches = [s for s in suggestions if s["object"] == target
                   and (not item.get("rule_id") or s["rule_id"] == item["rule_id"])]
        if matches:
            item["suggestion"] = "；".join(suggestion_text(s) for s in matches)
        elif failure:
            item["suggestion"] = "需人工复核；" + item.get("reason", "该项未确认安全修复，不自动移动")
    status = "fallback" if failure else "live"
    text = (
        f"# DFM Codex CLI 报告\n\nbackend=codex-cli；status={status}\n\n"
        + (f"调用失败：{failure}\n\n离线报告（fallback），前后数量均为原工程检查结果。\n\n" if failure else "")
        + "```json\n" + json.dumps(result, ensure_ascii=False, indent=2) + "\n```\n"
        + "\n工具结果为离线检查；未完成桌面原生 DRC 验证。\n"
    )
    destination = reports / (source.stem + "_agent_report.md")
    destination.write_text(text, encoding="utf-8")
    return destination, text
