"""Render an 18-second silent scene using only the field-fix summary and project table.

Run: PYTHONDONTWRITEBYTECODE=1 python scripts/demo/real_board_scene.py
"""

from __future__ import annotations

import argparse
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DURATION = 18
FPS = 30
SIZE = (1920, 1080)


@dataclass(frozen=True)
class Board:
    name: str
    before: int
    after: int
    applied: int
    unchanged: bool


@dataclass(frozen=True)
class Evidence:
    count: int
    before: int
    after: int
    applied: int
    unchanged: int
    originals: int
    boards: tuple[Board, ...]


def parse_evidence(document: str) -> Evidence:
    """Read headline numbers and cross-check them against the project summary only."""
    intro = document.split("##", 1)[0]
    totals = re.search(r"本次\s*(\d+)\s*个工程违规总数：修前\s*(\d+)\s*→\s*修后\s*(\d+)", intro)
    applied = re.search(r"成功写回并经副本复检确认消除目标违规的动作共\s*(\d+)\s*项", intro)
    unchanged = re.search(r"原文件 SHA-256 不变：\s*(\d+)\s*/\s*(\d+)", intro)
    section = re.search(r"^## 工程汇总\s*\n(.*?)(?=^## |\Z)", document, re.M | re.S)
    if not all((totals, applied, unchanged, section)):
        raise ValueError("Missing field-fix summary or project table")
    boards = []
    for line in section[1].splitlines():
        if not line.startswith("| `"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 8:
            raise ValueError("Malformed project row")
        numbers = [re.match(r"(\d+)(?:\D|$)", cells[i]) for i in (2, 3, 4)]
        if not all(numbers) or cells[6] not in ("是", "否"):
            raise ValueError("Malformed project counts or integrity result")
        before, after, written = (int(number[1]) for number in numbers)
        if written and "副本已复检" not in cells[3]:
            raise ValueError("Written actions lack copy recheck confirmation")
        # Actions and violations are different units; their counts need not match.
        if after > before:
            raise ValueError("Project violations increased after repair")
        boards.append(Board(cells[0].strip("`"), before, after, written, cells[6] == "是"))
    evidence = Evidence(
        *(int(value) for value in totals.groups()),
        int(applied[1]),
        *(int(value) for value in unchanged.groups()),
        tuple(boards),
    )
    actual = (
        len(boards), sum(b.before for b in boards), sum(b.after for b in boards),
        sum(b.applied for b in boards), sum(b.unchanged for b in boards), len(boards),
    )
    expected = (
        evidence.count, evidence.before, evidence.after, evidence.applied, evidence.unchanged, evidence.originals,
    )
    if actual != expected or not boards:
        raise ValueError("Headline and project table disagree")
    return evidence


def narration(evidence: Evidence) -> str:
    return (
        f"这{evidence.count}个公开开源工程，离线违规从{evidence.before}降到{evidence.after}。"
        f"{evidence.applied}项写回经副本复检确认，原文件全没变。桌面DRC还待验证。"
    )


class Scene:
    def __init__(self, evidence: Evidence):
        # Import rendering dependencies only when rendering, keeping parsing tests lightweight.
        import visuals
        from PIL import ImageDraw

        self.v = visuals
        self.draw_type = ImageDraw.Draw
        self.evidence = evidence
        self.base = visuals.shell("真实开源工程实测", f"{evidence.count} 个公开开源工程  /  离线修复与复检记录")
        for box in ((80, 264, 832, 440), (864, 264, 1400, 440), (1432, 264, 1840, 440), (80, 464, 1840, 984)):
            visuals.panel(self.base, box)
        self.label(self.base, (112, 280), "违规总数 · 修前 → 修后", 24, visuals.MUTED, 680)
        self.label(self.base, (112, 312), str(evidence.before), 88, visuals.ORANGE, 280)
        self.label(self.base, (408, 336), "→", 56, visuals.MUTED, 80)
        self.label(self.base, (528, 312), str(evidence.after), 88, visuals.GREEN, 280)
        self.label(self.base, (896, 280), "写回且副本复检确认", 24, visuals.MUTED, 472)
        self.label(self.base, (896, 312), str(evidence.applied), 88, visuals.GREEN, 280)
        self.label(self.base, (1184, 368), "项", 28, visuals.MUTED, 100)
        self.label(self.base, (1464, 280), "原文件不变", 24, visuals.MUTED, 344)
        self.label(self.base, (1464, 312), f"{evidence.unchanged}/{evidence.originals}", 88, visuals.CYAN, 344)
        self.label(self.base, (112, 480), "各工程违规条数", 26, visuals.WHITE, 500)
        self.label(self.base, (784, 488), "修前", 22, visuals.ORANGE, 100)
        self.label(self.base, (888, 488), "修后", 22, visuals.GREEN, 100)
        self.label(self.base, (1640, 488), "修前 → 修后", 22, visuals.MUTED, 168)
        self.label(self.base, (80, 1016), "离线结果，桌面 DRC 待验证", 28, visuals.ORANGE, 950)
        self.label(self.base, (1264, 1024), "数据来源：docs/field-fix.md", 22, visuals.MUTED, 576)
        self.maximum = max(board.before for board in evidence.boards)
        self.row_height = 432 / evidence.count
        for i, board in enumerate(evidence.boards):
            y = round(536 + i * self.row_height)
            # Keep the original identity; shrink to fit instead of truncating filenames.
            name = re.sub(r"\.(?:epro2?|eprj[23])$", "", board.name)
            self.label(self.base, (112, y + 8), name, 24, visuals.WHITE, 632)
            self.label(self.base, (1640, y + 8), f"{board.before} → {board.after}", 26, visuals.WHITE, 168)
        self.heading = self.base.crop((80, 88, 1840, 248))

    def label(self, image, xy, value, size, color, width):
        """Enforce text bounds before drawing (including long project identities)."""
        draw = self.draw_type(image)
        while size >= 16 and draw.textlength(value, font=self.v.font(size)) > width:
            size -= 1
        bounds = draw.textbbox(xy, value, font=self.v.font(size))
        if size < 16 or bounds[0] < 80 or bounds[2] > xy[0] + width or bounds[3] > 1072:
            raise ValueError(f"Text exceeds safe area: {value}")
        self.v.text(image, xy, value, size, color)

    def frame(self, seconds):
        image = self.base.copy()
        draw = self.draw_type(image)
        for i, board in enumerate(self.evidence.boards):
            y = round(536 + i * self.row_height)
            amount = self.v.ease_out((seconds - 0.5 - i * 0.12) / 0.9)
            for offset, count, color in ((6, board.before, self.v.ORANGE), (26, board.after, self.v.GREEN)):
                draw.rounded_rectangle((784, y + offset, 1592, y + offset + 12), radius=6, fill="#1c3047")
                length = round(808 * count / self.maximum * amount)
                if length:
                    draw.rounded_rectangle(
                        (784, y + offset, 784 + length, y + offset + 12), radius=min(6, length // 2), fill=color
                    )
        if seconds < self.v.TITLE_SECONDS:
            amount = self.v.ease_out(seconds / self.v.TITLE_SECONDS)
            blank = self.v.background().crop((80, 88, 1840, 248))
            moved = blank.copy()
            moved.paste(self.heading, (0, round(24 * (1 - amount))))
            from PIL import Image

            image.paste(Image.blend(blank, moved, amount), (80, 88))
        return image


def render(evidence: Evidence, output: Path):
    scene = Scene(evidence)
    output.mkdir(parents=True, exist_ok=True)
    (output / "scene_realboard.txt").write_text(narration(evidence) + "\n", encoding="utf-8")
    command = [
        scene.v.core.ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(FPS), "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-threads", "4",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output / "scene_realboard.mp4"),
    ]
    # Cache the settled composition; only the opening bars and heading need redraws.
    settled = scene.frame(3).tobytes()
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for n in range(DURATION * FPS):
                payload = scene.frame(n / FPS).tobytes() if n < 3 * FPS else settled
                process.stdin.write(payload)
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError("Scene encoding failed")
    # Extract from the encoded artifact, rather than from the pre-encode compositor.
    for index, seconds in enumerate((2, 12), 1):
        subprocess.run([
            scene.v.core.ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", str(seconds), "-i", str(output / "scene_realboard.mp4"), "-frames:v", "1",
            str(output / f"realboard_check_{index}.png"),
        ], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document", type=Path, default=ROOT / "docs/field-fix.md")
    parser.add_argument("--output", type=Path, default=Path("/workspace/work/vo"))
    args = parser.parse_args()
    render(parse_evidence(args.document.read_text(encoding="utf-8")), args.output)


if __name__ == "__main__":
    main()
