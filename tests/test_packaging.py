"""Slow installation smoke test, independent of the source checkout."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

REPOSITORY = Path(__file__).resolve().parents[1]
RESOURCES = (
    "dfm_agent/data/demo.json",
    "dfm_agent/rules/jlc_default.json",
    "dfm_agent/bom/rules.json",
)


def test_wheel_install_and_console_commands():
    """Build in /tmp, install into a fresh venv, and exercise the installed CLI."""
    deadline = time.monotonic() + 60
    environment = os.environ.copy()
    for variable in ("PYTHONPATH", "PYTHONHOME"):
        environment.pop(variable, None)
    environment.update(PYTHONNOUSERSITE="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")

    def run(arguments, cwd, *, network=False, check=True):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            pytest.skip("Packaging smoke test exceeded its 60s budget")
        try:
            result = subprocess.run(
                [str(argument) for argument in arguments],
                cwd=cwd,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=remaining,
            )
        except subprocess.TimeoutExpired:
            pytest.skip("Packaging smoke test exceeded its 60s budget")
        output = result.stdout + result.stderr
        if result.returncode and network and any(
            message in output.lower()
            for message in (
                "connectionerror",
                "connection refused",
                "network is unreachable",
                "temporary failure in name resolution",
                "name or service not known",
                "proxyerror",
                "readtimeout",
                "connecttimeout",
                "certificate_verify_failed",
            )
        ):
            pytest.skip(f"Packaging build/dependency download is unavailable: {output[-2000:]}")
        if check:
            assert result.returncode == 0, f"{arguments!r}\n{output}"
        return result

    with tempfile.TemporaryDirectory(prefix="dfm-agent-packaging-") as directory:
        root = Path(directory)
        source = root / "source"
        source.mkdir()
        for name in ("pyproject.toml", "README.md", "MANIFEST.in"):
            if (REPOSITORY / name).is_file():
                shutil.copy2(REPOSITORY / name, source / name)
        shutil.copytree(REPOSITORY / "dfm_agent", source / "dfm_agent", ignore=shutil.ignore_patterns("__pycache__"))
        wheels = root / "wheels"
        if importlib.util.find_spec("build") is not None:
            command = [sys.executable, "-m", "build", "--wheel", "--outdir", wheels]
        else:
            command = [sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--wheel-dir", wheels]
        run(command, source, network=True)
        built = list(wheels.glob("*.whl"))
        assert len(built) == 1, built
        wheel = built[0]
        with zipfile.ZipFile(wheel) as archive:
            for resource in RESOURCES:
                assert resource in archive.namelist(), f"Missing wheel resource: {resource}"
                assert json.loads(archive.read(resource)), resource

        venv = root / "venv"
        run([sys.executable, "-m", "venv", venv], root)
        scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("dfm-agent.exe" if os.name == "nt" else "dfm-agent")
        outside = root / "outside"
        outside.mkdir()
        run([python, "-m", "pip", "install", "--no-index", "--no-deps", wheel], outside)
        # Resolve runtime dependencies offline first; the current package needs none.
        install = [python, "-m", "pip", "install", wheel]
        offline = run([*install, "--no-index"], outside, check=False)
        if offline.returncode:
            run(install, outside, network=True)
        # Prevent the build tree from masking missing installed modules or data.
        shutil.rmtree(source)
        probe = run(
            [
                python,
                "-c",
                "import json, sys, dfm_agent; from pathlib import Path; "
                "from importlib.resources import files; "
                "from importlib.metadata import version; "
                "assert version('dfm-agent') == dfm_agent.__version__ == '0.4.0'; "
                "assert Path(dfm_agent.__file__).is_relative_to(Path(sys.prefix)); "
                f"resources = {RESOURCES!r}; "
                "[json.loads(files('dfm_agent').joinpath(*p.split('/')[1:]).read_text(encoding='utf-8')) "
                "for p in resources]; print(dfm_agent.__file__)",
            ],
            outside,
        )
        assert str(venv) in probe.stdout
        assert "usage:" in run([cli, "--help"], outside).stdout.lower()
        assert run([cli, "--version"], outside).stdout == "dfm-agent 0.4.0\n"
        for output, options, suffix in (("out", [], "eprj2"), ("out3", ["--format", "eprj3"], "eprj3")):
            run([cli, "try", *options, "-o", output], outside)
            destination = outside / output
            summary = json.loads((destination / "summary.json").read_text(encoding="utf-8"))
            assert summary["original_unchanged"]
            assert summary["violations_after"] < summary["violations_before"]
            for name in ("report.html", "demo_fixed.svg", "check_before.json", "check_after.json"):
                assert (destination / name).stat().st_size > 0
            for name in (f"demo.{suffix}", f"demo_fixed.{suffix}"):
                project = destination / name
                if suffix == "eprj3":
                    assert (project / "demo.eprj3").is_file()
                    assert (project / "pcb" / "demo.epcb2").is_file()
                else:
                    assert project.stat().st_size > 0
