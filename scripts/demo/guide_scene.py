"""Render a 12-second manual-guide scene from freshly computed project evidence.

Run: python -B scripts/demo/guide_scene.py --project PROJECT --output MOVIE.mp4
Only the video and its evidence sidecar are written; input projects stay read-only.
"""

from __future__ import annotations

import argparse
import json
import math
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DURATION = 12
FPS = 30
SIZE = (1920, 1080)
DEFAULT_OUTPUT = Path("/workspace/work/vo/guide_scene/guide_scene.mp4")
ROWS_PER_PAGE = 7
SUMMARY_START = 2.0
DETAIL_START = 7.2
LEFT = (80, 264, 752, 984)
RIGHT = (784, 264, 1840, 984)


def collect(project=None, pcb=None):
    """Use exactly the read-only board loading and guide computation of the CLI."""
    # Direct script execution should also work without an editable package install.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from dfm_agent import manual_guide
    from dfm_agent.models import Board
    from dfm_agent.parser import parse_all
    from dfm_agent.parser.common import select_boards

    if project is None:
        from dfm_agent.quickstart import generate_demo

        with tempfile.TemporaryDirectory(prefix="dfm-guide-demo-") as directory:
            return collect(generate_demo(Path(directory) / "demo.eprj2"), pcb)

    source = Path(project).expanduser().resolve()
    if source.suffix.lower() == ".json":
        board = Board.from_json(source)
        board.pcb_name, board.pcb_index = source.stem, 1
        boards = select_boards([board], pcb)
    else:
        boards = parse_all(source, pcb)
    guides = [manual_guide.build_guide(board) for board in boards]
    return {"source": str(source), "pcb_selection": pcb, "pcbs": guides, "total": sum(g["total"] for g in guides)}


def extract_data(document):
    """Aggregate independent PCBs by rule, verifying counts against actual items."""
    rows, items, notes = {}, [], []
    before = 0
    guides = document["pcbs"]
    if not guides:
        raise ValueError("工程中没有 PCB")
    for guide in guides:
        actual = Counter(item["rule_id"] for item in guide["items"])
        workload = guide["summary"]["workload_order"]
        counts = {row["rule_id"]: row["count"] for row in workload}
        if (
            type(guide["total"]) is not int
            or guide["total"] != len(guide["items"])
            or dict(actual) != guide["summary"]["categories"]
            or counts != dict(actual)
            or len(counts) != len(workload)
            or any(type(row["count"]) is not int or row["count"] <= 0 for row in workload)
        ):
            raise ValueError("分类汇总与实际剩余项不一致")
        if type(guide["violations_before"]) is not int or guide["violations_before"] < guide["total"]:
            raise ValueError("无效的修复试算前计数")
        before += guide["violations_before"]
        for row in workload:
            if row["rule_id"] not in rows:
                rows[row["rule_id"]] = dict(row, count=0)
            rows[row["rule_id"]]["count"] += row["count"]
        items.extend(dict(item, pcb=guide["pcb"]) for item in guide["items"])
        if guide.get("diagnostics"):
            notes.append(f"{guide['pcb']}：存在未完整检查的图元，请用编辑器 DRC 复核")
    if type(document["total"]) is not int or document["total"] != len(items):
        raise ValueError("工程总数与实际剩余项不一致")
    # Prefer a located real example; within that set follow the workload order.
    examples = [item for item in items if item["rule_id"] == next(iter(rows), None)]
    located = [item for item in examples if item.get("position")]
    examples = located or [item for item in items if item.get("position")] or examples
    example = min(examples, key=lambda item: (not bool(item.get("position")), len(str(item))), default=None)
    return dict(
        source=document["source"],
        pcb_selection=document.get("pcb_selection"),
        before=before,
        total=len(items),
        rows=tuple(rows.values()),
        example=example,
        pcbs=tuple(g["pcb"] for g in guides),
        notes=tuple(notes),
        command_source=shlex.quote(Path(document["source"]).name),
    )


def frame_layout(data, seconds):
    """Pure animation/layout state: no Pillow, subprocess, font lookup or encoding."""
    if not math.isfinite(seconds):
        raise ValueError("帧时间必须是有限数值")
    seconds = max(0.0, min(DURATION, seconds))
    count = len(data["rows"])
    pages = max(1, math.ceil(count / ROWS_PER_PAGE))
    slot = (DETAIL_START - SUMMARY_START) / pages
    progress = max(0.0, seconds - SUMMARY_START)
    page = min(pages - 1, int(progress / slot))
    start = page * ROWS_PER_PAGE
    page_rows = data["rows"][start : start + ROWS_PER_PAGE]
    visible = (
        0
        if seconds < SUMMARY_START
        else min(len(page_rows), 1 + int((progress - page * slot) / slot * (ROWS_PER_PAGE + 1)))
    )
    detail = max(0.0, min(1.0, (seconds - DETAIL_START) / 0.3))
    return dict(
        left=LEFT,
        right=RIGHT,
        page=page,
        pages=pages,
        rows=tuple(
            dict(row=row, box=(808, 432 + i * 68, 1816, 492 + i * 68)) for i, row in enumerate(page_rows[:visible])
        ),
        detail=1 - (1 - detail) ** 3,
        command_chars=int(len("$ dfm-agent guide") * min(1.0, max(0.0, (seconds - 0.3) / 1.0))),
        source_visible=seconds >= 1.4,
        result_visible=seconds >= SUMMARY_START,
    )


