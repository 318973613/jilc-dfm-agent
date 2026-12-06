"""Dependency-free MCP stdio adapter (pinned compatibility: 2025-11-25).

Official protocol references, checked 2026-12-04:
https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle
https://modelcontextprotocol.io/specification/2025-11-25/basic/transports
https://modelcontextprotocol.io/specification/2025-11-25/server/tools
This implements the initialize-based compatibility protocol, NOT the newer
2026-07-28 stateless protocol. See docs/mcp.md for negotiation and boundaries.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dfm_agent import __version__
from dfm_agent.cli import _grouped_results, stats
from dfm_agent.diff import compare as compare_projects
from dfm_agent.diff import render as render_diff
from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.accept_moves import selection
from dfm_agent.manual_guide import build_guide, render_markdown
from dfm_agent.models import Board
from dfm_agent.net_identity import net_policy
from dfm_agent.parser import parse, parse_all
from dfm_agent.profile_hint import attach as attach_profile_hint
from dfm_agent.profile_hint import text as profile_hint_text
from dfm_agent.render import render_svg
from dfm_agent.report_coverage import check_with_coverage as check
from dfm_agent.report_html import create_report
from dfm_agent.rules.castellated import castellated_policy
from dfm_agent.rules.engine import load_rules, process_findings, recommendation_policy
from dfm_agent.writer import write_applied_actions

PROTOCOL_VERSION = "2025-11-25"
MAX_MESSAGE_BYTES = 1024 * 1024


def _tool(name, description, *, output=False, rules=True, copy=False):
    project_property = {
        "type": "string",
        "minLength": 1,
        "description": (
            "Input .json Board, .eprj2/.epro2 file or .eprj3 directory under --root or --output-dir; "
            "relative paths try --root first, then --output-dir if missing"
        ),
    }
    if name == "dfm_diff":
        properties = {
            "old_project": {**project_property, "description": "旧版本工程路径；仅读取，不写文件"},
            "new_project": {**project_property, "description": "新版本工程路径；仅读取，不写文件"},
            "pcb": {"type": "string", "description": "PCB 名称或从 1 开始的序号；省略时比较全部 PCB"},
            "format": {"type": "string", "enum": ["json", "md"], "default": "json"},
        }
        required = ["old_project", "new_project"]
    else:
        properties = {"project": project_property}
        required = ["project"]
    if rules:
        properties.update(
            profile={"type": "string", "enum": ["auto", "2layer", "4layer", "6layer"],
                     "default": "auto" if name in ("dfm_check", "dfm_manual_guide") else "2layer"},
            edge={"type": "string", "enum": ["cnc", "vcut"], "default": "cnc"},
            process={"type": "string", "enum": ["standard", "fpc"], "default": "standard"},
        )
    if name != "dfm_stats":
        properties["process_option"] = {
            "type": "string", "enum": ["castellated"],
            "description": "显式启用金属化半孔专用复核；省略时关闭专用替代。",
        }
        if name == "dfm_manual_guide":
            properties["edge"] = {"type": "string", "enum": ["cnc", "vcut"], "default": "cnc"}
        properties["net_canonicalize"] = {"type": "boolean", "default": False}
        if name != "dfm_diff":
            properties["recommend_source"] = {
                "type": "string", "enum": ["serviceguide", "capability"], "default": "serviceguide"
            }
    pattern_properties = {}
    if name in ("dfm_diff", "dfm_manual_guide"):
        # Preserve each tool's legacy flat parameter list while exposing applicable
        # CLI policies through standard JSON Schema patternProperties.
        pattern_properties["^net_canonicalize$"] = properties.pop("net_canonicalize")
        pattern_properties["^process_option$"] = properties.pop("process_option")
        if name == "dfm_manual_guide":
            pattern_properties["^edge$"] = properties.pop("edge")
            pattern_properties["^recommend_source$"] = properties.pop("recommend_source")
    if name == "dfm_check":
        properties["strict_coverage"] = {
            "type": "boolean", "default": False,
            "description": "覆盖不完整时返回 gate_failed=true；仍为成功的工具调用。",
        }
        properties["tier"] = {"type": "string", "enum": ["all", "limit"], "default": "all"}
    if name in ("dfm_check", "dfm_manual_guide", "dfm_report_html"):
        spec = {"type": "string", "enum": ["fpc"], "description": "只读 FPC 1oz/0.5oz 完整逐项对照"}
        if name == "dfm_manual_guide":
            pattern_properties["^profile_compare$"] = spec
            pattern_properties["^as_is$"] = {"type": "boolean", "default": False}
            pattern_properties["^writer_audit$"] = {
                "type": "string", "minLength": 1,
                "description": "root/output-dir 内对应输入副本的 fix JSON 审计；须配合 as_is=true",
            }
        else:
            properties["profile_compare"] = spec
    if name == "dfm_manual_guide":
        properties.update(
            pcb={"type": "string", "description": "PCB 名称或从 1 开始的序号；省略时逐板生成"},
            accept_moves={
                "type": "boolean", "default": False,
                "description": "仅在内存试算已由用户确认的全部建议位移；不写回工程。",
            },
            format={"type": "string", "enum": ["md", "json"], "default": "json"},
        )
    if name == "dfm_fix_apply_copy":
        properties["accept_moves"] = {
            "anyOf": [
                {"type": "boolean"},
                {"type": "array", "items": {"type": "string", "pattern": "^(track|via):[0-9]+$"}},
            ],
            "default": False,
            "description": (
                "需用户明确确认后才可传入 accept_moves。先展示 dfm_fix_plan.manual_suggestions 并等待确认；"
                "true 接受全部建议位移，ID 列表仅接受指定 track:N/via:N（从 0 开始），false 或省略不接受。"
                "ID 按每个 PCB 分别匹配；仍须通过 CLI --accept-moves 的验证与写回闸门。"
            ),
        }
    if output:
        properties["output"] = {
            "type": "string",
            "minLength": 1,
            "description": (
                "New project copy path under --output-dir; same suffix as input, outside input directory"
                if copy
                else "New .svg/.html filename relative to --output-dir (no overwrite)"
            ),
        }
        required.append("output")
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
            **({"patternProperties": pattern_properties} if pattern_properties else {}),
        },
        "annotations": {
            "readOnlyHint": not output,
            "destructiveHint": False,
            "idempotentHint": not output,
            "openWorldHint": False,
        },
    }


TOOLS = [
    _tool("dfm_stats", "Read-only board counts and minimum dimensions, in mm.", rules=False),
    _tool("dfm_check", "Offline deterministic DFM check with coverage status; findings and incomplete coverage "
          "are check results, not tool errors. Multi-PCB results include per-board and aggregate coverage."),
    _tool(
        "dfm_diff",
        "Read-only comparison of two project revisions. Use after a board change to see what improved "
        "and whether new DFM errors were introduced; never writes files.",
        rules=False,
    ),
    _tool(
        "dfm_fix_plan",
        "Dry-run repair plan and in-memory verification; never saves the modified board. "
        "manual_suggestions 返回对象、建议 Δx/Δy（move.delta_mm / delta_mil）、状态和原因；"
        "先向用户展示建议并等待确认，需用户明确确认后才可传入 accept_moves 调用 dfm_fix_apply_copy。",
    ),
    _tool(
        "dfm_fix_apply_copy",
        "Apply safe fixes to a new .eprj2/.epro2/.eprj3 copy and recheck offline; no desktop validation. "
        "默认不接受建议位移；先展示 dfm_fix_plan.manual_suggestions 并等待确认。"
        "需用户明确确认后才可传入 accept_moves。",
        output=True,
        copy=True,
    ),
    _tool(
        "dfm_manual_guide",
        "Read-only manual repair checklist for violations remaining after automatic fixes. "
        "复用 guide 的内存试算或 as_is 输入检查，返回分类汇总、孔卡、铜卡和人工操作步骤；不写文件。",
        rules=False,
    ),
    _tool(
        "dfm_render_svg", "Write a new SVG with DFM violation markers in the designated output directory.", output=True
    ),
    _tool(
        "dfm_report_html",
        "Write a new offline HTML DFM report from a Board snapshot; no BOM discovery or model calls.",
        output=True,
    ),
]
TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


class RpcError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _no_links(path):
    """Reject symlink components, including dangling links and Windows junctions."""
    for part in (path, *path.parents):
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError("symbolic links/junctions are not allowed")


def _inside(path, root):
    if not path.is_relative_to(root):
        raise ValueError("path is outside the allowed directory")


class Server:
    def __init__(self, root, output_dir):
        root = Path(root).expanduser().absolute()
        _no_links(root)
        self.root = root.resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("--root must be an existing directory")
        output_dir = Path(output_dir).expanduser()
        if not output_dir.is_absolute():
            output_dir = self.root / output_dir
        _no_links(output_dir.absolute())
        self.output_dir = output_dir.resolve()
        if self.output_dir.exists() and not self.output_dir.is_dir():
            raise ValueError("--output-dir must be a directory")
        if any(p.suffix.lower() == ".eprj3" for p in (self.output_dir, *self.output_dir.parents)):
            raise ValueError("--output-dir cannot be inside an original .eprj3 project")
        self.phase = "new"

    def input_path(self, value):
        path = Path(value).expanduser()
        if ".." in path.parts:
            raise ValueError("parent traversal is not allowed")
        if path.is_absolute():
            candidates = [(path, self.root if path.is_relative_to(self.root) else self.output_dir)]
        else:
            candidates = [(base / path, base) for base in (self.root, self.output_dir)]
        for candidate, base in candidates:
            _no_links(candidate)
            _inside(candidate.resolve(), base)
            try:
                path = candidate.resolve(strict=True)
            except FileNotFoundError:
                continue
            _inside(path, base)
            break
        else:
            raise FileNotFoundError("未找到输入路径，已尝试：" + "、".join(str(p) for p, _ in candidates))
        if path.is_dir():
            if path.suffix.lower() != ".eprj3":
                projects = [p for p in path.iterdir() if p.suffix.lower() == ".eprj3" and p.is_dir()]
                if len(projects) == 1:
                    child = projects[0]
                    _no_links(child)
                    _inside(child.resolve(strict=True), base)
                    raise ValueError(f"输入目录必须是 .eprj3 工程；发现唯一的 .eprj3 子目录，请使用：{child}")
                raise ValueError("input directory must be an .eprj3 project")
            # The folder parser recursively reads JSON. Check the whole tree,
            # without following directory links, before handing it to the parser.
            for directory, dirs, files in os.walk(path, followlinks=False):
                for name in dirs + files:
                    child = Path(directory) / name
                    _no_links(child)
                    mode = child.stat().st_mode
                    if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                        raise ValueError("non-regular project members are not allowed")
        elif not stat.S_ISREG(path.stat().st_mode) or path.suffix.lower() not in (".json", ".eprj2", ".epro2"):
            raise ValueError("input must be a regular .json/.eprj2/.epro2 file or .eprj3 directory")
        return path

    def fix_apply_copy(self, project, destination, options, accept_moves=False):
        if project.suffix.lower() not in (".eprj2", ".epro2", ".eprj3"):
            raise ValueError("copy repair requires .eprj2/.epro2/.eprj3 input")
        output = self.output_path(destination, project, project.suffix.lower())
        input_dir = project if project.is_dir() else project.parent
        if output.is_relative_to(input_dir):
            raise ValueError("output cannot be inside the input directory")
        boards = parse_all(project)
        pairs = []
        applied, manual, suggestions = [], [], []
        for board in boards:
            fix_plan = plan(board, **options)
            suggestions.extend({**item, "pcb_index": len(pairs) + 1} for item in fix_plan["manual_suggestions"])
            _, verification = apply_plan(board, fix_plan, accept_moves=accept_moves, **options)
            pairs.append((board, {"verification": verification}))
        before = sum(len(check(board, **options)["violations"]) for board in boards)
        output.parent.mkdir(parents=True, exist_ok=True)
        _no_links(output)
        _inside(output.resolve(), self.output_dir)
        # Let the existing writer validate a staged copy, then publish with
        # exclusive creation so even a newly introduced output is never replaced.
        with TemporaryDirectory(prefix=".dfm-mcp-", dir=output.parent) as temp:
            staged = Path(temp) / output.name
            written = write_applied_actions(project, staged, pairs, force=False, **options)
            after = (
                sum(len(check(board, **options)["violations"]) for board in parse_all(written))
                if written is not None
                else before
            )
            for index, (_, result) in enumerate(pairs, 1):
                skipped = result["writeback"]["manual_actions"]
                skipped_targets = {(a["action"], a["target"]) for a in skipped}
                manual.extend({**action, "pcb_index": index} for action in skipped)
                for action in result["verification"]["actions"]:
                    if action["status"] == "applied":
                        if written is not None and (action["action"], action["target"]) not in skipped_targets:
                            applied.append({**action, "pcb_index": index})
                    else:
                        manual.append({**action, "pcb_index": index})
            if written is not None:
                _no_links(output)
                if staged.is_dir():
                    output.mkdir()  # Exclusively reserve an empty directory.
                    try:
                        os.replace(staged, output)
                    except Exception:
                        output.rmdir()
                        raise
                else:
                    os.link(staged, output)  # Atomic, fails if any target exists.
        return {
            "source": str(project),
            "output": str(output) if written is not None else None,
            "applied_actions": applied,
            "manual_actions": manual,
            "manual_suggestions": suggestions,
            "violations_before": before,
            "violations_after": after,
            "profile": options["profile"],
            "edge": options["edge"],
            "desktop_verified": False,
        }

    def output_path(self, value, project, suffix):
        path = Path(value).expanduser()
        if ".." in path.parts:
            raise ValueError("parent traversal is not allowed")
        if not path.is_absolute():
            path = self.output_dir / path
        _no_links(path)
        path = path.resolve()
        _inside(path, self.output_dir)
        if path == project or (project.is_dir() and path.is_relative_to(project)):
            raise ValueError("refusing to overwrite or write inside the original project")
        if path.suffix.lower() != suffix:
            raise ValueError(f"output must have {suffix} suffix")
        if path.exists():
            raise ValueError("output already exists; overwriting is forbidden")
        return path

    @staticmethod
    def _arguments(name, args):
        schema = TOOL_MAP[name]["inputSchema"]
        if not isinstance(args, dict):
            raise RpcError(-32602, "arguments must be an object")
        patterns = [(re.compile(pattern), spec) for pattern, spec in schema.get("patternProperties", {}).items()]
        if (
            any(key not in schema["properties"] and not any(pattern.fullmatch(key) for pattern, _ in patterns)
                for key in args)
            or not set(schema["required"]) <= set(args)
        ):
            raise RpcError(-32602, "missing or unknown tool arguments")
        for key, value in args.items():
            spec = schema["properties"].get(key)
            if spec is None:
                spec = next(spec for pattern, spec in patterns if pattern.fullmatch(key))
            if key == "accept_moves":
                if spec.get("type") == "boolean":
                    if not isinstance(value, bool):
                        raise RpcError(-32602, "accept_moves must be a boolean")
                    continue
                if not (
                    isinstance(value, bool)
                    or (isinstance(value, list) and all(isinstance(item, str) for item in value))
                ):
                    raise RpcError(-32602, "accept_moves must be a boolean or an object ID list")
                try:
                    selection(value)
                except ValueError as exc:
                    raise RpcError(-32602, str(exc)) from exc
                continue
            if spec.get("type") == "boolean":
                if not isinstance(value, bool):
                    raise RpcError(-32602, f"{key} must be a boolean")
                continue
            if not isinstance(value, str) or not value.strip() or "\x00" in value:
                raise RpcError(-32602, f"{key} must be a nonempty string")
            if "enum" in spec and value not in spec["enum"]:
                raise RpcError(-32602, f"invalid {key}")
        if name == "dfm_manual_guide":
            if args.get("writer_audit") is not None and not args.get("as_is", False):
                raise RpcError(-32602, "writer_audit requires as_is=true")
            if args.get("as_is", False) and args.get("accept_moves", False):
                raise RpcError(-32602, "as_is cannot be combined with accept_moves=true")

    def manual_guide(self, project, pcb=None, accept_moves=False, as_is=False,
                     writer_audit=None, profile_compare=None, **options):
        from dfm_agent import manual_guide

        if writer_audit is not None:
            try:
                audit_path = self.input_path(writer_audit)
                if audit_path.suffix.lower() != ".json" or not audit_path.is_file():
                    raise ValueError("writer_audit must be a JSON file")
                audit = json.loads(audit_path.read_text(encoding="utf-8"))
                if not isinstance(audit, dict) or not audit or (
                    "pcbs" in audit and (not isinstance(audit["pcbs"], list) or not audit["pcbs"])
                ):
                    raise ValueError("writer_audit must contain a writer result object")
                entries = [p.get("check") if isinstance(p, dict) else None for p in audit["pcbs"]] \
                    if "pcbs" in audit else [audit]
                for entry in entries:
                    writeback = entry.get("writeback") if isinstance(entry, dict) else None
                    if not isinstance(writeback, dict) or not isinstance(writeback.get("output"), str) \
                            or not writeback["output"].strip():
                        raise ValueError("writer_audit requires a writeback output for each PCB")
                    actions = writeback.get("manual_actions", [])
                    if not isinstance(actions, list) or not all(
                        isinstance(a, dict) and isinstance(a.get("target"), str)
                        and isinstance(a.get("reason"), str) for a in actions
                    ):
                        raise ValueError("invalid writer_audit manual_actions")
            except (OSError, ValueError) as exc:
                raise RpcError(-32602, str(exc)) from exc
        else:
            audit_path = None

        def build(board, **kwargs):
            guide = build_guide(board, **kwargs, **options)
            report = check(board, **options)
            attach_profile_hint(board, report, project=project, compare=profile_compare,
                                profile=options["profile"], edge=options["edge"])
            if "profile_hint" in report:
                guide["profile_hint"] = report["profile_hint"]
            return guide

        # Reuse CLI parsing, PCB selection and writer path/PCB attribution checks.
        # None preserves CLI's unconfirmed-move semantics, including Markdown.
        args = argparse.Namespace(project=project, pcb=pcb, output=None, format="json",
                                  accept_moves=True if accept_moves else None, as_is=as_is,
                                  writer_audit=audit_path)
        stream = StringIO()
        try:
            with patch.object(manual_guide, "build_guide", build), redirect_stdout(stream):
                manual_guide.run_cli(args)
            return json.loads(stream.getvalue())
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            if writer_audit is not None:
                raise RpcError(-32602, str(exc)) from exc
            raise

    def call(self, name, args):
        self._arguments(name, args)
        # Scope policies across parsing, planning, verification and writing.
        # Reset even on tool failure so a long-lived server cannot leak options.
        with net_policy(args.get("net_canonicalize", False)), recommendation_policy(
            args.get("recommend_source", "serviceguide")
        ), castellated_policy(args.get("process_option") == "castellated"):
            return self._call(name, args)

    def _call(self, name, args):
        try:
            if name == "dfm_diff":
                old_project = self.input_path(args["old_project"])
                new_project = self.input_path(args["new_project"])
                data = compare_projects(old_project, new_project, args.get("pcb"))
                text = render_diff(data, args.get("format", "json"))
                structured = json.dumps(data, ensure_ascii=False, allow_nan=False)
                return {
                    "content": [{"type": "text", "text": text}],
                    "structuredContent": json.loads(structured),
                    "isError": False,
                }
            project = self.input_path(args["project"])
            output = None
            if name in ("dfm_render_svg", "dfm_report_html"):
                output = self.output_path(args["output"], project, ".svg" if name == "dfm_render_svg" else ".html")
            options = {
                "profile": args.get("profile", "auto" if name in ("dfm_check", "dfm_manual_guide") else "2layer"),
                "edge": args.get("edge", "cnc"),
                "process": args.get("process", "standard"),
            }
            if name == "dfm_manual_guide":
                data = self.manual_guide(
                    project, args.get("pcb"), args.get("accept_moves", False),
                    as_is=args.get("as_is", False), writer_audit=args.get("writer_audit"),
                    profile_compare=args.get("profile_compare"), **options,
                )
            elif name == "dfm_fix_apply_copy":
                data = self.fix_apply_copy(
                    project, args["output"], options, accept_moves=args.get("accept_moves", False)
                )
            elif name != "dfm_check":
                board = Board.from_json(project) if project.suffix.lower() == ".json" else parse(project)
            if name in ("dfm_fix_apply_copy", "dfm_manual_guide"):
                pass
            elif name == "dfm_stats":
                data = stats(board)
            elif name == "dfm_check":
                boards = [Board.from_json(project)] if project.suffix.lower() == ".json" else parse_all(project)
                checks = []
                for board in boards:
                    checked = check(board, **options)
                    attach_profile_hint(board, checked, project=project, compare=args.get("profile_compare"),
                                        profile=options["profile"], edge=options["edge"])
                    checked["tier_counts"] = {
                        tier: sum(v.get("tier") == tier for v in checked["violations"])
                        for tier in ("below_limit", "below_recommended")
                    }
                    if args.get("tier", "all") == "limit":
                        checked["violations"] = [v for v in checked["violations"] if v.get("tier") == "below_limit"]
                        # Match CLI: restore process review/conflict findings after
                        # filtering ordinary findings, using the shared pipeline.
                        _, definitions = load_rules(
                            profile=checked["profile"], edge=options["edge"], process=options["process"]
                        )
                        checked["violations"] = process_findings(
                            board, checked["violations"], {r["kind"]: r for r in definitions},
                            options["process"], options["edge"],
                        )
                    if args.get("strict_coverage", False):
                        checked["gate_failed"] = not checked["coverage"]["complete"]
                    checks.append(checked)
                data = _grouped_results(boards, checks)
                if args.get("strict_coverage", False):
                    data["gate_failed"] = not data["coverage"]["complete"]
            elif name == "dfm_fix_plan":
                fix_plan = plan(board, **options)
                _, verification = apply_plan(board, fix_plan, **options)
                data = {"dry_run": True, "plan": fix_plan, "verification": verification,
                        "manual_suggestions": fix_plan["manual_suggestions"]}
            else:
                if name == "dfm_render_svg":
                    document = render_svg(board, check(board, **options))
                else:
                    # Prevent create_report's convenience BOM discovery from
                    # reading neighbouring files outside the validated input.
                    with TemporaryDirectory(prefix="dfm-mcp-") as temp:
                        source = Path(temp) / "board.snapshot.json"
                        board.to_json(source)
                        rendered = create_report(board, source, Path(temp) / "report.html", agent=False,
                                                 profile_compare=args.get("profile_compare"), **options)
                        document = rendered.read_text(encoding="utf-8")
                output.parent.mkdir(parents=True, exist_ok=True)
                _no_links(output)
                _inside(output.resolve(), self.output_dir)
                # Exclusive creation rejects existing files, hard links and
                # a target introduced after preflight. Never truncate a file.
                with output.open("x", encoding="utf-8") as stream:
                    stream.write(document)
                data = {
                    "output": str(output),
                    "format": output.suffix[1:],
                    "bytes": output.stat().st_size,
                    "source": str(project),
                }
            # Also validates finite numeric output before building a response.
            text = json.dumps(data, ensure_ascii=False, allow_nan=False)
            content = text
            if name == "dfm_manual_guide" and args.get("format", "json") == "md":
                content = "\n".join(
                    render_markdown(g) + ("\n```text\n" + profile_hint_text(g["profile_hint"]) + "\n```\n"
                                          if "profile_hint" in g else "") for g in data["pcbs"]
                )
            return {
                "content": [{"type": "text", "text": content}],
                "structuredContent": json.loads(text),
                "isError": False,
            }
        except RpcError:
            raise
        except Exception as exc:
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}

    def handle(self, message):
        request_id = None
        try:
            if (
                not isinstance(message, dict)
                or message.get("jsonrpc") != "2.0"
                or not isinstance(message.get("method"), str)
            ):
                raise RpcError(-32600, "Invalid Request")
            if "id" in message:
                request_id = message["id"]
                if type(request_id) not in (str, int):
                    request_id = None
                    raise RpcError(-32600, "id must be a string or integer")
            method = message["method"]
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise RpcError(-32602, "params must be an object")
            # Notifications never get responses, and may not invoke tools.
            if "id" not in message:
                if method == "notifications/initialized" and self.phase == "initializing":
                    self.phase = "ready"
                return None
            if method == "ping":
                result = {}
            elif method == "initialize":
                if self.phase != "new":
                    raise RpcError(-32600, "already initialized")
                info = params.get("clientInfo")
                if (
                    not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(info, dict)
                    or not all(isinstance(info.get(k), str) for k in ("name", "version"))
                ):
                    raise RpcError(-32602, "initialize requires protocolVersion, capabilities and clientInfo")
                self.phase = "initializing"
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "dfm-agent", "version": __version__},
                    "instructions": "Offline DFM only. Inputs are read-only. Fix plans are dry-run. "
                    "Write new SVG/HTML files or repaired project copies only under the configured output directory. "
                    "Offline checks do not replace native desktop DRC.",
                }
            elif self.phase != "ready":
                raise RpcError(-32000, "initialize and notifications/initialized are required")
            elif method == "tools/list":
                if params.get("cursor") is not None:
                    raise RpcError(-32602, "no pagination cursor is available")
                result = {"tools": TOOLS}
            elif method == "tools/call":
                name = params.get("name")
                if not isinstance(name, str) or name not in TOOL_MAP:
                    raise RpcError(-32602, "unknown tool")
                with redirect_stdout(sys.stderr):
                    result = self.call(name, params.get("arguments", {}))
            else:
                raise RpcError(-32601, "Method not found")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except RpcError as exc:
            if isinstance(message, dict) and "id" not in message and exc.code != -32600:
                return None
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": exc.code, "message": str(exc)}}


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def serve(server, stdin, stdout):
    """Newline-delimited UTF-8 JSON-RPC; byte streams keep Windows encoding explicit."""
    while True:
        line = stdin.readline(MAX_MESSAGE_BYTES + 1)
        if not line:
            return
        try:
            if len(line) > MAX_MESSAGE_BYTES:
                while line and not line.endswith(b"\n"):
                    line = stdin.readline(MAX_MESSAGE_BYTES + 1)
                raise ValueError("message exceeds 1 MiB")
            message = json.loads(line.decode("utf-8"), parse_constant=_reject_constant)
        except (ValueError, UnicodeError, RecursionError) as exc:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
        else:
            response = server.handle(message)
        if response is not None:
            stdout.write((json.dumps(response, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
            stdout.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline DFM MCP stdio server")
    parser.add_argument("--root", default=".", help="Existing directory containing permitted inputs (default: cwd)")
    parser.add_argument(
        "--output-dir", default="reports/mcp", help="Output directory; relative paths are resolved under --root"
    )
    args = parser.parse_args(argv)
    try:
        server = Server(args.root, args.output_dir)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    try:
        serve(server, sys.stdin.buffer, sys.stdout.buffer)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
