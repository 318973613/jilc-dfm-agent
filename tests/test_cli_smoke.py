"""Exercise both installed CLI entry points without a desktop or model service."""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "tests/fixtures/bad_board.json"
BOM = ROOT / "tests/fixtures/bom_bad.json"
SNAPSHOT = ROOT / "data/jlc_parts_snapshot.csv"


@pytest.fixture(params=["module", "console"])
def cli(request, tmp_path):
    if request.param == "module":
        prefix = [sys.executable, "-m", "dfm_agent"]
    else:
        executable = shutil.which("dfm-agent")
        if executable is None:
            scripts = [sysconfig.get_path("scripts")]
            user_scheme = sysconfig.get_preferred_scheme("user")
            scripts.append(sysconfig.get_path("scripts", scheme=user_scheme))
            for directory in scripts:
                candidate = Path(directory) / ("dfm-agent.exe" if os.name == "nt" else "dfm-agent")
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    executable = str(candidate)
                    break
        if executable is None:
            pytest.skip("Console entry point unavailable; install with python -m pip install -e '.[dev]'")
        prefix = [executable]
    env = os.environ.copy()
    for key in ("OPENAI_API_KEY", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "ZHIPU_API_KEY", "MOONSHOT_API_KEY"):
        env[key] = ""  # Force offline mode, even on a developer's machine.
    for key in ("DFM_VENDOR", "DFM_API_KEY_ENV", "DFM_MODEL", "DASHSCOPE_WORKSPACE_ID"):
        env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONPATH", None)

    def invoke(*args):
        result = subprocess.run(
            [*prefix, *map(str, args)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return result.stdout

    return invoke


def test_cli_version(cli):
    assert cli("--version") == "dfm-agent 0.4.0\n"


def test_cli_stats(cli):
    result = json.loads(cli("stats", BOARD))
    assert result["units"] == "mm"
    assert result["counts"] == {
        "tracks": 3,
        "vias": 1,
        "pads": 0,
        "texts": 1,
        "board_outline": 1,
    }
    assert result["min_track_width_mm"] == pytest.approx(0.08)
    assert result["min_via_hole_mm"] == pytest.approx(0.3)


def test_cli_check(cli):
    result = json.loads(cli("check", BOARD))
    assert result["units"] == "mm"
    assert result["layers"] == 2 and result["copper"] == "1oz"
    findings = {v["rule_id"]: v for v in result["violations"]}
    assert {"min_track_width", "min_clearance", "min_via_annular_ring"} <= findings.keys()
    assert findings["min_track_width"]["object"] == "track:0"
    assert findings["min_track_width"]["measured_mm"] == pytest.approx(0.08)
    assert findings["min_track_width"]["source"]


def test_cli_fix_dry_run(cli):
    original = BOARD.read_bytes()
    result = json.loads(cli("fix", BOARD, "--dry-run"))
    assert result["plan"]["actions"]
    verification = result["verification"]
    assert verification["network_unchanged"] is True
    assert verification["violations_after"] < verification["violations_before"]
    assert {"applied", "manual_review"} <= {a["status"] for a in verification["actions"]}
    assert len(verification["remaining_violations"]) == verification["violations_after"]
    assert BOARD.read_bytes() == original


def test_cli_chinese_summaries(cli):
    original = BOARD.read_bytes()
    checked = cli("check", BOARD, "--format", "text")
    assert "DFM 检查摘要" in checked and "发现违规：" in checked
    assert "测量 0.0800 mm；阈值 0.1270 mm" in checked
    fixed = cli("fix", BOARD, "--dry-run", "--format", "text")
    assert "修复试算摘要（dry-run，未写回工程）" in fixed
    assert "试算通过：" in fixed and "人工复核：" in fixed
    assert "原因：" in fixed and "网络连接保持不变：是" in fixed
    assert "0.4600 mm → 0.5000 mm" in fixed
    assert BOARD.read_bytes() == original


@pytest.mark.parametrize("command", ["stats", "check", "fix"])
def test_cli_rounds_output_only(monkeypatch, capsys, command):
    from copy import deepcopy

    from dfm_agent import cli as module

    precise = 1.0998199999999998
    action = {"target": "pad:0", "before": (precise, 0.123456), "after": None}
    plan = {"actions": [action]}
    report = {
        "measured_mm": precise,
        "threshold_mm": 0.123456,
        "location": [precise, -0.00000001],
        "count": 2,
        "ok": True,
    }
    snapshot = deepcopy((plan, report))
    monkeypatch.setattr(module, "plan", lambda *a, **k: plan)

    def apply(board, received, *args, **kwargs):
        assert received is plan
        assert received["actions"][0]["before"][0] == precise
        return board, report

    monkeypatch.setattr(module, "apply_plan", apply)
    monkeypatch.setattr(module, "check", lambda *a, **k: report)
    monkeypatch.setattr(module, "stats", lambda *a: report)
    monkeypatch.setattr(sys, "argv", ["dfm-agent", command, str(BOARD)])
    module.main()
    stdout = capsys.readouterr().out
    result = json.loads(stdout)
    displayed = result["verification"] if command == "fix" else result
    assert displayed == {
        "measured_mm": 1.0998,
        "threshold_mm": 0.1235,
        "location": [1.0998, 0.0],
        "count": 2,
        "ok": True,
    }
    assert "1.0998199999999998" not in stdout and "-0.0" not in stdout
    if command == "fix":
        assert result["plan"]["actions"][0]["before"] == [1.0998, 0.1235]
    assert (plan, report) == snapshot


def test_cli_bom(cli, tmp_path):
    extracted = tmp_path / "bom.json"
    result = json.loads(cli("bom", BOM, "--snapshot", SNAPSHOT, "--output", extracted))
    assert result["is_sample"] is True
    assert result["units"] == "件"
    assert result["snapshot"] == str(SNAPSHOT)
    assert {(v["rule_id"], v["object"]) for v in result["violations"]} >= {
        ("bom_missing_part_number", "R1"),
        ("bom_zero_stock", "C1"),
        ("bom_package_mismatch", "U1"),
    }
    assert json.loads(extracted.read_text(encoding="utf-8")) == json.loads(BOM.read_text(encoding="utf-8"))


def test_cli_agent_offline(cli, tmp_path):
    request = "总结违规并提出修复顺序"
    stdout = cli("agent", BOARD, request)
    assert "报告已写入" in stdout
    report = tmp_path / "reports/bad_board_agent_report.md"
    assert str(Path("reports") / report.name) in stdout
    text = report.read_text(encoding="utf-8")
    assert "# DFM 检查报告" in text
    assert request in text and str(BOARD) in text
    assert "条违规" in text and "修复计划摘要" in text and "dry-run" in text
    assert "模型调用失败" not in text


@pytest.mark.parametrize("vendor", ["openai", "deepseek", "dashscope", "glm", "kimi"])
def test_cli_vendor_offline(cli, tmp_path, vendor):
    stdout = cli("agent", BOARD, "检查", "--vendor", vendor)
    assert "报告已写入" in stdout
    text = (tmp_path / "reports/bad_board_agent_report.md").read_text(encoding="utf-8")
    assert "离线模板" in text and "status=offline" in text and "HTTP 请求=0" in text
    output = tmp_path / "report.html"
    stdout = cli("report", BOARD, "--agent", "--vendor", vendor, "-o", output)
    assert "HTML 报告已写入" in stdout
    assert "未调用模型；当前未配置 API 密钥" in output.read_text(encoding="utf-8")


def test_cli_render(cli, tmp_path):
    report = tmp_path / "check.json"
    report.write_text(cli("check", BOARD), encoding="utf-8")
    output = tmp_path / "preview.svg"
    stdout = cli("render", BOARD, "--check", report, "-o", output)
    assert "SVG 已写入" in stdout
    root = ET.parse(output).getroot()
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    findings = json.loads(report.read_text(encoding="utf-8"))["violations"]
    assert len(root.findall(".//*[@class='violation']")) == len(findings)


def test_cli_render_without_check(cli, tmp_path):
    output = tmp_path / "board.svg"
    cli("render", BOARD, "-o", output)
    root = ET.parse(output).getroot()
    assert root.find(".//*[@id='legend']") is not None
    assert not root.findall(".//*[@class='violation']")


def test_console_fixture_falls_back_to_scripts(monkeypatch, tmp_path):
    from types import SimpleNamespace

    default_scripts = tmp_path / "default"
    user_scripts = tmp_path / "user"
    user_scripts.mkdir()
    executable = user_scripts / ("dfm-agent.exe" if os.name == "nt" else "dfm-agent")
    executable.write_text("placeholder", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(sysconfig, "get_preferred_scheme", lambda _: "test_user")
    monkeypatch.setattr(
        sysconfig, "get_path", lambda name, scheme=None: str(user_scripts if scheme else default_scripts)
    )
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    invoke = cli.__wrapped__(SimpleNamespace(param="console"), tmp_path)
    assert invoke("--help") == "ok"
    assert calls[0][0] == str(executable)


def test_console_fixture_skips_if_uninstalled(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(sysconfig, "get_preferred_scheme", lambda _: "test_user")
    monkeypatch.setattr(sysconfig, "get_path", lambda *args, **kwargs: str(tmp_path / "missing"))
    with pytest.raises(pytest.skip.Exception, match="Console entry point unavailable"):
        cli.__wrapped__(SimpleNamespace(param="console"), tmp_path)
