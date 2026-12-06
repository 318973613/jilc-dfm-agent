"""Generate an original SQLite demo and exercise the public CLI entirely offline."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path


def generate_demo(output):
    """Synthesize native EPRJ2 records from the shared original millimetre layout.

    Exclusive creation protects existing projects. No editor, network, or local
    sample project is needed; this function is also the reproducible generator.
    """
    output = Path(output)
    from dfm_agent.parser.epru import _array_record

    records = [["DOCTYPE", "PCB"]]
    records.extend(_array_record({"type": kind, "id": ident}, value) for kind, ident, value in _demo_records())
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


def _demo_records():
    """One original 80 x 60 mm USB controller layout, shared by both formats.

    Native coordinates are mil, with positive Y inside the board. The first
    track/via are the two scalar repair targets; the second of each is the
    deliberately isolated edge defect. All other geometry is compliant under
    the default manufacturing rules (optional heuristics remain disabled).
    """

    def mil(mm):
        return mm / 0.0254

    rows = []

    def add(kind, ident, **value):
        # Required fields from the installed 4.1.126 format reference. Keep
        # these explicit so generated projects also pass strict validation.
        defaults = {"groupId": 0, "locked": False, "zIndex": 0}
        if kind == "LAYER":
            defaults = dict(
                show=True,
                locked=False,
                activeColor="#C73535",
                activateTransparency=1,
                inactiveColor="#286CC4",
                inactiveTransparency=0.5,
            )
        elif kind == "VIA":
            defaults.update(ruleName="", viaType="NORMAL", topSolderExpansion=None, bottomSolderExpansion=None)
        elif kind == "PAD":
            defaults.update(
                specialPad=[],
                padOffsetX=0,
                padOffsetY=0,
                relativeAngle=0,
                padType="NORMAL",
                topSolderExpansion=None,
                bottomSolderExpansion=None,
                topPasteExpansion=None,
                bottomPasteExpansion=None,
                connectMode=None,
                spokeSpace=None,
                spokeWidth=None,
                spokeAngle=None,
                padLen=0,
            )
        elif kind == "STRING":
            defaults.update(
                fontFamily="default", bold=False, italic=False, angle=0, reverse=False, expansion=0, mirror=False
            )
        elif kind == "POLY":
            defaults.update(netName="")
        rows.append((kind, ident, {**defaults, **value}))

    def route(ident, net, layer, points, width=0.25):
        for i, (a, b) in enumerate(zip(points, points[1:], strict=False)):
            add(
                "LINE",
                f"{ident}-{i}",
                netName=net,
                layerId=layer,
                startX=mil(a[0]),
                startY=mil(a[1]),
                endX=mil(b[0]),
                endY=mil(b[1]),
                width=mil(width),
            )

    def pad(ident, net, xy, size, hole=0):
        add(
            "PAD",
            ident,
            netName=net,
            layerId=12 if hole else 1,
            num=ident,
            centerX=mil(xy[0]),
            centerY=mil(xy[1]),
            padAngle=0,
            plated=False if hole else True,
            hole={"holeType": "ROUND", "width": mil(hole), "height": mil(hole)},
            defaultPad={"padType": "ELLIPSE" if hole else "RECT", "width": mil(size[0]), "height": mil(size[1])},
        )

    def via(ident, net, xy, diameter=0.7):
        add(
            "VIA",
            ident,
            netName=net,
            layerId=12,
            centerX=mil(xy[0]),
            centerY=mil(xy[1]),
            holeDiameter=mil(0.3),
            viaDiameter=mil(diameter),
        )

    def label(ident, text, x, y, height=1.2):
        add(
            "STRING",
            ident,
            layerId=3,
            x=mil(x),
            y=mil(y),
            text=text,
            origin="LEFT_BOTTOM",
            fontSize=mil(height),
            strokeWidth=mil(0.16),
        )

    for layer, name in ((1, "Top"), (2, "Bottom")):
        add("LAYER", f'["LAYER",{layer}]', layerId=layer, layerType=name.upper(), layerName=f"{name} Layer", use=True)
    # Explicit straight/arc path avoids R's downward-height convention.
    path = [
        mil(3),
        0,
        "L",
        mil(77),
        0,
        "ARC",
        90,
        mil(80),
        mil(3),
        "L",
        mil(80),
        mil(57),
        "ARC",
        90,
        mil(77),
        mil(60),
        "L",
        mil(3),
        mil(60),
        "ARC",
        90,
        0,
        mil(57),
        "L",
        0,
        mil(3),
        "ARC",
        90,
        mil(3),
        0,
    ]
    add("POLY", "outline", layerId=11, width=mil(0.05), path=path, polyType="BOARD_OUTLINE")
    route("thin-track", "STATUS", 1, [(55, 44), (65, 44)], 0.0508)
    route("edge-track", "EDGE_TEST", 1, [(22, 0.2), (32, 0.2)])
    via("small-ring-via", "STATUS", (65, 44), 0.3302)
    # Deliberately outside: an inside drill-edge defect necessarily also
    # violates the default copper via-edge rule. This sole exception keeps
    # exactly one manual drill finding without changing any rule switches.
    via("edge-drill-via", "EDGE_DRILL", (80.8, 30))

    # LQFP-48 MCU: 12 pins on each side at 0.8 mm pitch.
    for i in range(12):
        t = 25.6 + i * 0.8
        pad(f"U1-L{i}", f"IO_L{i}", (34, t), (1.5, 0.45))
        pad(f"U1-R{i}", f"IO_R{i}", (46, t), (1.5, 0.45))
        pad(f"U1-B{i}", f"IO_B{i}", (35.6 + i * 0.8, 24), (0.45, 1.5))
        pad(f"U1-T{i}", f"IO_T{i}", (35.6 + i * 0.8, 36), (0.45, 1.5))
    # Six routed fan-outs, each three segments with a 45 degree bend.
    for i in range(6):
        y = 25.6 + 1.6 * i
        route(f"fanout-{i}", f"IO_L{2 * i}", 1, [(34, y), (30, y), (28, y - 2), (22, y - 2)])
        via(f"signal-via-{i}", f"IO_L{2 * i}", (22, y - 2))
    # Four bottom-layer signals continue from those vias to a header.
    for i in range(4):
        y = 23.6 + i * 1.6
        route(f"bottom-{i}", f"IO_L{2 * i}", 2, [(22, y), (16, y), (14, y + 2)])
        pad(f"J2-{i}", f"IO_L{2 * i}", (14, y + 2), (1.1, 1.1))

    for i, (x, y) in enumerate(((31, 19), (37, 19), (43, 19), (49, 19), (31, 41), (37, 41), (43, 41), (49, 41))):
        pad(f"RC{i}-1", "GND", (x - 0.8, y), (0.9, 0.95))
        pad(f"RC{i}-2", f"RC{i}", (x + 0.8, y), (0.9, 0.95))
        label(f"rc-label-{i}", f"{'C' if i < 4 else 'R'}{i + 1}", x - 1, y + 1.6, 1)
    # USB connector contacts and shell anchors, at the left of the board.
    for i in range(5):
        pad(f"USB-{i}", f"USB{i}", (8, 27.4 + i * 1.3), (2.2, 0.65))
    for x in (4.5, 10.5):
        for y in (24, 36):
            pad(f"USB-shell-{x}-{y}", "GND", (x, y), (2, 2))
    for i, xy in enumerate(((5, 5), (75, 5), (75, 55), (5, 55))):
        pad(f"mount-{i}", "", xy, (3.2, 3.2), 3.2)
    # Native silk lines are visible through the same parser/render path.
    for ident, x, y, w, h in (("mcu", 35, 35, 10, 10), ("usb", 3, 37, 9, 14), ("header", 12, 34, 4, 10)):
        route(f"silk-{ident}", "", 3, [(x, y), (x + w, y), (x + w, y - h), (x, y - h), (x, y)], 0.16)
    for ident, text, x, y, height in (
        ("title", "USB CONTROLLER / DFM DEMO", 16, 51, 1.7),
        ("rev", "REV 1.0   80 x 60 mm   2 LAYER", 18, 7, 1.2),
        ("mcu", "U1", 38, 31, 1.6),
        ("part", "MCU-48", 36, 28, 1),
        ("usb", "J1 USB", 3, 39, 1.2),
        ("header", "J2 DEBUG", 12, 36, 1),
        ("status", "STATUS / TP1", 55, 47, 1.2),
    ):
        label(ident, text, x, y, height)
    return rows


def generate_demo_eprj3(output):
    """Synthesize a populated two-layer folder project with exactly four findings."""
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    pcb_dir = output / "pcb"
    pcb_dir.mkdir()
    uuid = "0123456789abcdef"
    (output / "demo.eprj3").write_text(
        json.dumps({"format": "folder", "profile": {"pcbs": {uuid: {"uuid": uuid, "title": "原创离线演示板"}}}}),
        encoding="utf-8",
    )
    rows = [
        ("DOCHEAD", None, {"docType": "PCB", "uuid": uuid}),
        ("META", "META", {"title": "原创离线演示板", "board": "", "parent": "", "source": "", "zIndex": 0}),
        *_demo_records(),
    ]
    lines = []
    for ticket, (kind, ident, value) in enumerate(rows):
        head = {"type": kind, "ticket": ticket, "id": ident}
        lines.append(json.dumps(head, separators=(",", ":")) + "||" + json.dumps(value, separators=(",", ":")) + "|")
    (pcb_dir / "demo.epcb2").write_text("\n".join(lines) + "\n", encoding="utf-8")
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
        "diff.json",
        "diff.md",
        "summary.json",
    )
    # Never overwrite projects or results from a previous run accidentally.
    for name in names:
        if (directory / name).exists():
            raise FileExistsError(f"输出文件已存在：{directory / name}；请使用新的输出目录")
    source, fixed = directory / names[0], directory / names[1]
    if project_format == "eprj3":
        print("生成原创双层 EPRJ3 文件夹演示工程（MCU、USB、细线、焊环不足、两项板边问题）…", flush=True)
        generate_demo_eprj3(source)
    else:
        print("生成原创双层演示工程（MCU、USB、细线、焊环不足、两项板边问题）…", flush=True)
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
    diff_counts = json.loads((directory / "diff.json").read_text(encoding="utf-8"))["counts"]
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
        "diff_resolved": diff_counts["resolved"],
        "diff_added": diff_counts["added"],
        "diff_persisting": diff_counts["persisting"],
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
