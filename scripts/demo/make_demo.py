#!/usr/bin/env python3
"""Build a silent, subtitled 90-second DFM demo draft from the local samples."""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "demo" / "out"
SIZE = (1920, 1080)
TAG = "#嘉立创EDA AI生态热身赛"
GLYPH_AUDIT: dict[str, set[str]] = {}


@lru_cache(maxsize=None)
def glyph_supported(path: str, index: int, char: str) -> bool:
    font = ImageFont.truetype(path, size=24, index=index)
    mask = font.getmask(char)
    missing = font.getmask("\U0010ffff")
    return mask.size != missing.size or bytes(mask) != bytes(missing)


def draw_text(draw, position, text, *, font, **kwargs):
    """Check every rendered character with Pillow before writing any frame."""
    path, index = str(font.path), font.index
    for char in set(text):
        if not char.isspace() and not glyph_supported(path, index, char):
            raise RuntimeError(f"Missing glyph {char!r} (U+{ord(char):04X}) in {path}, face {index}")
    GLYPH_AUDIT.setdefault(f"{path}#{index}", set()).update(text)
    return draw.text(position, text, font=font, **kwargs)


def find_font() -> Path:
    override = os.environ.get("DEMO_FONT")
    candidates = [Path(override)] if override else []
    candidates += [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"),
        Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
    ]
    for path in candidates:
        if path and path.is_file():
            return path
    fc_match = shutil.which("fc-match")
    if fc_match:
        result = subprocess.run(
            [fc_match, "-f", "%{family}|%{file}", ":lang=zh-cn"],
            capture_output=True, text=True, check=False,
        )
        family, _, filename = result.stdout.partition("|")
        if any(key in family.lower() for key in (
            "noto sans cjk", "source han", "wenquanyi", "ar pl", "pingfang",
            "songti sc", "heiti sc", "microsoft yahei", "simhei", "simsun",
        )) and Path(filename).is_file():
            return Path(filename)
    raise SystemExit(
        "No Chinese font found. Install fonts-noto-cjk (Debian/Ubuntu: "
        "sudo apt-get install fonts-noto-cjk; macOS/Windows normally include a CJK font), "
        "or set DEMO_FONT to a system-installed Chinese font. Do not copy font files into the repo."
    )


def load_font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    path = Path(path)
    index = 2 if "NotoSansCJK-Regular.ttc" in path.name else 0
    try:
        return ImageFont.truetype(str(path), size=size, index=index)
    except OSError:
        return ImageFont.truetype(str(path), size=size)


def find_mono_font() -> ImageFont.FreeTypeFont:
    # Fontconfig supplies the collection face index: Noto's SC mono face is
    # different from its proportional SC face, even in the same TTC file.
    fc_match = shutil.which("fc-match")
    if fc_match:
        result = subprocess.run([fc_match, "-f", "%{file}|%{index}|%{family}", "Noto Sans Mono CJK SC"],
                                capture_output=True, text=True, check=False)
        filename, _, rest = result.stdout.partition("|")
        index, _, family = rest.partition("|")
        if "Noto Sans Mono CJK" in family and Path(filename).is_file():
            return ImageFont.truetype(filename, size=20, index=int(index))
    # Use the Chinese font for the whole line on systems without Noto Mono.
    # DejaVu/Consolas/Menlo alone cannot render Chinese reason strings.
    return load_font(find_font(), 20)


def ffmpeg_path() -> str:
    binary = shutil.which("ffmpeg")
    if binary:
        return binary
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise SystemExit("ffmpeg is required; install ffmpeg or `python -m pip install imageio-ffmpeg`.") from exc


def cli_executable() -> list[str]:
    path = shutil.which("dfm-agent")
    return [path] if path else [sys.executable, "-m", "dfm_agent"]


