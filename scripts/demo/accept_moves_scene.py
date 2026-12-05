"""Render confirmed edge moves from fresh CLI evidence (or --evidence containing out/ and out_moves/)."""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DURATION = 14
FPS = 30
SIZE = (1920, 1080)
GATES = ("端点跟随", "拓扑不变", "板框 / 板边阈值", "mil 量化", "副本复检")


@dataclass(frozen=True)
class Move:
    target: str
    rule: str
    measured: float
    threshold: float
    delta: tuple[float, float]
    delta_mil: tuple[float, float]


@dataclass(frozen=True)
class Evidence:
    before: int
    default_after: int
    accepted_after: int
    sha256: str
    moves: tuple[Move, ...]


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("缺少有限数值")
    return value


def vector(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("无效位移或坐标")
    return tuple(number(v) for v in value)


def parse_evidence(default, summary, accepted, moves_summary):
    """Fail closed on missing fields, inconsistent counts, rejected moves or unverified copies."""
    try:
        for result, totals in ((default, summary), (accepted, moves_summary)):
            verification = result["verification"]
            for key in ("violations_before", "violations_after"):
                value = totals[key]
                if type(value) is not int or value < 0 or verification[key] != value:
                    raise ValueError("summary 与 fix_apply 计数不符")
            if len(verification["remaining_violations"]) != totals["violations_after"]:
                raise ValueError("剩余违规与计数不符")
            if totals["violations_after"] >= totals["violations_before"]:
                raise ValueError("修复未减少违规")
            if totals["original_unchanged"] is not True or verification["network_unchanged"] is not True:
                raise ValueError("原文件或拓扑不变校验失败")
            if not re.fullmatch(r"[a-f0-9]{64}", totals["original_sha256"]):
                raise ValueError("缺少有效 SHA-256")
            writeback = result["writeback"]
            if not writeback["output"] or writeback["manual_actions"] or "复检" not in writeback["note"]:
                raise ValueError("缺少成功副本复检记录")
        if any(summary[k] != moves_summary[k] for k in ("violations_before", "original_sha256", "format", "profile")):
            raise ValueError("两次运行的原始输入不一致")
        if moves_summary["violations_after"]:
            raise ValueError("确认位移后仍有违规")
        remaining = default["verification"]["remaining_violations"]
        expected = {"copper_to_board_edge": "track", "drill_to_board_edge": "via"}
        if sorted(v["rule_id"] for v in remaining) != sorted(expected):
            raise ValueError("剩余项不是走线及过孔板边问题")
        moves = []
        for rule, kind in expected.items():
            finding = next(v for v in remaining if v["rule_id"] == rule)
            target = finding["object"]
            if not re.fullmatch(kind + r":\d+", target):
                raise ValueError("位移目标类型错误")
            suggestions = [s for s in default["manual_suggestions"] if s["object"] == target and s["rule_id"] == rule]
            actions = [a for a in accepted["verification"]["actions"] if a["target"] == target and a["rule_id"] == rule]
            if len(suggestions) != 1 or len(actions) != 1:
                raise ValueError("建议或写回动作缺失 / 重复")
            suggestion, action = suggestions[0], actions[0]
            move = suggestion["move"]
            if suggestion["status"] != "computed" or move["target"] != target:
                raise ValueError("缺少工具计算的位移")
            if action["status"] != "applied" or action["action"] != "move" or "闸门通过" not in action["reason"]:
                raise ValueError("位移未通过闸门")
            delta, mil = vector(move["delta_mm"]), vector(move["delta_mil"])
            # CLI rounds mm and mil advice independently away from unsafe geometry.
            if math.hypot(*delta) == 0 or any(abs(mm - m * 0.0254) > 2e-6 for mm, m in zip(delta, mil, strict=True)):
                raise ValueError("mm / mil 位移不一致")
            source, destination = move["from_mm"], move["target_mm"]
            written = action["after"][target]
            if not source or len(source) != len(destination) or len(source) != len(written):
                raise ValueError("端点数量不一致")
            for start, end, actual in zip(source, destination, written, strict=True):
                start, end, actual = vector(start), vector(end), vector(actual)
                for axis in range(2):
                    if abs(start[axis] + delta[axis] - end[axis]) > 2e-6:
                        raise ValueError("端点未跟随建议位移")
                    if abs(actual[axis] - end[axis]) > 2e-6:
                        raise ValueError("量化写回坐标与建议不符")
            measured, threshold = number(finding["measured_mm"]), number(finding["threshold_mm"])
            if threshold <= 0 or measured >= threshold or (kind == "via" and measured >= 0):
                raise ValueError("板边测量不支持当前场景")
            moves.append(Move(target, rule, measured, threshold, delta, mil))
        return Evidence(
            summary["violations_before"],
            summary["violations_after"],
            moves_summary["violations_after"],
            summary["original_sha256"],
            tuple(moves),
        )
    except (KeyError, TypeError, StopIteration) as exc:
        raise ValueError(f"证据 JSON 缺少必要数据：{exc}") from exc


def load_evidence(directory):
    paths = [
        directory / folder / name for folder in ("out", "out_moves") for name in ("fix_apply.json", "summary.json")
    ]
    documents = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    return parse_evidence(*documents)


def collect(directory):
    for folder, flags in (("out", []), ("out_moves", ["--accept-moves"])):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "dfm_agent",
                "try",
                "--format",
                "eprj3",
                *flags,
                "-o",
                str(directory / folder),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        (directory / f"{folder}_cli.txt").write_text(result.stdout, encoding="utf-8")
    return load_evidence(directory)


def narration(e):
    value = (
        f"默认修复从{e.before}到{e.default_after}。剩余位移由工具计算，人工确认后逐项过闸，"
        f"复检降至{e.accepted_after}，原文件不变。"
    )
    if len(value) > 60:
        raise ValueError("旁白超过六十字")
    return value


def fmt(value):
    return f"{value:.6f}".rstrip("0").rstrip(".")


class Scene:
    def __init__(self, evidence):
        import visuals
        from PIL import ImageDraw

        self.v, self.draw_type, self.e = visuals, ImageDraw.Draw, evidence
        self.base = visuals.shell("建议位移，由你确认", "默认安全修复 → 工具计算建议 → 人工确认 → 闸门复检")
        for box in ((80, 264, 1136, 456), (80, 480, 1136, 720), (80, 744, 1136, 984), (1168, 264, 1840, 984)):
            visuals.panel(self.base, box)
        visuals.text(self.base, (120, 280), "违规条数 · 默认修复", 26, visuals.MUTED)
        visuals.text(self.base, (1200, 296), "确认后 · 安全闸门", 32)
        visuals.text(self.base, (80, 1020), "基于真实 CLI 输出 · 离线副本复检", 24, visuals.MUTED)
        visuals.text(self.base, (1230, 1020), "局部放大示意 · 箭头方向来自 JSON", 22, visuals.MUTED)

    def arrow(self, image, start, delta, amount):
        draw, v = self.draw_type(image), self.v
        length = math.hypot(*delta)
        unit = (delta[0] / length, -delta[1] / length)
        end = tuple(start[i] + unit[i] * 110 * amount for i in range(2))
        draw.line((*start, *end), fill=v.CYAN, width=6)
        if amount > 0:
            normal = (-unit[1], unit[0])
            draw.polygon(
                [
                    end,
                    tuple(end[i] - 18 * unit[i] + 10 * normal[i] for i in range(2)),
                    tuple(end[i] - 18 * unit[i] - 10 * normal[i] for i in range(2)),
                ],
                fill=v.CYAN,
            )

    def frame(self, seconds):
        image, v, e = self.base.copy(), self.v, self.e
        draw = self.draw_type(image)
        final = seconds >= 11
        count = e.accepted_after if final else e.default_after if seconds >= 1 else e.before
        v.text(image, (120, 326), f"{e.before}  →  {count}", 84, v.GREEN if final else v.ORANGE)
        v.text(image, (700, 366), "复检完成" if final else "剩余项需人工确认", 30, v.GREEN if final else v.MUTED)
        for index, move in enumerate(e.moves):
            y = 500 + index * 264
            title = f"走线离板边 {fmt(move.measured)} mm" if index == 0 else "过孔出板框"
            if final:
                title = "修前：" + title
            v.text(image, (112, y), title, 32, v.GREEN if final else v.ORANGE)
            v.text(image, (112, y + 50), f"{move.target}  ·  阈值 {fmt(move.threshold)} mm", 24, v.MUTED)
            if seconds >= 2:
                dx, dy = map(fmt, move.delta)
                v.text(image, (112, y + 104), f"建议 Δx {dx} / Δy {dy} mm", 25, v.CYAN)
                mx, my = map(fmt, move.delta_mil)
                v.text(image, (112, y + 146), f"Δx {mx} / Δy {my} mil", 22, v.MUTED)
            # Local enlargement, not a scale drawing. Positive board Y points upward.
            color = v.GREEN if final else v.ORANGE
            if index == 0:
                draw.line((810, y + 180, 1096, y + 180), fill=v.MUTED, width=3)
                offset = 80 if final else 0
                draw.line((820, y + 146 - offset, 1090, y + 146 - offset), fill=color, width=12)
                start = (960, y + 138)
            else:
                draw.line((1000, y + 26, 1000, y + 190), fill=v.MUTED, width=3)
                cx = 914 if final else 1040
                draw.ellipse((cx - 24, y + 86, cx + 24, y + 134), outline=color, width=8)
                start = (1040, y + 62)
            if 2 <= seconds < 11:
                self.arrow(image, start, move.delta, v.ease_out((seconds - 2) / 0.8))
        confirmed = seconds >= 5
        draw.rounded_rectangle((1200, 364, 1808, 440), radius=18, fill=v.GREEN if confirmed else "#263b54")
        v.text(image, (1372, 376), "人工确认" if confirmed else "等待人工确认", 32, "#091827" if confirmed else v.MUTED)
        for index, gate in enumerate(GATES):
            y = 486 + index * 68
            checked = seconds >= 6 + index * 0.9
            draw.rounded_rectangle(
                (1208, y + 8, 1240, y + 40), radius=6, outline=v.GREEN if checked else v.MUTED, width=2
            )
            if checked:
                draw.line((1214, y + 24, 1222, y + 32, 1235, y + 16), fill=v.GREEN, width=4)
            v.text(image, (1264, y), gate, 30, v.GREEN if checked else v.MUTED)
        if final:
            v.text(image, (1200, 842), "原文件 SHA-256 不变", 30, v.GREEN)
            for index in range(2):
                v.text(image, (1200, 898 + index * 26), e.sha256[index * 32 : (index + 1) * 32], 20, v.MUTED)
        return image


def render(evidence, output):
    scene = Scene(evidence)
    output.mkdir(parents=True, exist_ok=True)
    (output / "narration.txt").write_text(narration(evidence) + "\n", encoding="utf-8")
    movie = output / "accept_moves_scene.mp4"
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
        str(movie),
    ]
    cache = {}
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        try:
            for n in range(DURATION * FPS):
                t = n / FPS
                # Cache static stages; retain smooth arrow reveals.
                key = (
                    n
                    if 2 <= t < 2.8
                    else (t >= 1, t >= 2, t >= 5, tuple(t >= 6 + i * 0.9 for i in range(len(GATES))), t >= 11)
                )
                if key not in cache:
                    cache[key] = scene.frame(t).tobytes()
                process.stdin.write(cache[key])
        finally:
            process.stdin.close()
        if process.wait():
            raise RuntimeError("ffmpeg 编码失败")
    for seconds in (3, 7, 12):
        subprocess.run(
            [
                scene.v.core.ffmpeg_path(),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                str(seconds),
                "-i",
                str(movie),
                "-frames:v",
                "1",
                str(output / f"check_{seconds}s.png"),
            ],
            check=True,
        )
    print(
        json.dumps(
            dict(
                video=str(movie),
                duration=DURATION,
                size=SIZE,
                before=evidence.before,
                default_after=evidence.default_after,
                accepted_after=evidence.accepted_after,
                sha256=evidence.sha256,
                moves=[vars(m) for m in evidence.moves],
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("/workspace/work/vo/accept_scene"))
    parser.add_argument("--evidence", type=Path, help="读取已有真实 CLI 输出根目录；省略时运行两次 try")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        evidence = load_evidence(args.evidence) if args.evidence else collect(args.output)
        render(evidence, args.output)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"场景生成失败：{exc}\n")


if __name__ == "__main__":
    main()
