"""Generate an original SQLite demo and exercise the public CLI entirely offline."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from importlib.resources import files
from pathlib import Path


def generate_demo(output):
    """Synthesize native EPRJ2 records from our packaged millimetre geometry.

    Exclusive creation protects existing projects. No editor, network, or local
    sample project is needed; this function is also the reproducible generator.
    """
    output = Path(output)
    geometry = json.loads(files("dfm_agent").joinpath("data/demo.json").read_text(encoding="utf-8"))

    def mil(value):
        return value / 0.0254

    def line(uid, net, layer, start, end, width):
        return ["LINE", uid, 0, net, layer, *map(mil, start), *map(mil, end), mil(width)]

    records = [["DOCTYPE", "PCB"], ["LAYER", 1, "SIGNAL", "Top Layer", 3], ["LAYER", 2, "SIGNAL", "Bottom Layer", 3]]
    w, h = geometry["size"]
    corners = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    records.extend(
        line(f"outline-{i}", "", 11, a, b, 0.05) for i, (a, b) in enumerate(zip(corners, corners[1:], strict=False))
    )
    records.extend(line(t["id"], t["net"], 1, t["start"], t["end"], t["width"]) for t in geometry["tracks"])
    records.extend(
        ["VIA", v["id"], 0, v["net"], 12, *map(mil, v["xy"]), mil(v["hole"]), mil(v["diameter"])]
        for v in geometry["vias"]
    )
    records.extend(
        ["PAD", p["id"], 0, p["net"], 1, "1", *map(mil, p["xy"]), 0, None, ["RECT", *map(mil, p["size"])]]
        for p in geometry["pads"]
    )
    records.extend(
        ["STRING", t["id"], 0, 3, *map(mil, t["xy"]), t["text"], 0, mil(t["height"]), mil(t["width"])]
        for t in geometry["texts"]
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb"):
        pass
    try:
        with sqlite3.connect(output) as db:
            db.execute(
                "CREATE TABLE documents (uuid TEXT PRIMARY KEY, docType INTEGER, display_title TEXT, dataStr TEXT)"
            )
            db.execute(
                "INSERT INTO documents VALUES (?, 3, ?, ?)",
                (
                    "dfm-original-demo",
                    "原创离线演示板",
                    "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
                ),
            )
    except Exception:
        output.unlink()
        raise
    return output


def generate_demo_eprj3(output):
    """Synthesize a minimal folder-based EPRJ3 project with two DFM findings."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    pcb_dir = output / "pcb"
    pcb_dir.mkdir()
    uuid = "0123456789abcdef"
    (output / "demo.eprj3").write_text(
        json.dumps(
            {"format": "folder", "profile": {"pcbs": {uuid: {"uuid": uuid, "title": "原创离线演示板"}}}},
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    def record(kind, ticket, ident, value):
        head = {"type": kind, "ticket": ticket, "id": ident}
        return json.dumps(head, separators=(",", ":")) + "||" + json.dumps(value, separators=(",", ":")) + "|"

    rows = [
        ("DOCHEAD", None, None, {"docType": "PCB", "uuid": uuid}),
        ("META", 1, "META", {"title": "原创离线演示板"}),
        ("LAYER", 2, '["LAYER",1]', {"layerId": 1, "layerType": "TOP", "layerName": "Top Layer", "use": True}),
        (
            "LAYER",
            3,
            '["LAYER",2]',
            {"layerId": 2, "layerType": "BOTTOM", "layerName": "Bottom Layer", "use": True},
        ),
        (
            "POLY",
            4,
            "outline",
            {"layerId": 11, "width": 10, "path": ["R", 0, 0, 4000, 3000, 0, 0], "polyType": "BOARD_OUTLINE"},
        ),
        (
            "LINE",
            5,
            "thin-track",
            {
                "netName": "N1",
                "layerId": 1,
                "startX": 100,
                "startY": 100,
                "endX": 1000,
                "endY": 100,
                "width": 2,
            },
        ),
        (
            "VIA",
            6,
            "small-ring-via",
            {
                "netName": "N1",
                "layerId": 12,
                "centerX": 1500,
                "centerY": 1000,
                "holeDiameter": 12,
                "viaDiameter": 13,
            },
        ),
    ]
    text = "\n".join(record(*row) for row in rows) + "\n"
    (pcb_dir / "demo.epcb2").write_text(text, encoding="utf-8")
    return output


def _project_hash(project):
    project = Path(project)
    if project.is_file():
        return hashlib.sha256(project.read_bytes()).hexdigest()
    digest = hashlib.sha256()
    for path in sorted(item for item in project.rglob("*") if item.is_file()):
        digest.update(path.relative_to(project).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run_quickstart(output="out", project_format="eprj2"):
    """Run stats → check → dry-run → apply → recheck → render → report."""
    if project_format not in ("eprj2", "eprj3"):
        raise ValueError("format 必须为 eprj2 或 eprj3")
    directory = Path(output).expanduser().absolute()
    directory.mkdir(parents=True, exist_ok=True)
    extension = project_format
    names = (
        f"demo.{extension}",
        f"demo_fixed.{extension}",
        "stats.json",
        "check_before.json",
        "fix_dry_run.json",
        "fix_apply.json",
        "check_after.json",
        "demo_fixed.svg",
        "report.html",
        "summary.json",
    )
    # Never overwrite projects or results from a previous run accidentally.
    for name in names:
        if (directory / name).exists():
            raise FileExistsError(f"输出文件已存在：{directory / name}；请使用新的输出目录")
    source, fixed = directory / names[0], directory / names[1]
    if project_format == "eprj3":
        print("生成原创双层 EPRJ3 文件夹演示工程（细线、过孔焊环不足）…", flush=True)
        generate_demo_eprj3(source)
    else:
        print("生成原创双层演示工程（细线、近距、焊环不足、小丝印、铜近板边）…", flush=True)
        generate_demo(source)
    original_hash = _project_hash(source)

    def command(label, arguments, json_name=None):
        print(label, flush=True)
        result = subprocess.run(
            [sys.executable, "-m", "dfm_agent", *map(str, arguments)], capture_output=True, text=True, encoding="utf-8"
        )
        if result.returncode:
            raise RuntimeError(f"{label}失败：{result.stderr.strip() or result.stdout.strip()}")
        if json_name:
            value = json.loads(result.stdout)
            (directory / json_name).write_text(result.stdout, encoding="utf-8")
            return value
        if result.stdout.strip():
            print(result.stdout.strip(), flush=True)

    command("[1/7] stats：统计板上对象", ["stats", source], "stats.json")
    before = command("[2/7] check：自动选择工艺档位", ["check", source, "--profile", "auto"], "check_before.json")
    command("[3/7] fix --dry-run：试算安全修复", ["fix", source, "--dry-run"], "fix_dry_run.json")
    command("[4/7] fix --apply：写入修复副本", ["fix", source, "--apply", "-o", fixed], "fix_apply.json")
    after = command("[5/7] check：从修复副本重新读取并复检", ["check", fixed, "--profile", "auto"], "check_after.json")
    command(
        "[6/7] render：生成违规定位预览",
        ["render", fixed, "--check", directory / "check_after.json", "-o", directory / "demo_fixed.svg"],
    )
    command("[7/7] report：生成中文 HTML 报告", ["report", source, "--fixed", fixed, "-o", directory / "report.html"])
    unchanged = _project_hash(source) == original_hash
    if not unchanged:
        raise RuntimeError("原始演示工程发生变化")
    summary = {
        "violations_before": len(before["violations"]),
        "violations_after": len(after["violations"]),
        "profile": before["profile"],
        "format": project_format,
        "original_unchanged": unchanged,
        "original_sha256": original_hash,
    }
    if summary["violations_after"] >= summary["violations_before"]:
        raise RuntimeError("演示修复未减少违规，请检查规则配置")
    (directory / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        (
            f"完成：违规 {summary['violations_before']} → {summary['violations_after']} 条；原工程未改动，"
            f"剩余项需人工复核。"
        ),
        flush=True,
    )
    print(f"请打开 {directory / 'report.html'}", flush=True)
    return summary