def clean_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.endswith("_API_KEY") or key in {
            "OPENAI_BASE_URL", "DFM_VENDOR", "DFM_API_KEY_ENV", "DFM_MODEL",
            "DFM_API", "DFM_BASE_URL",
        }:
            env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_cli(args: list[str], shown: str, output_file: Path) -> str:
    result = subprocess.run(
        args, cwd=ROOT, env=clean_environment(), text=True,
        encoding="utf-8", errors="replace", capture_output=True,
    )
    stdout = result.stdout
    if result.stderr:
        stdout = (stdout.rstrip() + "\n\n[stderr]\n" + result.stderr.strip() + "\n")
    output_file.write_text(stdout, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {shown}\n{stdout}")
    return stdout


def text_wrap_pixels(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont,
                     max_width: int) -> list[str]:
    output: list[str] = []
    for raw in text.splitlines() or [""]:
        if not raw:
            output.append("")
            continue
        current = ""
        for char in raw:
            candidate = current + char
            if current and draw.textlength(candidate, font=font) > max_width:
                output.append(current)
                current = char
            else:
                current = candidate
        output.append(current)
    return output or [""]


def terminal_base(title: str, command: str, subtitle: str,
                  font_cjk: ImageFont.FreeTypeFont, font_mono: ImageFont.FreeTypeFont,
                  page: int, pages: int, lines: list[str]) -> Image.Image:
    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 116), fill="#121c2e")
    draw_text(draw, (64, 24), "DFM AGENT  /  DEMO", font=font_mono, fill="#53d6b2")
    draw_text(draw, (64, 61), title, font=font_cjk, fill="#f4f7fb")
    draw_text(draw, (1470, 42), f"1920 × 1080  |  {page}/{pages}", font=font_mono, fill="#9aa9bd")
    draw.rounded_rectangle((48, 140, 1872, 972), radius=18, fill="#111827", outline="#263449", width=2)
    draw.ellipse((78, 164, 96, 182), fill="#ff6159")
    draw.ellipse((108, 164, 126, 182), fill="#ffbd2e")
    draw.ellipse((138, 164, 156, 182), fill="#28c840")
    command_font = load_font(font_cjk.path if hasattr(font_cjk, "path") else find_font(), 21)
    draw_text(draw, (184, 155), command, font=command_font, fill="#9eb0c9")
    y = 205
    line_height = 29
    for line in lines:
        if y + line_height > 943:
            break
        draw_text(draw, (82, y), line, font=font_mono, fill="#d7e0ed")
        y += line_height
    draw.rectangle((0, 982, 1920, 1080), fill="#07101d")
    subtitle_lines = text_wrap_pixels(draw, subtitle, font_cjk, 1750)
    subtitle_lines = subtitle_lines[:2]
    y = 995 if len(subtitle_lines) == 1 else 990
    for line in subtitle_lines:
        draw_text(draw, (84, y), line, font=font_cjk, fill="#fff3c4", stroke_width=0)
        y += 38
    return image


def card(title: str, subtitle: str, body: list[str], font_cjk: ImageFont.FreeTypeFont,
         font_mono: ImageFont.FreeTypeFont, accent: str = "#53d6b2") -> Image.Image:
    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 12), fill=accent)
    draw_text(draw, (100, 90), "DFM AGENT  /  OFFLINE DEMO", font=font_mono, fill="#93a6bd")
    draw_text(draw, (100, 158), title, font=load_font(find_font(), 48), fill="#f4f7fb")
    y = 270
    for line in body:
        draw_text(draw, (120, y), line, font=load_font(find_font(), 34), fill="#c6d3e3")
        y += 66
    draw.rectangle((0, 952, 1920, 1080), fill="#07101d")
    draw_text(draw, (78, 980), subtitle, font=font_cjk, fill="#fff3c4")
    return image


def wrap_output(text: str, draw: ImageDraw.ImageDraw,
                font: ImageFont.FreeTypeFont) -> list[str]:
    return text_wrap_pixels(draw, text.rstrip() or "(命令无标准输出)", font, 1690)


