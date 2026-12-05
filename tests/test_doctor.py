"""Deterministic environment diagnostics; no desktop or credentials required."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from dfm_agent import cli, doctor


@pytest.fixture(autouse=True)
def environment(monkeypatch, tmp_path):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/codex" if name == "codex" else None)
    monkeypatch.setattr(
        doctor.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="codex-cli 1.2.3\n")
    )
    monkeypatch.setattr(doctor.importlib, "import_module", lambda name: object())
    monkeypatch.setattr(doctor, "_desktop_path", lambda: None)
    monkeypatch.setattr(doctor.sys, "version_info", (3, 10, 0))
    monkeypatch.setenv("DFM_EXAMPLE_PROJECTS", str(tmp_path / "absent"))
    for key in doctor.API_KEY_ENVS:
        monkeypatch.delenv(key, raising=False)


def rows():
    return {row["name"]: row for row in doctor.diagnose()["checks"]}


def invoke(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["dfm-agent", "doctor", *args])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    captured = capsys.readouterr()
    assert not captured.err
    return exc.value.code, captured.out


def test_missing_codex(monkeypatch, capsys):
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    code, output = invoke(monkeypatch, capsys)
    assert code == 0
    assert "| codex | warn |" in output


@pytest.mark.parametrize("output_format", ["table", "json"])
def test_keys_set_unset_without_values(monkeypatch, capsys, output_format):
    secret = "never-print-this-secret"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    monkeypatch.setenv("MOONSHOT_API_KEY", "")
    code, output = invoke(monkeypatch, capsys, "--format", output_format)
    assert code == 0
    assert secret not in output
    checks = rows()
    assert checks["OPENAI_API_KEY"]["detail"] == "set"
    for name in doctor.API_KEY_ENVS[1:]:
        assert checks[name]["detail"] == "unset"
        assert checks[name]["status"] == "warn"
    assert all(name in output for name in doctor.API_KEY_ENVS)


def test_json_structure_and_warn_exit_zero(monkeypatch, capsys):
    code, output = invoke(monkeypatch, capsys, "--format", "json")
    report = json.loads(output)
    assert code == 0 and report["status"] == "warn"
    assert isinstance(report["checks"], list)
    assert len({row["name"] for row in report["checks"]}) == len(report["checks"])
    for row in report["checks"]:
        assert set(row) == {"name", "status", "detail"}
        assert row["status"] in {"pass", "warn", "fail"}
        assert isinstance(row["detail"], str)
    checks = {row["name"]: row for row in report["checks"]}
    assert "1.2.3" in checks["codex"]["detail"]
    assert checks["lceda-pro"]["status"] == "warn"


def test_python_too_old_fails(monkeypatch, capsys):
    monkeypatch.setattr(doctor.sys, "version_info", (3, 9, 20))
    code, output = invoke(monkeypatch, capsys, "--format", "json")
    assert code == 1
    assert json.loads(output)["status"] == "fail"
    assert rows()["python"]["status"] == "fail"


def test_optional_import_failure_warns(monkeypatch):
    def broken_import(name):
        raise RuntimeError("private diagnostic should not be displayed")

    monkeypatch.setattr(doctor.importlib, "import_module", broken_import)
    report = doctor.diagnose()
    assert report["status"] == "warn"
    assert rows()["optional:mcp"]["status"] == "warn"
    assert "private diagnostic" not in json.dumps(report)


@pytest.mark.parametrize("failure", ["timeout", "oserror", "returncode", "invalid"])
def test_codex_version_failure(monkeypatch, capsys, failure):
    def run(*args, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args[0], 5, stderr="secret")
        if failure == "oserror":
            raise OSError("secret")
        return SimpleNamespace(returncode=1 if failure == "returncode" else 0, stdout="secret")

    monkeypatch.setattr(doctor.subprocess, "run", run)
    code, output = invoke(monkeypatch, capsys, "--format", "json")
    data = json.loads(output)
    assert code == 0 and data["status"] != "fail"
    assert {r["name"]: r for r in data["checks"]}["codex"]["status"] == "warn"
    assert "secret" not in output


def test_examples_available_from_other_cwd(monkeypatch, tmp_path):
    examples = tmp_path / "examples"
    examples.mkdir()
    monkeypatch.setenv("DFM_EXAMPLE_PROJECTS", str(examples))
    assert rows()["example-projects"]["status"] == "warn"
    (examples / "board.eprj2").write_text("fixture", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert rows()["example-projects"]["status"] == "pass"


def test_desktop_explicit_path(monkeypatch, tmp_path):
    monkeypatch.undo()
    executable = tmp_path / "lceda-pro"
    executable.write_text("fixture", encoding="utf-8")
    monkeypatch.setenv("LCEDA_PRO_PATH", str(executable))
    assert doctor._desktop_path() == str(executable.resolve())
    monkeypatch.setenv("LCEDA_PRO_PATH", str(tmp_path / "missing"))
    assert doctor._desktop_path() is None


def test_source_version_fallback(monkeypatch):
    def missing(name):
        raise doctor.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(doctor.importlib.metadata, "version", missing)
    assert rows()["dfm-agent"]["detail"] == doctor.__version__ + " (source tree)"


def test_all_pass(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(doctor, "_desktop_path", lambda: "/opt/lceda-pro/lceda-pro")
    for name in doctor.API_KEY_ENVS:
        monkeypatch.setenv(name, "secret")
    (tmp_path / "board.eprj2").write_text("fixture", encoding="utf-8")
    monkeypatch.setenv("DFM_EXAMPLE_PROJECTS", str(tmp_path))
    code, output = invoke(monkeypatch, capsys, "--format", "json")
    assert code == 0 and json.loads(output)["status"] == "pass"
    assert "secret" not in output
