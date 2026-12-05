"""Exercise the real subprocess boundary without a model or credentials."""

import json
import sys
from pathlib import Path

import pytest

from dfm_agent.agent.codex_backend import _last_json, run
from dfm_agent.models import Board

SOURCE = Path(__file__).parent / "fixtures/bad_board.json"
RESULT = {
    "violations_before": 6,
    "violations_after": 2,
    "applied": [{"action": "widen_track"}],
    "manual": [{"reason": "人工移动孔位"}],
    "summary_zh": "已写入副本并复检，仍有两项需人工处理。",
}


def fake_codex(tmp_path, monkeypatch, stdout, exit_code=0):
    binary = tmp_path / "bin"
    binary.mkdir()
    capture = tmp_path / "invocation.json"
    executable = binary / "codex"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        f"Path({str(capture)!r}).write_text(json.dumps({{'argv': sys.argv[1:], 'prompt': sys.stdin.read()}}))\n"
        f"print({stdout!r})\n"
        "print('private child diagnostics', file=sys.stderr)\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary))
    return capture


def test_success_uses_last_json_and_mcp_config(tmp_path, monkeypatch, capsys):
    reply = '```json\n{"draft": true}\n```\n最终结果：\n```json\n' + json.dumps(RESULT) + "\n```\n"
    capture = fake_codex(tmp_path, monkeypatch, reply)
    path, text = run(Board.from_json(SOURCE), "检查并修复", SOURCE, tmp_path / "reports", profile="4layer", edge="vcut")
    assert path.read_text(encoding="utf-8") == text
    assert "status=live" in text and "fallback" not in text
    assert _last_json(text) == RESULT
    call = json.loads(capture.read_text())
    argv, prompt = call["argv"], call["prompt"]
    assert argv[:5] == ["exec", "--skip-git-repo-check", "--sandbox", "workspace-write", "--add-dir"]
    assert not any("dangerously" in arg for arg in argv)
    configs = [argv[i + 1] for i, arg in enumerate(argv) if arg == "-c"]
    config = dict(item.split("=", 1) for item in configs)
    assert json.loads(config["mcp_servers.dfm.command"]) == sys.executable
    server_args = json.loads(config["mcp_servers.dfm.args"])
    assert server_args == [
        "-m", "dfm_agent.mcp_server", "--root", str(SOURCE.resolve().parent),
        "--output-dir", str(tmp_path / "reports/codex-copies"),
    ]
    assert prompt.index("先 dfm_check") < prompt.index("dfm_fix_apply_copy") < prompt.index("复检")
    assert '"profile": "4layer"' in prompt and '"edge": "vcut"' in prompt
    assert str(SOURCE.resolve()) in prompt
    assert not capsys.readouterr().err


@pytest.mark.parametrize(
    ("reply", "exit_code", "message"),
    [
        ("```json\n{bad json}\n```", 0, "无法解析"),
        ("no JSON", 0, "缺少 JSON"),
        ("```json\n{}\n```", 0, "violations_before"),
        ("", 7, "退出码 7"),
    ],
)
def test_failure_falls_back(tmp_path, monkeypatch, capsys, reply, exit_code, message):
    fake_codex(tmp_path, monkeypatch, reply, exit_code)
    _, text = run(Board.from_json(SOURCE), "检查", SOURCE, tmp_path / "reports")
    assert "status=fallback" in text and message in text
    result = _last_json(text)
    assert result["violations_before"] == result["violations_after"] == 6
    assert result["applied"] == [] and len(result["manual"]) == 6
    assert all(item.get("suggestion") for item in result["manual"])
    error = capsys.readouterr().err
    assert message in error and "fallback" in error
    assert "private child diagnostics" not in text + error


def test_not_installed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    path, text = run(Board.from_json(SOURCE), "检查", SOURCE, tmp_path / "reports")
    assert path.exists() and "status=fallback" in text
    assert "未安装 codex" in text and "未安装 codex" in capsys.readouterr().err


def test_invalid_last_block_does_not_use_earlier_valid_json():
    with pytest.raises(ValueError, match="无法解析"):
        _last_json("```json\n" + json.dumps(RESULT) + "\n```\n```json\n{invalid}\n```\n")


def test_cli_codex_does_not_construct_api_client(tmp_path, monkeypatch, capsys):
    from dfm_agent import cli
    from dfm_agent.agent import client

    fake_codex(tmp_path, monkeypatch, "```json\n" + json.dumps(RESULT) + "\n```")

    def forbidden_client(*args, **kwargs):
        pytest.fail("codex-cli must not construct an API client or read its credentials")

    monkeypatch.setattr(client, "OpenAIClient", forbidden_client)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["dfm-agent", "agent", str(SOURCE.resolve()), "检查", "--backend", "codex-cli"])
    cli.main()
    assert "报告已写入" in capsys.readouterr().out
    assert "status=live" in (tmp_path / "reports/bad_board_agent_report.md").read_text(encoding="utf-8")


def test_live_manual_item_has_deterministic_suggestion(tmp_path, monkeypatch):
    from dfm_agent.fix import plan
    from dfm_agent.fix.suggestions import suggestion_text

    board = Board.from_json(SOURCE)
    suggestion = plan(board)['manual_suggestions'][0]
    result = {**RESULT, 'manual': [{'rule_id': suggestion['rule_id'], 'object': suggestion['object']}]}
    fake_codex(tmp_path, monkeypatch, '```json\n' + json.dumps(result) + '\n```')
    _, report = run(board, '检查', SOURCE, tmp_path / 'reports')
    assert _last_json(report)['manual'][0]['suggestion'] == suggestion_text(suggestion)