def terminal_frames(scene: str, command: str, output: str, subtitle: str,
                    duration: float, font_cjk: ImageFont.FreeTypeFont,
                    font_mono: ImageFont.FreeTypeFont, frame_no: int) -> list[tuple[Path, float]]:
    temp = Image.new("RGB", (1, 1))
    draw = ImageDraw.Draw(temp)
    lines = wrap_output(output, draw, font_mono)
    per_page = 25
    pages = max(1, (len(lines) + per_page - 1) // per_page)
    page_seconds = duration / pages
    entries = []
    for index in range(pages):
        page_lines = lines[index * per_page:(index + 1) * per_page]
        image = terminal_base(
            scene, command, subtitle, font_cjk, font_mono,
            index + 1, pages, page_lines,
        )
        target = OUT / "frames" / f"{frame_no:03d}_{index + 1:02d}.png"
        image.save(target)
        entries.append((target, page_seconds))
    return entries


def make_report_frame(source: Path, title: str, subtitle: str, mobile: bool,
                      font_cjk: ImageFont.FreeTypeFont,
                      font_mono: ImageFont.FreeTypeFont, frame_no: int) -> Path:
    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 76), fill="#121c2e")
    draw_text(draw, (64, 19), title, font=font_cjk, fill="#f4f7fb")
    screenshot = Image.open(source).convert("RGB")
    if mobile:
        scale = min(0.94, 820 / screenshot.height)
        rendered = screenshot.resize((round(screenshot.width * scale), round(screenshot.height * scale)))
        x = (1920 - rendered.width) // 2
        y = 88 + (835 - rendered.height) // 2
        draw.rounded_rectangle((x - 16, y - 20, x + rendered.width + 16, y + rendered.height + 20),
                               radius=20, fill="#18263a", outline="#71809a", width=2)
        image.paste(rendered, (x, y))
        draw_text(draw, (x, 85), "390 px viewport", font=font_mono, fill="#a9bad0")
    else:
        # Captured at a 1920 px browser viewport; leave room below for video subtitles.
        rendered = screenshot.resize((1920, 862))
        image.paste(rendered, (0, 78))
    draw.rectangle((0, 958, 1920, 1080), fill="#07101d")
    subtitle_lines = text_wrap_pixels(draw, subtitle, font_cjk, 1760)[:2]
    y = 980 if len(subtitle_lines) == 1 else 970
    for line in subtitle_lines:
        draw_text(draw, (78, y), line, font=font_cjk, fill="#fff3c4")
        y += 38
    target = OUT / "frames" / f"{frame_no:03d}.png"
    image.save(target)
    return target