class Scene:
    def __init__(self, data):
        import visuals
        from PIL import ImageDraw

        self.v, self.draw_type, self.data = visuals, ImageDraw.Draw, data
        self.base = visuals.shell("修不了的，告诉你怎么改", "人工修复清单  /  真实工程计算  /  先试算，再给出人工操作")
        for box in (LEFT, RIGHT):
            visuals.panel(self.base, box)
        draw = self.draw_type(self.base)
        for i, color in enumerate(("#ff665c", "#ffc259", visuals.GREEN)):
            draw.ellipse((112 + i * 32, 296, 128 + i * 32, 312), fill=color)
        visuals.text(self.base, (240, 282), "本地终端 · 只读试算", 24, visuals.MUTED)
        self.label(self.base, (80, 1016), "先在副本落实自动修复，再按清单修改并复检", 24, visuals.MUTED, 1000)
        self.label(self.base, (1200, 1016), "EDA 操作指引 · 非桌面实录", 24, visuals.ORANGE, 640)
        self.heading = self.base.crop((80, 88, 1840, 240))
        self.detail_image = self.make_detail()

    def label(self, image, xy, value, size, color, width):
        """Fit one full label; callers must explicitly mark excerpts themselves."""
        value = str(value).replace("\n", " ").replace("\r", " ")
        while size > 16 and self.draw_type(image).textlength(value, font=self.v.font(size)) > width:
            size -= 1
        if self.draw_type(image).textlength(value, font=self.v.font(size)) > width:
            raise ValueError(f"标签过长：{value}")
        self.v.text(image, xy, value, size, color)

    def paragraph(self, image, xy, value, size, color, width, lines):
        """Pixel-wrap text with an explicit ellipsis when this scene shows an excerpt."""
        wrapped = self.v.core.text_wrap_pixels(self.draw_type(image), value, self.v.font(size), width)
        clipped = len(wrapped) > lines
        wrapped = wrapped[:lines]
        if clipped:
            last = wrapped[-1]
            while self.draw_type(image).textlength(last + "…", font=self.v.font(size)) > width:
                last = last[:-1]
            wrapped[-1] = last + "…"
        for i, line in enumerate(wrapped):
            self.v.text(image, (xy[0], xy[1] + i * (size + 10)), line, size, color)

    def make_detail(self):
        image, v, item = self.base.copy(), self.v, self.data["example"]
        v.text(image, (816, 286), "展开一条 · 人工修复示例", 32, v.CYAN)
        if item is None:
            v.text(image, (816, 408), "试算后无剩余项，无需人工修复", 34, v.GREEN)
            v.text(image, (816, 480), "本次工程不生成虚构示例", 26, v.MUTED)
            return image.crop(RIGHT)
        self.label(image, (816, 344), item["rule_name"] + "  /  " + item["object"], 30, v.WHITE, 992)
        self.label(image, (816, 390), "PCB：" + item["pcb"], 23, v.MUTED, 992)
        position = item.get("position")
        location = "未提供；请按对象定位"
        if position:
            location = (
                "(" + ", ".join(f"{value:.6f}".rstrip("0").rstrip(".") or "0" for value in position["mm"]) + ") mm"
            )
        self.label(image, (816, 432), "定位坐标  " + location, 28, v.CYAN, 992)
        v.text(image, (816, 478), "解析器原始轴向 · 对象索引不等于编辑器原生 ID", 21, v.MUTED)
        v.text(image, (816, 524), "为什么不能自动修", 26, v.ORANGE)
        self.paragraph(image, (816, 566), "；".join(item["cannot_auto_fix"]), 25, v.WHITE, 992, 2)
        v.text(image, (816, 656), "嘉立创 EDA 操作步骤 · 节选", 26, v.CYAN)
        steps = item["manual_steps"]
        # The generated guide's first line is generic selection; show its concrete operation.
        operation = steps[1] if len(steps) > 1 else steps[0]
        self.paragraph(image, (816, 702), "1. " + operation, 25, v.WHITE, 992, 4)
        self.paragraph(image, (816, 852), "2. " + steps[-1], 23, v.GREEN, 992, 2)
        v.text(image, (816, 942), "完整原因、对象信息与步骤保存在同名 JSON", 21, v.MUTED)
        return image.crop(RIGHT)

    def frame(self, seconds):
        image, v, data = self.base.copy(), self.v, self.data
        state = frame_layout(data, seconds)
        v.text(image, (112, 352), "$ dfm-agent guide"[: state["command_chars"]], 34, v.CYAN)
        if state["source_visible"]:
            # The shared visual system forbids sandbox absolute paths on screen.
            # Full provenance remains in the evidence sidecar.
            source = data["command_source"]
            if data["pcb_selection"] is not None:
                source += " --pcb " + shlex.quote(str(data["pcb_selection"]))
            self.paragraph(image, (112, 416), source, 23, v.MUTED, 608, 4)
            v.text(image, (112, 556), "工程文件名 · 完整路径见同名 JSON", 20, v.MUTED)
        if state["result_visible"]:
            v.text(image, (112, 596), "修复试算后 · 待人工处理", 26, v.MUTED)
            self.label(image, (112, 640), str(data["total"]), 96, v.ORANGE, 440)
            v.text(image, (616, 708), "条", 28, v.MUTED)
            v.text(image, (112, 780), f"{len(data['pcbs'])} 块 PCB / {len(data['rows'])} 类问题", 28, v.CYAN)
            message = "覆盖提示：部分图元需用编辑器 DRC 复核" if data["notes"] else "只读试算 · 未修改输入工程"
            self.paragraph(image, (112, 856), message, 24, v.ORANGE if data["notes"] else v.GREEN, 608, 2)
            v.text(image, (816, 286), "按类别汇总", 32, v.WHITE)
            v.text(image, (816, 342), f"剩余 {data['total']} 条 · {len(data['rows'])} 类", 26, v.ORANGE)
            v.text(image, (816, 394), "类别", 23, v.MUTED)
            v.text(image, (1392, 394), "条数", 23, v.MUTED)
            v.text(image, (1528, 394), "操作类型", 23, v.MUTED)
            for entry in state["rows"]:
                row, box = entry["row"], entry["box"]
                self.draw_type(image).rounded_rectangle(box, radius=12, fill="#14253b")
                self.label(image, (824, box[1] + 10), row["rule_name"], 27, v.WHITE, 536)
                self.label(image, (1392, box[1] + 10), row["count"], 28, v.ORANGE, 104)
                self.label(image, (1528, box[1] + 12), row["effort"], 22, v.MUTED, 272)
            v.text(image, (816, 942), f"第 {state['page'] + 1} / {state['pages']} 页 · 按类别依次展示", 22, v.MUTED)
            if not data["rows"]:
                v.text(image, (816, 472), "试算后无剩余项", 32, v.GREEN)
        if state["detail"]:
            image.paste(v.core.Image.blend(image.crop(RIGHT), self.detail_image, state["detail"]), RIGHT[:2])
        if seconds < 0.3:
            amount = v.ease_out(seconds / 0.3)
            blank = v.background().crop((80, 88, 1840, 240))
            moved = blank.copy()
            moved.paste(self.heading, (0, round(24 * (1 - amount))))
            image.paste(v.core.Image.blend(blank, moved, amount), (80, 88))
        return image


