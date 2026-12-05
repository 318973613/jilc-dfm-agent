#!/usr/bin/env python3
"""Build a silent, subtitled 100–120-second DFM demo draft from local samples."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "demo" / "out"
SIZE = (1920, 1080)
TAG = "#嘉立创EDA AI生态热身赛"
RULE_LABELS = {
    "min_track_width": "最小线宽",
    "min_clearance": "最小间距",
    "min_via_annular_ring": "过孔焊环",
    "copper_to_board_edge": "铜到板边",
    "min_silk_height": "丝印高度",
    "min_silk_width": "丝印线宽",
    "min_pth_annular_ring": "插件孔焊环",
}
GLYPH_AUDIT: dict[str, set[str]] = {}


@lru_cache(maxsize=None)
def glyph_supported(path: str, index: int, char: str) -> bool:
    font = ImageFont.truetype(path, size=24, index=index)
    mask = font.getmask(char)
    missing = font.getmask("\U0010ffff")
    return mask.size != missing.size or bytes(mask) != bytes(missing)


def draw_text(draw, position, text, *, font, **kwargs):
    """Check every rendered character with Pillow before writing any frame."""
    if re.search(r"/(?:workspace|home/sandbox|tmp)/", text):
        raise RuntimeError("Absolute sandbox path in rendered frame text")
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
            capture_output=True,
            text=True,
            check=False,
        )
        family, _, filename = result.stdout.partition("|")
        if (
            any(
                key in family.lower()
                for key in (
                    "noto sans cjk",
                    "source han",
                    "wenquanyi",
                    "ar pl",
                    "pingfang",
                    "songti sc",
                    "heiti sc",
                    "microsoft yahei",
                    "simhei",
                    "simsun",
                )
            )
            and Path(filename).is_file()
        ):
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
        result = subprocess.run(
            [fc_match, "-f", "%{file}|%{index}|%{family}", "Noto Sans Mono CJK SC"],
            capture_output=True,
            text=True,
            check=False,
        )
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


def load_voiceovers(directory: Path) -> list[tuple[Path, float, float]]:
    """Validate local recordings before the output directory is rebuilt."""
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        raise ValueError(f"Voiceover directory does not exist: {directory}")
    if directory == OUT.resolve() or OUT.resolve() in directory.parents:
        raise ValueError("Voiceover directory must be outside demo/out (which is rebuilt)")
    narration = json.loads((ROOT / "demo" / "narration.json").read_text(encoding="utf-8"))
    if not isinstance(narration, list) or not narration:
        raise ValueError("narration.json must be a nonempty list")
    recordings = []
    for index, segment in enumerate(narration):
        if not isinstance(segment, list) or len(segment) != 3:
            raise ValueError(f"Invalid narration segment {index}: expected [start, limit, text]")
        start, limit, text = segment
        if (
            any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in (start, limit))
            or not all(math.isfinite(value) for value in (start, limit))
            or start < 0
            or limit <= 0
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError(f"Invalid narration segment {index}")
        recording = directory / f"s{index:02d}.mp3"
        if not recording.is_file():
            raise ValueError(f"Missing voiceover recording: {recording}")
        if OUT.resolve() in recording.resolve().parents:
            raise ValueError(f"Voiceover recording must be outside demo/out: {recording}")
        recordings.append((recording, start, limit))
    return recordings


def mix_voiceovers(video: Path, recordings: list[tuple[Path, float, float]], duration: float) -> Path:
    """Delay and mix user-supplied audio without re-encoding the silent video."""
    output = video.with_name("demo_voiced.mp4")
    command = [ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video)]
    filters = []
    for index, (recording, start, limit) in enumerate(recordings):
        command.extend(["-i", str(recording)])
        filters.append(
            f"[{index + 1}:a:0]atrim=duration={limit:g},asetpts=PTS-STARTPTS,"
            f"adelay={round(start * 1000)}:all=1[voice{index}]"
        )
    labels = "".join(f"[voice{index}]" for index in range(len(recordings)))
    filters.append(
        f"{labels}amix=inputs={len(recordings)}:duration=longest:dropout_transition=0:normalize=0,"
        f"apad=whole_dur={duration:g},atrim=duration={duration:g}[narration]"
    )
    command.extend([
        "-filter_complex", ";".join(filters),
        "-map", "0:v:0", "-map", "[narration]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-t", f"{duration:g}", "-movflags", "+faststart", str(output),
    ])
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError("ffmpeg voiceover mix failed:\n" + result.stderr)
    return output


def clean_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.endswith("_API_KEY") or key in {
            "OPENAI_BASE_URL",
            "DFM_VENDOR",
            "DFM_API_KEY_ENV",
            "DFM_MODEL",
            "DFM_API",
            "DFM_BASE_URL",
        }:
            env.pop(key, None)
    env["PYTHONIOENCODING"] = "utf-8"
    search_path = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + search_path if search_path else "")
    return env


def run_cli(args: list[str], shown: str, output_file: Path, cwd: Path, source: Path) -> str:
    result = subprocess.run(
        args,
        cwd=cwd,
        env=clean_environment(),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    )
    stdout = result.stdout
    if result.stderr:
        stdout = stdout.rstrip() + "\n\n[stderr]\n" + result.stderr.strip() + "\n"
    for path, replacement in (
        (str(source.resolve()), source.name),
        (str(cwd.resolve()), "."),
        (str(ROOT), "."),
    ):
        stdout = stdout.replace(path, replacement)
    output_file.write_text(stdout, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {shown}\n{stdout}")
    return stdout


def text_wrap_pixels(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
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


def terminal_base(
    title: str,
    command: str,
    subtitle: str,
    font_cjk: ImageFont.FreeTypeFont,
    font_mono: ImageFont.FreeTypeFont,
    page: int,
    pages: int,
    lines: list[str],
) -> Image.Image:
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
    command_lines = text_wrap_pixels(draw, command, command_font, 1630)
    y = 154
    for line in command_lines:
        draw_text(draw, (184, y), line, font=command_font, fill="#9eb0c9")
        y += 27
    y = max(205, y + 20)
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


def card(
    title: str,
    subtitle: str,
    body: list[str],
    font_cjk: ImageFont.FreeTypeFont,
    font_mono: ImageFont.FreeTypeFont,
    accent: str = "#53d6b2",
) -> Image.Image:
    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 12), fill=accent)
    draw_text(draw, (100, 90), "DFM AGENT  /  OFFLINE DEMO", font=font_mono, fill="#93a6bd")
    title_font = load_font(find_font(), 44)
    title_lines = text_wrap_pixels(draw, title, title_font, 1720)
    y = 112
    for line in title_lines:
        draw_text(draw, (100, y), line, font=title_font, fill="#f4f7fb")
        y += 56
    y = max(270, y + 36)
    for line in body:
        body_font = load_font(find_font(), 34)
        for body_line in text_wrap_pixels(draw, line, body_font, 1680):
            draw_text(draw, (120, y), body_line, font=body_font, fill="#c6d3e3")
            y += 52
        y += 14
    draw.rectangle((0, 952, 1920, 1080), fill="#07101d")
    draw_text(draw, (78, 980), subtitle, font=font_cjk, fill="#fff3c4")
    return image


def wrap_output(text: str, draw: ImageDraw.ImageDraw, font: ImageFont.FreeTypeFont) -> list[str]:
    return text_wrap_pixels(draw, text.rstrip() or "(命令无标准输出)", font, 1690)


def terminal_frames(
    scene: str,
    command: str,
    output: str,
    subtitle: str,
    duration: float,
    font_cjk: ImageFont.FreeTypeFont,
    font_mono: ImageFont.FreeTypeFont,
    frame_no: int,
) -> list[tuple[Path, float]]:
    temp = Image.new("RGB", (1, 1))
    draw = ImageDraw.Draw(temp)
    lines = wrap_output(output, draw, font_mono)
    command_font = load_font(font_cjk.path if hasattr(font_cjk, "path") else find_font(), 21)
    command_line_count = len(text_wrap_pixels(draw, command, command_font, 1630))
    output_y = max(205, 154 + command_line_count * 27 + 20)
    per_page = max(1, (943 - output_y) // 29)
    pages = max(1, (len(lines) + per_page - 1) // per_page)
    page_seconds = duration / pages
    entries = []
    for index in range(pages):
        page_lines = lines[index * per_page : (index + 1) * per_page]
        image = terminal_base(
            scene,
            command,
            subtitle,
            font_cjk,
            font_mono,
            index + 1,
            pages,
            page_lines,
        )
        target = OUT / "frames" / f"{frame_no:03d}_{index + 1:02d}.png"
        image.save(target)
        entries.append((target, page_seconds))
    return entries


def make_report_frame(
    source: Path,
    title: str,
    subtitle: str,
    mobile: bool,
    font_cjk: ImageFont.FreeTypeFont,
    font_mono: ImageFont.FreeTypeFont,
    frame_no: int,
) -> Path:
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
        draw.rounded_rectangle(
            (x - 16, y - 20, x + rendered.width + 16, y + rendered.height + 20),
            radius=20,
            fill="#18263a",
            outline="#71809a",
            width=2,
        )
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


def browser_screenshots(
    html: Path,
    stem: str,
    *,
    comparison: tuple[int, int] | None = None,
) -> tuple[Path, Path]:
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
        if comparison is not None:
            section = page.locator("#fix-comparison")
            section.wait_for(state="visible")
            total = section.locator('[data-rule="total"]')
            before, after = comparison
            if total.get_attribute("data-before") != str(before) or total.get_attribute("data-after") != str(after):
                raise RuntimeError(f"Expected the real report comparison to show {before} → {after} violations")
            section.evaluate("element => element.scrollIntoView({block: 'start'})")
        page.screenshot(path=str(desktop))
        page.set_viewport_size({"width": 390, "height": 844})
        page.evaluate("document.fonts.ready")
        if comparison is not None:
            section.evaluate("element => element.scrollIntoView({block: 'start'})")
        page.screenshot(path=str(mobile), full_page=False)
        browser.close()
    return desktop, mobile


def make_benchmark_frame(source: Path, font_cjk: ImageFont.FreeTypeFont, frame_no: int) -> Path:
    data = json.loads(source.read_text(encoding="utf-8"))
    aggregate = data["aggregate"]
    if not set(RULE_LABELS).issubset(aggregate):
        raise RuntimeError("benchmarks/results.json must contain the seven displayed rule classes")

    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 12), fill="#53d6b2")
    draw_text(draw, (96, 66), "可信度 · 变异基准结果", font=load_font(find_font(), 48), fill="#f4f7fb")
    draw_text(
        draw,
        (100, 137),
        "来源：benchmarks/results.json   ·   选取七类规则；变异基准，非真实缺陷分布",
        font=font_cjk,
        fill="#aebed2",
    )

    left, right = 96, 1824
    name_x, detection_x, repair_x = 122, 760, 1320
    draw.rounded_rectangle((left, 205, right, 266), radius=12, fill="#18263a")
    draw_text(draw, (name_x, 222), "规则类别", font=font_cjk, fill="#53d6b2")
    draw_text(draw, (detection_x, 222), "检出率（TP / 正例）", font=font_cjk, fill="#53d6b2")
    draw_text(draw, (repair_x, 222), "自动修复复检通过率", font=font_cjk, fill="#53d6b2")

    row_y = 277
    row_height = 81
    small = load_font(find_font(), 24)
    for index, (rule, label) in enumerate(RULE_LABELS.items()):
        item = aggregate[rule]
        positive_total = item["tp"] + item["fn"]
        recall = item.get("recall")
        detection = "N/A" if recall is None else f"{recall:.1%}   {item['tp']}/{positive_total}"
        repair = item.get("repair")
        repair_value = (
            "—" if repair is None else (f"{repair['success_rate']:.1%}   {repair['passed']}/{repair['eligible']}")
        )
        y = row_y + index * row_height
        if index % 2 == 0:
            draw.rounded_rectangle((left, y, right, y + row_height - 5), radius=10, fill="#111c2c")
        draw_text(draw, (name_x, y + 19), label, font=font_cjk, fill="#f0f4fa")
        draw_text(draw, (detection_x, y + 19), detection, font=small, fill="#d7e0ed")
        draw_text(draw, (repair_x, y + 19), repair_value, font=small, fill="#d7e0ed")

    draw_text(
        draw,
        (122, 870),
        "— 表示该规则没有自动修复项；通过率分母为可自动修复的变异缺陷。",
        font=font_cjk,
        fill="#aebed2",
    )
    draw.rectangle((0, 958, 1920, 1080), fill="#07101d")
    draw_text(draw, (78, 980), "检出率为变异标注样本召回率，不代表真实工程缺陷分布。", font=font_cjk, fill="#fff3c4")
    target = OUT / "frames" / f"{frame_no:03d}.png"
    image.save(target)
    return target


def make_field_test_frame(
    source: Path, font_cjk: ImageFont.FreeTypeFont, font_mono: ImageFont.FreeTypeFont, frame_no: int
) -> Path:
    """Build field-test claims from the published report, not duplicated constants."""
    report = source.read_text(encoding="utf-8")
    sample_section = report.split("## 来源与样本身份", 1)[1].split("## 内部结构实查", 1)[0]
    project_count = sum(bool(re.match(r"^\| 0[1-8] \|", row)) for row in sample_section.splitlines())
    crash_free = bool(re.search(r"本轮真实样本重跑未出现需新增修复的崩溃", report))
    parser_fixes = sum(
        bool(re.search(pattern, report))
        for pattern in (
            r"完成 ZIP 分派与 archive\.py",
            r"根因在 `epru\._array_record\(\)` 的 ATTR 转换",
            r"修复在 V3 解析处只把 ROUND",
        )
    )
    if project_count != 8 or parser_fixes == 0:
        raise RuntimeError("docs/field-test.md is missing the expected sample table or parser-fix records")

    image = Image.new("RGB", SIZE, "#0c1220")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1919, 12), fill="#53d6b2")
    draw_text(draw, (100, 70), "真实工程实地测试", font=load_font(find_font(), 52), fill="#f4f7fb")
    draw_text(draw, (104, 148), "来源：docs/field-test.md · 公开样本与解析器回归记录", font=font_cjk, fill="#aebed2")
    metrics = [
        (f"{project_count} 个", "公开开源工程"),
        ("0 个" if crash_free else "待核对", "崩溃"),
        (f"{parser_fixes} 个", "发现并修复的解析问题"),
    ]
    x_positions = [105, 690, 1275]
    for x, (value, label) in zip(x_positions, metrics, strict=False):
        draw.rounded_rectangle((x, 300, x + 500, 610), radius=22, fill="#111c2c", outline="#2b4058", width=2)
        draw_text(draw, (x + 42, 360), value, font=load_font(find_font(), 66), fill="#53d6b2")
        draw_text(draw, (x + 42, 485), label, font=load_font(find_font(), 31), fill="#d7e0ed")
    draw_text(
        draw, (106, 720), "样本身份与修复细节可在 field-test.md 复核；真实样本本轮只读。", font=font_cjk, fill="#aebed2"
    )
    draw.rectangle((0, 958, 1920, 1080), fill="#07101d")
    draw_text(draw, (78, 980), "统计直接读取实地测试记录；工程本体未复制进仓库。", font=font_cjk, fill="#fff3c4")
    target = OUT / "frames" / f"{frame_no:03d}.png"
    image.save(target)
    return target


def make_synthetic_eprj2(path: Path) -> None:
    """Create a minimal, intentionally narrow-line SQLite EPRJ2 demo fixture."""
    rows = [
        ["DOCTYPE", "PCB"],
        ["LINE", "line-1", 0, "N1", 1, 0, 0, 500, 0, 1, 0],
    ]
    data = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE documents (uuid TEXT, docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES ('pcb-1', 3, ?)", (data,))
        db.execute("INSERT INTO documents VALUES ('other', 1, ?)", ('["SCH","untouched"]\n',))


def mcp_demo_excerpt(source: Path) -> str:
    text = source.read_text(encoding="utf-8")
    match = re.search(r"```text\s*\n(.*?)\n```", text, flags=re.S)
    if not match:
        raise RuntimeError(f"No text transcript found in {source}")
    lines = match.group(1).splitlines()
    start = lines.index("user")
    end = next(i for i in range(start, len(lines)) if "mcp: dfm/dfm_check (completed)" in lines[i])
    return "\n".join(lines[start : end + 1]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--voiceover-dir", type=Path, metavar="DIR",
        help="mix local s00.mp3, s01.mp3, ... using demo/narration.json into demo_voiced.mp4",
    )
    parser.add_argument(
        "--quickstart",
        type=Path,
        default=Path(
            os.environ.get(
                "DFM_DEMO_QUICKSTART",
                str(Path.home() / "LCEDA-Pro" / "example-projects" / "示例工程_快速入门.eprj2"),
            )
        ),
        help="path to the real quickstart .eprj2 (or set DFM_DEMO_QUICKSTART)",
    )
    args = parser.parse_args()
    recordings = None
    if args.voiceover_dir is not None:
        try:
            recordings = load_voiceovers(args.voiceover_dir)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "frames").mkdir(parents=True, exist_ok=True)
    (OUT / "work").mkdir(parents=True, exist_ok=True)

    chinese_font = find_font()
    font_cjk = load_font(chinese_font, 30)
    font_mono = find_mono_font()
    cli = cli_executable()
    entries: list[tuple[Path, float]] = []
    frame_no = 1

    # The first scene is an actual public CLI run in a clean, relative directory.
    try_folder = OUT / "work" / "one_command"
    try_folder.mkdir(parents=True, exist_ok=True)
    stdout = run_cli(
        [*cli, "try", "--format", "eprj3", "-o", "out/"],
        "dfm-agent try --format eprj3 -o out/",
        try_folder / "try.txt",
        try_folder,
        try_folder / "out" / "demo.eprj3",
    )
    summary = json.loads((try_folder / "out" / "summary.json").read_text(encoding="utf-8"))
    if summary["format"] != "eprj3" or not summary["original_unchanged"]:
        raise RuntimeError("The one-command demo must use EPRJ3 and preserve the original")
    violation_change = (summary["violations_before"], summary["violations_after"])
    if violation_change[1] >= violation_change[0]:
        raise RuntimeError("The one-command demo must reduce the real violation count")
    entries.extend(
        terminal_frames(
            "评委视角 · 一条命令体验",
            "dfm-agent try --format eprj3 -o out/",
            stdout,
            f"一条命令完成 EPRJ3 离线体验：违规 {violation_change[0]} → {violation_change[1]}；原工程未改动。",
            10,
            font_cjk,
            font_mono,
            frame_no,
        )
    )
    frame_no += 1
    desktop, mobile = browser_screenshots(
        try_folder / "out" / "report.html", "try_comparison", comparison=violation_change
    )
    for screenshot, is_mobile in ((desktop, False), (mobile, True)):
        frame = make_report_frame(
            screenshot,
            "report.html · 修复前后对比 · " + ("手机宽度" if is_mobile else "桌面宽度"),
            f"原板与写回副本独立复检：{violation_change[0]} → {violation_change[1]}；" + (
                "390 px 浏览器响应式预览。" if is_mobile else "真实报告截图，展示计数与已写回尺寸。"
            ),
            is_mobile,
            font_cjk,
            font_mono,
            frame_no,
        )
        entries.append((frame, 8))
        frame_no += 1

    samples = [("quickstart", args.quickstart.expanduser().resolve())]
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
        folder = OUT / "work" / sample_name
        folder.mkdir(parents=True, exist_ok=True)
        staged_source = folder / source.name
        shutil.copy2(source, staged_source)
        (folder / "out").mkdir(parents=True, exist_ok=True)
        check_path = folder / "check.json"
        report_path = folder / "out" / "report.html"
        source_arg = staged_source.name
        shown_prefix = f"cd demo/out/work/{sample_name} && dfm-agent"
        steps = [
            ("stats", ["stats", source_arg], folder / "stats.txt", "统计板级对象"),
            ("check", ["check", source_arg, "--profile", "2layer", "--edge", "cnc"], check_path, "运行 DFM 检查"),
            ("fix", ["fix", source_arg, "--dry-run", "--format", "text"], folder / "fix.txt", "修复计划 dry-run"),
            (
                "render",
                ["render", source_arg, "--check", "check.json", "-o", "out/board.svg"],
                folder / "render.txt",
                "生成 SVG 板图预览",
            ),
            (
                "report",
                ["report", source_arg, "--profile", "2layer", "--edge", "cnc", "-o", "out/report.html"],
                folder / "report.txt",
                "生成单文件 HTML 报告",
            ),
        ]
        for step, arguments, output_path, title in steps:
            shown = f"{shown_prefix} {shlex.join(arguments)}"
            stdout = run_cli([*cli, *arguments], shown, output_path, folder, staged_source)
            if step == "check":
                # Keep the full machine-readable evidence for SVG rendering;
                # show the real CLI's concise Chinese output in the video.
                arguments = [*arguments, "--format", "text"]
                shown = f"{shown_prefix} {shlex.join(arguments)}"
                stdout = run_cli([*cli, *arguments], shown, folder / "check.txt", folder, staged_source)
            entries.extend(
                terminal_frames(
                    f"{sample_name} / {title}",
                    shown,
                    stdout,
                    scene_subtitles[step],
                    4.5,
                    font_cjk,
                    font_mono,
                    frame_no,
                )
            )
            frame_no += 1
        desktop, mobile = browser_screenshots(report_path, sample_name)
        for screenshot, title, caption, is_mobile in (
            (
                desktop,
                f"{sample_name} 报告 · 桌面宽度",
                "桌面视口 1920 px；HTML 报告由 headless Chromium 实际截图。",
                False,
            ),
            (
                mobile,
                f"{sample_name} 报告 · 手机宽度",
                "窄屏视口 390 px；这是浏览器响应式预览，不代表手机实机验证。",
                True,
            ),
        ):
            frame = make_report_frame(screenshot, title, caption, is_mobile, font_cjk, font_mono, frame_no)
            entries.append((frame, 4))
            frame_no += 1

    benchmark_path = ROOT / "benchmarks" / "results.json"
    if not benchmark_path.is_file():
        raise SystemExit(f"Missing benchmark results: {benchmark_path}")
    benchmark_frame = make_benchmark_frame(benchmark_path, font_cjk, frame_no)
    entries.append((benchmark_frame, 6))
    frame_no += 1

    synthetic_folder = OUT / "work" / "synthetic_writeback"
    synthetic_folder.mkdir(parents=True, exist_ok=True)
    synthetic_source = synthetic_folder / "demo_synthetic.eprj2"
    synthetic_output = synthetic_folder / "demo_synthetic_fixed.eprj2"
    make_synthetic_eprj2(synthetic_source)
    synthetic_steps = [
        (
            "check",
            ["check", synthetic_source.name, "--profile", "2layer", "--edge", "cnc", "--format", "text"],
            synthetic_folder / "check_before.txt",
            "寫回前檢查",
            "先检查合成板上的窄线问题；本镜头使用演示用合成工程。",
        ),
        (
            "fix",
            ["fix", synthetic_source.name, "--apply", "-o", synthetic_output.name, "--format", "text"],
            synthetic_folder / "fix_apply.txt",
            "写回到工程副本",
            "执行 fix --apply -o 副本；源工程保留，画面注明演示用合成工程。",
        ),
        (
            "check",
            ["check", synthetic_output.name, "--profile", "2layer", "--edge", "cnc", "--format", "text"],
            synthetic_folder / "check_after.txt",
            "副本写回后复检",
            "再检查输出副本，对比修复前后的离线规则结果。",
        ),
    ]
    for _step, arguments, output_path, title, subtitle in synthetic_steps:
        shown = f"cd demo/out/work/synthetic_writeback && dfm-agent {shlex.join(arguments)}"
        stdout = run_cli([*cli, *arguments], shown, output_path, synthetic_folder, synthetic_source)
        entries.extend(
            terminal_frames(
                f"合成工程 / {title}",
                shown,
                stdout,
                subtitle,
                4.3,
                font_cjk,
                font_mono,
                frame_no,
            )
        )
        frame_no += 1

    field_path = ROOT / "docs" / "field-test.md"
    field_frame = make_field_test_frame(field_path, font_cjk, font_mono, frame_no)
    entries.append((field_frame, 5.5))
    frame_no += 1

    mcp_path = ROOT / "samples" / "mcp_e2e" / "codex_gpt-6.1-sol.md"
    mcp_command = "读取 samples/mcp_e2e/codex_gpt-6.1-sol.md · Codex → MCP dfm_check"
    mcp_frame_entries = terminal_frames(
        "真实模型端到端 / MCP 调用片段",
        mcp_command,
        mcp_demo_excerpt(mcp_path),
        "展示记录中的 Codex 请求与 MCP dfm_check 调用回执。",
        5.5,
        font_cjk,
        font_mono,
        frame_no,
    )
    entries.extend(mcp_frame_entries)
    frame_no += 1

    desktop_segments = [
        ("Windows 桌面实录占位：DRC 修复前", "请录制真实工程打开状态与 DRC 修复前结果；画面和计数以实测为准。"),
        ("Windows 桌面实录占位：修复后 DRC 复验", "展示修复操作、保存工程，再运行原生 DRC；不要用离线规则结果代替。"),
        ("Windows 桌面实录占位：Gerber 导出", "展示原生导出过程、输出目录与实际 Gerber 文件；完成后替换本占位卡。"),
    ]
    for title, subtitle in desktop_segments:
        image = card(
            title,
            subtitle,
            ["待替换：Windows 嘉立创 EDA 专业版真实桌面录屏", "只录制实际完成的操作和结果，不添加未验证的成功提示。"],
            font_cjk,
            font_mono,
            accent="#efad55",
        )
        path = OUT / "frames" / f"{frame_no:03d}.png"
        image.save(path)
        entries.append((path, 7 if "Gerber" not in title else 6))
        frame_no += 1

    ending = card(
        "DFM Agent · GitHub",
        TAG,
        ["https://github.com/318973613/jilc-dfm-agent", "离线 CLI、报告桌面/窄屏截图已生成；桌面实录与配音待补"],
        font_cjk,
        font_mono,
    )
    ending_path = OUT / "frames" / f"{frame_no:03d}.png"
    ending.save(ending_path)
    entries.append((ending_path, 5))

    total_duration = sum(seconds for _, seconds in entries)
    if not 100 <= total_duration <= 120:
        raise RuntimeError(f"Expected a 100–120-second timeline, got {total_duration:g}s")
    elapsed = 0.0
    timeline = []
    for path, seconds in entries:
        timeline.append({"start": round(elapsed, 3), "duration": seconds, "frame": str(path.relative_to(OUT))})
        elapsed += seconds
    (OUT / "timeline.json").write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")
    concat_file = OUT / "frames.txt"
    lines = []
    for path, seconds in entries:
        escaped = str(path.resolve()).replace("'", "'\\''")
        lines += [f"file '{escaped}'", f"duration {seconds:.6f}"]
    lines.append(f"file '{entries[-1][0].resolve()}" + "'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    video = OUT / "demo_draft.mp4"
    audit = {
        "frames": len(entries),
        "missing_glyphs": [],
        "fonts": {key: "".join(sorted(chars)) for key, chars in GLYPH_AUDIT.items()},
    }
    (OUT / "glyph_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = subprocess.run(
        [
            ffmpeg_path(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            "frames.txt",
            "-vf",
            "fps=30,format=yuv420p",
            "-t",
            f"{total_duration:g}",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "medium",
            "-crf",
            "22",
            "-movflags",
            "+faststart",
            "demo_draft.mp4",
        ],
        cwd=OUT,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError("ffmpeg failed:\n" + result.stderr)
    print(f"Video: {video.relative_to(ROOT)}")
    if recordings is not None:
        voiced = mix_voiceovers(video, recordings, total_duration)
        print(f"Voiced video: {voiced.relative_to(ROOT)}")
    print(f"Timeline: {total_duration:g} seconds, {len(entries)} frames/scenes, 1920x1080, 30 fps")
    print(f"Frames, CLI outputs, reports, and browser screenshots: {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