def browser_screenshots(html: Path, stem: str) -> tuple[Path, Path]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SystemExit(
            "Playwright is required for report screenshots. Install with `python -m pip install playwright` "
            "and `python -m playwright install chromium`."
        ) from exc
    desktop = OUT / f"{stem}_report_desktop.png"
    mobile = OUT / f"{stem}_report_mobile.png"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page(viewport={"width": 1920, "height": 900}, device_scale_factor=1)
        page.goto(html.resolve().as_uri(), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(desktop))
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=str(mobile), full_page=False)
        browser.close()
    return desktop, mobile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quickstart", type=Path,
        default=Path(os.environ.get(
            "DFM_DEMO_QUICKSTART",
            "/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2",
        )),
        help="path to the real quickstart .eprj2 (or set DFM_DEMO_QUICKSTART)",
    )
    args = parser.parse_args()
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "frames").mkdir(parents=True, exist_ok=True)
    (OUT / "commands").mkdir(parents=True, exist_ok=True)

    chinese_font = find_font()
    font_cjk = load_font(chinese_font, 30)
    font_mono = find_mono_font()
    cli = cli_executable()
    cli_label = "dfm-agent" if shutil.which("dfm-agent") else f"{Path(sys.executable).name} -m dfm_agent"
    entries: list[tuple[Path, float]] = []
    frame_no = 1

    title_image = card(
        "AI 辅助 PCB 可制造性检查与修复试算",
        "离线样例流程演示草稿；桌面 DRC 与 Gerber 镜头由 Windows 实录补入。",
        [TAG, "quickstart：真实工程样例  ·  bad_board：故意违规夹具", "检查、修复试算、预览和中文报告"],
        font_cjk, font_mono,
    )
    title_path = OUT / "frames" / f"{frame_no:03d}.png"
    title_image.save(title_path)
    entries.append((title_path, 4))
    frame_no += 1

    samples = [
        ("quickstart", args.quickstart.expanduser().resolve()),
        ("bad_board", ROOT / "tests" / "fixtures" / "bad_board.json"),
    ]
    scene_subtitles = {
        "stats": "先看板级对象统计，确认模型规模和关键几何尺寸。",
        "check": "规则引擎给出结构化违规证据；检查完成不等于板子可生产。",
        "fix": "修复命令只做内存试算，安全闸门未通过的动作交由人工复核。",
        "render": "SVG 预览对应当前解析出的几何，缺失的数据不会凭空补画。",
        "report": "单文件中文报告汇总检查结果与修复建议，可离线查看。",
    }
    for sample_name, source in samples:
        if not source.exists():
            raise SystemExit(f"Missing demo input: {source}")
        folder = OUT / sample_name
        folder.mkdir(parents=True, exist_ok=True)
        check_path = folder / "check.json"
        render_path = folder / "board.svg"
        report_path = folder / "report.html"
        steps = [
            ("stats", ["stats", str(source)], folder / "stats.txt", "统计板级对象"),
            ("check", ["check", str(source), "--profile", "2layer", "--edge", "cnc"], check_path, "运行 DFM 检查"),
            ("fix", ["fix", str(source), "--dry-run", "--format", "text"], folder / "fix.txt", "修复计划 dry-run"),
            ("render", ["render", str(source), "--check", str(check_path), "-o", str(render_path)], folder / "render.txt", "生成 SVG 板图预览"),
            ("report", ["report", str(source), "--profile", "2layer", "--edge", "cnc", "-o", str(report_path)], folder / "report.txt", "生成单文件 HTML 报告"),
        ]
        for step, arguments, output_path, title in steps:
            shown_args = ["dfm-agent", *arguments] if cli_label == "dfm-agent" else [cli_label, *arguments]
            shown = shlex.join(shown_args)
            stdout = run_cli([*cli, *arguments], shown, output_path)
            if step == "check":
                # Keep the full machine-readable evidence for SVG rendering;
                # show the real CLI's concise Chinese output in the video.
                arguments = [*arguments, "--format", "text"]
                shown = shlex.join([cli_label, *arguments])
                stdout = run_cli([*cli, *arguments], shown, folder / "check.txt")
            entries.extend(terminal_frames(
                f"{sample_name} / {title}", shown, stdout,
                scene_subtitles[step], 4.5, font_cjk, font_mono, frame_no,
            ))
            frame_no += 1
        desktop, mobile = browser_screenshots(report_path, sample_name)
        for screenshot, title, caption, is_mobile in (
            (desktop, f"{sample_name} 报告 · 桌面宽度", "桌面视口 1920 px；HTML 报告由 headless Chromium 实际截图。", False),
            (mobile, f"{sample_name} 报告 · 手机宽度", "窄屏视口 390 px；这是浏览器响应式预览，不代表手机实机验证。", True),
        ):
            frame = make_report_frame(screenshot, title, caption, is_mobile, font_cjk, font_mono, frame_no)
            entries.append((frame, 4))
            frame_no += 1

    desktop_segments = [
        ("Windows 桌面实录占位：DRC 修复前", "请录制真实工程打开状态与 DRC 修复前结果；画面和计数以实测为准。"),
        ("Windows 桌面实录占位：修复后 DRC 复验", "展示修复操作、保存工程，再运行原生 DRC；不要用离线规则结果代替。"),
        ("Windows 桌面实录占位：Gerber 导出", "展示原生导出过程、输出目录与实际 Gerber 文件；完成后替换本占位卡。"),
    ]
    for title, subtitle in desktop_segments:
        image = card(title, subtitle,
                     ["待替换：Windows 嘉立创 EDA 专业版真实桌面录屏", "只录制实际完成的操作和结果，不添加未验证的成功提示。"],
                     font_cjk, font_mono, accent="#efad55")
        path = OUT / "frames" / f"{frame_no:03d}.png"
        image.save(path)
        entries.append((path, 7 if "Gerber" not in title else 6))
        frame_no += 1

    ending = card(
        "演示草稿 · 待补桌面实录与配音",
        "#嘉立创EDA AI生态热身赛",
        ["离线 CLI、报告桌面/窄屏截图已生成", "请替换 DRC 前后与 Gerber 三段实录，再按 docs/demo.md 配音"],
        font_cjk, font_mono,
    )
    ending_path = OUT / "frames" / f"{frame_no:03d}.png"
    ending.save(ending_path)
    entries.append((ending_path, 5))

    total_duration = sum(seconds for _, seconds in entries)
    if abs(total_duration - 90) > 0.01:
        raise RuntimeError(f"Expected 90-second timeline, got {total_duration:g}s")
    concat_file = OUT / "frames.txt"
    lines = []
    for path, seconds in entries:
        escaped = str(path.resolve()).replace("'", "'\\''")
        lines += [f"file '{escaped}'", f"duration {seconds:.6f}"]
    lines.append(f"file '{entries[-1][0].resolve()}" + "'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    video = OUT / "demo_draft.mp4"
    audit = {"frames": len(entries), "missing_glyphs": [],
             "fonts": {key: "".join(sorted(chars)) for key, chars in GLYPH_AUDIT.items()}}
    (OUT / "glyph_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = subprocess.run(
        [ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(concat_file), "-vf", "fps=30,format=yuv420p", "-t", "90", "-an",
         "-c:v", "libx264", "-threads", "2", "-preset", "medium", "-crf", "22", "-movflags", "+faststart", str(video)],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode:
        raise RuntimeError("ffmpeg failed:\n" + result.stderr)
    print(f"Video: {video.relative_to(ROOT)}")
    print(f"Timeline: {total_duration:g} seconds, {len(entries)} frames/scenes, 1920x1080, 30 fps")
    print(f"Frames, CLI outputs, reports, and browser screenshots: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