def render(document, output):
    data = extract_data(document)
    scene = Scene(data)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.with_suffix(".json").write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    command = [
        scene.v.core.ffmpeg_path(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1920x1080",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "19",
        "-threads",
        "4",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output),
    ]
    previous_state, payload = None, None
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for index in range(DURATION * FPS):
                seconds = index / FPS
                state = frame_layout(data, seconds)
                key = (state, seconds if seconds < 0.3 else None)
                if key != previous_state:
                    payload = scene.frame(seconds).tobytes()
                    previous_state = key
                process.stdin.write(payload)
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError("ffmpeg 编码失败")
    print(json.dumps(dict(video=str(output), total=data["total"], categories=len(data["rows"])), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, help="输入工程或 Board JSON；默认临时生成仓库标准 demo 工程")
    parser.add_argument("--pcb", help="PCB 名称或从 1 开始的序号；默认汇总所有板")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT, help="输出 MP4 文件路径")
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    project = args.project.expanduser().resolve() if args.project else None
    if output.suffix.lower() != ".mp4":
        parser.error("--output 必须是 .mp4 文件路径")
    if project and (project in (output, output.with_suffix(".json")) or project.is_dir() and project in output.parents):
        parser.error("输出不能覆盖输入工程或写入输入工程目录")
    try:
        if project:
            print(f"正在计算人工修复清单：{project}", flush=True)
            render(collect(project, args.pcb), output)
        else:
            # Retain the generated demo until encoding finishes, without leaving a project behind.
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from dfm_agent.quickstart import generate_demo

            with tempfile.TemporaryDirectory(prefix="dfm-guide-demo-") as directory:
                project = generate_demo(Path(directory) / "demo.eprj2")
                print("正在计算人工修复清单：仓库标准 demo 工程", flush=True)
                render(collect(project, args.pcb), output)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"场景生成失败：{exc}\n")


if __name__ == "__main__":
    main()
