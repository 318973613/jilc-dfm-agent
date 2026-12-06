"""Render a 10-second version comparison from a freshly computed dfm_agent.diff.

Run: python -B scripts/demo/diff_scene.py --old ORIGINAL --new FIXED -o MOVIE.mp4
Without inputs, run the standard demo's try workflow in a temporary directory.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DURATION, FPS, SIZE = 10, 30, (1920, 1080)
DEFAULT_OUTPUT = Path("/workspace/work/vo/diff_scene/diff_scene.mp4")
LEFT, RIGHT = (80, 264, 752, 984), (784, 264, 1840, 984)
COMMAND = "$ dfm-agent diff 原工程 修复副本"
GROUPS = (("resolved", "已解决"), ("added", "新增"), ("persisting", "仍存在"))
CARD_STARTS = (2.0, 2.8, 3.6)
TABLE_START, ROWS_PER_PAGE = 4.4, 6


def collect(old=None, new=None, pcb=None):
    """Compute using the same comparison API as the CLI; never read cached counts."""
    if (old is None) != (new is None):
        raise ValueError("--old 与 --new 必须同时指定")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from dfm_agent.diff import compare

    if old is None:
        from dfm_agent.quickstart import run_quickstart

        with tempfile.TemporaryDirectory(prefix="dfm-diff-demo-") as directory:
            output = Path(directory) / "try"
            run_quickstart(output)
            return compare(output / "demo.eprj2", output / "demo_fixed.eprj2", pcb)
    return compare(Path(old).expanduser().resolve(), Path(new).expanduser().resolve(), pcb)


def extract_data(document):
    """Verify totals and rule rows against actual findings without mutating evidence."""
    counters = {}
    for key, _ in GROUPS:
        actual = len(document[key])
        count = document["counts"][key]
        if type(count) is not int or count < 0 or count != actual:
            raise ValueError("对比总数与实际明细不一致")
        counters[key] = Counter(item["rule_id"] for item in document[key])
    rules = sorted(set().union(*(counter.keys() for counter in counters.values())))
    rows = tuple(dict(rule_id=rule, **{key: counters[key][rule] for key, _ in GROUPS}) for rule in rules)
    expected = {row["rule_id"]: {key: row[key] for key, _ in GROUPS} for row in rows}
    if document["by_rule"] != expected or any(
        type(value) is not int or value < 0 for counts in document["by_rule"].values() for value in counts.values()
    ):
        raise ValueError("按规则汇总与实际明细不一致")
    return dict(
        counts=dict(document["counts"]),
        rows=rows,
        old_project=document["old_project"],
        new_project=document["new_project"],
        old_name=Path(document["old_project"]).name,
        new_name=Path(document["new_project"]).name,
    )


def frame_layout(data, seconds):
    """Pure timing and bounded layout; independent of fonts, Pillow and encoding."""
    if not math.isfinite(seconds):
        raise ValueError("帧时间必须是有限数值")
    seconds = max(0.0, min(DURATION, seconds))
    pages = max(1, math.ceil(len(data["rows"]) / ROWS_PER_PAGE))
    slot = (DURATION - TABLE_START) / pages
    page = min(pages - 1, int(max(0.0, seconds - TABLE_START) / slot))
    rows = data["rows"][page * ROWS_PER_PAGE : (page + 1) * ROWS_PER_PAGE]
    return dict(
        left=LEFT,
        right=RIGHT,
        command_chars=int(len(COMMAND) * max(0.0, min(1.0, (seconds - 0.3) / 1.4))),
        sources_visible=seconds >= 1.7,
        cards=tuple(
            dict(
                key=key,
                label=label,
                value=data["counts"][key],
                tone="green" if key == "resolved" or key == "added" and data["counts"][key] == 0 else "orange",
                box=(808 + i * 344, 296, 1128 + i * 344, 496),
                reveal=round(max(0.0, min(1.0, (seconds - CARD_STARTS[i]) / 0.35)), 6),
            )
            for i, (key, label) in enumerate(GROUPS)
        ),
        table_visible=seconds >= TABLE_START,
        page=page,
        pages=pages,
        rows=tuple(dict(row=row, box=(808, 592 + i * 54, 1816, 640 + i * 54)) for i, row in enumerate(rows))
        if seconds >= TABLE_START
        else (),
    )


class Scene:
    def __init__(self, data):
        import visuals
        from PIL import ImageDraw

        self.v, self.draw_type, self.data = visuals, ImageDraw.Draw, data
        self.base = visuals.shell("改完了什么？有没有改出新问题？", "版本对比  /  原工程 → 修复副本  /  真实规则计算")
        for box in (LEFT, RIGHT):
            visuals.panel(self.base, box)
        draw = self.draw_type(self.base)
        for i, color in enumerate(("#ff665c", "#ffc259", visuals.GREEN)):
            draw.ellipse((112 + i * 32, 296, 128 + i * 32, 312), fill=color)
        visuals.text(self.base, (240, 282), "本地终端 · 版本对比", 24, visuals.MUTED)
        visuals.text(self.base, (80, 1016), "重新读取两个版本 · 按规则核对变化", 24, visuals.MUTED)
        visuals.text(self.base, (1200, 1016), "离线 DFM 检查 · 结合编辑器 DRC 复核", 23, visuals.MUTED)

    def label(self, image, xy, value, size, color, width):
        value = str(value).replace("\n", " ").replace("\r", " ")
        draw = self.draw_type(image)
        while size > 16 and draw.textlength(value, font=self.v.font(size)) > width:
            size -= 1
        if draw.textlength(value, font=self.v.font(size)) > width:
            while draw.textlength(value + "…", font=self.v.font(size)) > width:
                value = value[:-1]
            value += "…"
        self.v.text(image, xy, value, size, color)

    def filename(self, image, xy, value):
        lines = self.v.core.text_wrap_pixels(self.draw_type(image), value, self.v.font(23), 608)
        if len(lines) > 2:
            lines = [lines[0], lines[1] + "…"]
        for i, line in enumerate(lines):
            self.label(image, (xy[0], xy[1] + i * 34), line, 23, self.v.WHITE, 608)

    def frame(self, seconds):
        image, v, data = self.base.copy(), self.v, self.data
        state = frame_layout(data, seconds)
        # Two terminal lines keep the complete animated command legible.
        command = COMMAND[: state["command_chars"]]
        split = len("$ dfm-agent diff")
        v.text(image, (112, 360), command[:split], 36, v.CYAN)
        v.text(image, (112, 416), command[split:].lstrip(), 36, v.CYAN)
        if state["sources_visible"]:
            v.text(image, (112, 520), "原工程", 25, v.MUTED)
            self.filename(image, (112, 562), data["old_name"])
            v.text(image, (112, 660), "修复副本", 25, v.MUTED)
            self.filename(image, (112, 702), data["new_name"])
            v.text(image, (112, 804), "文件名对应上方命令参数", 23, v.MUTED)
        if state["table_visible"]:
            counts = data["counts"]
            before, after = counts["resolved"] + counts["persisting"], counts["added"] + counts["persisting"]
            self.label(image, (112, 872), f"违规总数  {before} → {after}", 36, v.CYAN, 608)
            v.text(image, (112, 938), "完整路径与计算明细见同名 JSON", 22, v.MUTED)
        for card in state["cards"]:
            if not card["reveal"]:
                continue
            layer = image.copy()
            box = card["box"]
            color = v.GREEN if card["tone"] == "green" else v.ORANGE
            self.draw_type(layer).rounded_rectangle(box, radius=20, fill="#142b3b", outline=color, width=2)
            v.text(layer, (box[0] + 24, box[1] + 18), card["label"], 30, v.MUTED)
            self.label(layer, (box[0] + 24, box[1] + 62), card["value"], 88, color, 272)
            image = v.core.Image.blend(image, layer, v.ease_out(card["reveal"]))
        if state["table_visible"]:
            v.text(image, (808, 522), "按规则汇总", 28, v.WHITE)
            columns = (1304, 1472, 1640)
            for x, (_, label) in zip(columns, GROUPS, strict=True):
                v.text(image, (x, 548), label, 23, v.MUTED)
            for entry in state["rows"]:
                row, box = entry["row"], entry["box"]
                self.draw_type(image).rounded_rectangle(box, radius=10, fill="#14253b")
                self.label(image, (824, box[1] + 7), row["rule_id"], 24, v.WHITE, 456)
                for x, (key, _) in zip(columns, GROUPS, strict=True):
                    color = v.GREEN if key == "resolved" or key == "added" and row[key] == 0 else v.ORANGE
                    self.label(image, (x, box[1] + 6), row[key], 27, color, 144)
            if not data["rows"]:
                v.text(image, (824, 640), "两个版本均未检出违规", 32, v.GREEN)
            v.text(image, (808, 938), f"第 {state['page'] + 1} / {state['pages']} 页 · 计数来自实际对比", 22, v.MUTED)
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
    previous, payload = None, None
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for index in range(DURATION * FPS):
                seconds = index / FPS
                state = frame_layout(data, seconds)
                if state != previous:
                    payload = scene.frame(seconds).tobytes()
                    previous = state
                process.stdin.write(payload)
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError("ffmpeg 编码失败")
    print(json.dumps(dict(video=str(output), counts=data["counts"]), ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", type=Path, help="原工程；必须与 --new 同时指定")
    parser.add_argument("--new", type=Path, help="修复副本；默认运行标准 demo try")
    parser.add_argument("--pcb", help="PCB 名称或从 1 开始的序号；默认所有板")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if (args.old is None) != (args.new is None):
        parser.error("--old 与 --new 必须同时指定")
    output = args.output.expanduser().resolve()
    if output.suffix.lower() != ".mp4":
        parser.error("--output 必须是 .mp4 文件路径")
    for source in (args.old, args.new):
        if source:
            source = source.expanduser().resolve()
            if source in (output, output.with_suffix(".json")) or source.is_dir() and source in output.parents:
                parser.error("输出不能覆盖输入工程或写入输入工程目录")
    try:
        print("正在计算版本对比…", flush=True)
        render(collect(args.old, args.new, args.pcb), output)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"场景生成失败：{exc}\n")


if __name__ == "__main__":
    main()
