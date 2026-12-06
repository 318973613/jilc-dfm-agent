"""Exercise real demo CLI runs and deterministic regression/failure exits."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from dfm_agent.quickstart import generate_demo, generate_demo_eprj3
from scripts import regress_fieldtest as regress


@pytest.fixture
def demo(tmp_path):
    directory = tmp_path / "projects"
    directory.mkdir()
    source = generate_demo(directory / "demo.eprj2")
    return directory, source, tmp_path / "baseline.json"


def test_real_update_and_compare(demo, capsys):
    directory, source, baseline = demo
    original = source.read_bytes()
    args = [str(directory), "--baseline", str(baseline)]
    assert regress.main([*args, "--update-baseline"]) == 0
    saved = baseline.read_bytes()
    payload = json.loads(saved)
    results = payload["projects"][source.name]
    assert payload["generated_at"]
    assert set(results) == set(regress.STEPS)
    assert all(item["seconds"] > 0 and item["returncode"] == 0 and item["error"] is None for item in results.values())
    assert results["check"]["violations"] > results["fix"]["violations"]
    assert results["guide"]["violations"] == results["fix"]["violations"]
    # Keep real counts, give subprocess startup a generous deterministic timing budget.
    for item in results.values():
        item["seconds"] *= 100
    baseline.write_text(json.dumps(payload), encoding="utf-8")
    saved = baseline.read_bytes()
    assert regress.main(args) == 0
    assert baseline.read_bytes() == saved
    assert source.read_bytes() == original
    assert "| 工程 |" in capsys.readouterr().out

    results["check"]["violations"] += 1
    baseline.write_text(json.dumps(payload), encoding="utf-8")
    assert regress.main(args) == 1
    assert "🔴" in capsys.readouterr().out

    results["check"]["violations"] -= 1
    results["fix"]["seconds"] = 1e-9
    baseline.write_text(json.dumps(payload), encoding="utf-8")
    assert regress.main(args) == 1
    assert "耗时超过 2 倍" in capsys.readouterr().out


def test_exact_threshold_and_project_changes():
    baseline = {"demo": {step: dict(seconds=1.0, violations=4, error=None) for step in regress.STEPS}}
    current = deepcopy(baseline)
    current["demo"]["check"]["seconds"] = 2.0
    assert not any(regress.compare(current, baseline).values())
    current["demo"]["check"]["seconds"] = 2.00001
    assert regress.compare(current, baseline)["demo", "check"]
    current["demo"]["check"]["seconds"] = 1
    current["demo"]["guide"]["violations"] = 3  # Improvements also require explicit baseline updates.
    assert regress.compare(current, baseline)["demo", "guide"]
    assert all(regress.compare({}, baseline).values())
    assert all(regress.compare(current, {}).values())


def test_failures_continue_and_do_not_replace_baseline(demo, monkeypatch, capsys):
    directory, _, baseline = demo
    baseline.write_text("existing baseline", encoding="utf-8")
    calls = []

    def fail(args, **kwargs):
        calls.append(args)
        if "check" in args:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if "fix" in args:
            return subprocess.CompletedProcess(args, 2, "", "bad project")
        return subprocess.CompletedProcess(args, 0, "not JSON", "")

    monkeypatch.setattr(regress.subprocess, "run", fail)
    assert regress.main([str(directory), "--baseline", str(baseline), "--update-baseline"]) == 1
    assert len(calls) == 3
    assert "--dry-run" in calls[1]
    assert all(args[-2:] == ["--format", "json"] for args in (calls[0], calls[2]))
    assert baseline.read_text() == "existing baseline"
    output = capsys.readouterr().out
    assert "TimeoutExpired" in output and "退出码 2" in output and "JSONDecodeError" in output


def test_grouped_counts_and_invalid_payloads():
    assert (
        regress.violation_count("check", {"pcbs": [{"check": {"violations": [1, 2]}}, {"check": {"violations": [3]}}]})
        == 3
    )
    assert (
        regress.violation_count(
            "fix",
            {
                "pcbs": [
                    {"check": {"verification": {"violations_after": 2}}},
                    {"check": {"verification": {"violations_after": 3}}},
                ]
            },
        )
        == 5
    )
    assert regress.violation_count("guide", {"total": 5, "pcbs": [{}, {}]}) == 5
    for step, payload in [
        ("check", {}),
        ("check", {"pcbs": []}),
        ("guide", {"total": True}),
        ("fix", {"verification": {"violations_after": -1}}),
    ]:
        with pytest.raises((ValueError, KeyError)):
            regress.violation_count(step, payload)


def test_discover_and_eprj3(tmp_path):
    source = generate_demo_eprj3(tmp_path / "demo.eprj3")
    (tmp_path / "notes.json").write_text("{}")
    nested = tmp_path / "nested"
    nested.mkdir()
    generate_demo(nested / "ignored.eprj2")
    assert regress.discover(tmp_path) == [source]
    for step in regress.STEPS:
        result = regress.run_step(source, step, 30)
        assert result["error"] is None
        assert result["violations"] >= 0


@pytest.mark.parametrize("kind", ["missing-baseline", "bad-baseline", "empty-directory", "missing-directory"])
def test_setup_errors_exit_nonzero(demo, kind):
    directory, source, baseline = demo
    if kind == "bad-baseline":
        baseline.write_text('{"schema_version": 1, "projects": {"demo": {}}}')
    elif kind == "empty-directory":
        source.unlink()
    elif kind == "missing-directory":
        directory = directory / "absent"
    assert regress.main([str(directory), "--baseline", str(baseline)]) == 2


def test_script_process_exit(demo):
    directory, _, baseline = demo
    result = subprocess.run(
        [sys.executable, str(Path(regress.__file__)), str(directory), "--baseline", str(baseline)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2
    assert "🔴" in result.stderr
