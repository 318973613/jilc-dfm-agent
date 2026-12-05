"""Keep documented CLI examples in sync with the argparse interface."""

import argparse
import contextlib
import io
import re
import shlex
from pathlib import Path

import pytest

from dfm_agent import cli

ROOT = Path(__file__).resolve().parents[1]
FENCE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.DOTALL)
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
VARIABLE_RE = re.compile(r"\$(?:\{([^}]+)\}|([A-Za-z_][A-Za-z0-9_]*))")
PLACEHOLDER_RE = re.compile(r"<([^<>]+)>")


class _ParserCaptured(Exception):
    pass


def _cli_parser(monkeypatch):
    captured = {}

    def capture_parse_args(parser, *args, **kwargs):
        captured["parser"] = parser
        raise _ParserCaptured

    with monkeypatch.context() as patch:
        patch.setattr(argparse.ArgumentParser, "parse_args", capture_parse_args)
        with pytest.raises(_ParserCaptured):
            cli._main()
    return captured["parser"]


def _doc_paths():
    return [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), ROOT / "skill/SKILL.md"]


def _code_commands(path):
    text = path.read_text(encoding="utf-8")
    for block in FENCE_RE.findall(text):
        pending = ""
        start_line = 0
        for line_number, line in enumerate(block.splitlines(), start=1):
            stripped = line.strip()
            if not pending:
                start_line = line_number
            continued = stripped.endswith("\\")
            pending += stripped[:-1] + " " if continued else stripped
            if continued:
                continue
            if pending:
                tokens = _tokens(pending)
                command = _cli_arguments(tokens)
                if command is not None:
                    yield start_line, command
            pending = ""
        if pending:
            tokens = _tokens(pending)
            command = _cli_arguments(tokens)
            if command is not None:
                yield start_line, command


def _tokens(line):
    try:
        return shlex.split(line, comments=True, posix=True)
    except ValueError:
        return []


def _cli_arguments(tokens):
    """Return CLI argv for a command using the installed dfm-agent entry point."""
    while tokens and ASSIGNMENT_RE.match(tokens[0]):
        tokens = tokens[1:]
    if not tokens:
        return None
    if tokens[0] == "dfm-agent":
        arguments = tokens[1:]
    elif tokens[:3] == ["python", "-m", "dfm_agent"]:
        arguments = tokens[3:]
    elif tokens[:3] == ["python", "-m", "dfm_agent.cli"]:
        arguments = tokens[3:]
    else:
        return None

    # Shell redirections are output plumbing, not argparse arguments.
    for index, token in enumerate(arguments):
        if token in (">", ">>", "<", "2>", "2>>"):
            arguments = arguments[:index]
            break
    return [_fake_value(token) for token in arguments]


def _fake_value(token):
    token = VARIABLE_RE.sub(lambda match: "/tmp/doc-path", token)
    token = re.sub(r"^~/", "/tmp/", token)

    def replace_placeholder(match):
        value = match.group(1)
        if "|" in value:
            choices = value.split("|")
            return "2layer" if "2layer" in choices else choices[0]
        if value.startswith(("工程", "source", "copy", "修复", "board", "project")):
            return "/tmp/project.eprj2"
        return "/tmp/doc-path"

    return PLACEHOLDER_RE.sub(replace_placeholder, token)


def test_documented_cli_commands_match_argparse(monkeypatch):
    parser = _cli_parser(monkeypatch)
    failures = []

    for path in _doc_paths():
        for line_number, arguments in _code_commands(path):
            stdout = io.StringIO()
            stderr = io.StringIO()
            try:
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    parser.parse_args(arguments)
            except SystemExit as exc:
                if exc.code == 0:
                    continue
                failures.append(
                    f"{path.relative_to(ROOT)}:{line_number}: {' '.join(arguments)}\n{stderr.getvalue().strip()}"
                )

    assert not failures, "Invalid documented CLI command(s):\n" + "\n".join(failures)
