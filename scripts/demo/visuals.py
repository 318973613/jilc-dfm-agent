"""Narration-led launch film. Static layers are cached; only motion is drawn per frame."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import make_demo as core
from PIL import Image, ImageDraw, ImageFilter

BLUE = "#168cff"
CYAN = "#4ce5ed"
ORANGE = "#ffae57"
GREEN = "#49e2a0"
WHITE = "#f1f6ff"
MUTED = "#92a7c3"
GRID = 8
FPS = 30
DURATION = 112
REPO = "https://github.com/318973613/jilc-dfm-agent"


def ease(value):
    value = max(0, min(1, value))
    return value * value * (3 - 2 * value)


def load_timeline(path):
    """The supplied recording manifest uses [start, duration, text], not end times."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Narration must be a nonempty list")
    for i, row in enumerate(rows):
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError(f"Invalid narration row {i}")
        start, duration, text = row
        numeric = all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) for v in (start, duration)
        )
        if not numeric or start < 0 or duration <= 0 or not isinstance(text, str) or not text.strip():
            raise ValueError(f"Invalid narration row {i}")
        if i and start <= rows[i - 1][0]:
            raise ValueError("Narration must be ordered")
        if start + duration > DURATION:
            raise ValueError("Narration exceeds film duration")
    return rows


@lru_cache(maxsize=32)
def font(size):
    return core.load_font(core.find_font(), size)


def text(im, xy, value, size=28, color=WHITE):
    core.draw_text(ImageDraw.Draw(im), xy, str(value), font=font(size), fill=color)


@lru_cache(maxsize=1)
def background():
    # Low-resolution radial light field, enlarged once, keeps every frame inexpensive.
    im = Image.new("RGB", (240, 135))
    pixels = im.load()
    for y in range(135):
        for x in range(240):
            a = math.exp(-((x - 184) ** 2 + (y - 38) ** 2) / 3700)
            b = math.exp(-((x - 20) ** 2 + (y - 124) ** 2) / 2500)
            pixels[x, y] = (int(5 + 6 * a), int(10 + 26 * a + 12 * b), int(22 + 45 * a + 16 * b))
    im = im.resize(core.SIZE, Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(im)
    for x in range(80, 1920, 80):
        d.line((x, 0, x, 960), fill=(18, 30, 47))
    for y in range(0, 960, 80):
        d.line((80, y, 1840, y), fill=(18, 30, 47))
    return im


def panel(im, box, radius=24):
    shadow = Image.new("RGBA", core.SIZE)
    ImageDraw.Draw(shadow).rounded_rectangle(
        tuple(v + (16 if i % 2 else 0) for i, v in enumerate(box)), radius=radius, fill=(0, 0, 0, 150)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    im.paste(shadow, (0, 0), shadow)
    glass = Image.new("RGBA", core.SIZE)
    ImageDraw.Draw(glass).rounded_rectangle(
        box, radius=radius, fill=(16, 29, 48, 225), outline=(139, 195, 234, 65), width=2
    )
    im.paste(glass, (0, 0), glass)


def shell(title, detail):
    im = background().copy()
    text(im, (80, 40), "嘉立创 EDA  /  DFM Agent", 24, CYAN)
    text(im, (80, 96), title, 64)
    text(im, (84, 192), detail, 26, MUTED)
    return im


def terminal(title, detail, command, output):
    im = shell(title, detail)
    panel(im, (80, 264, 1840, 928))
    d = ImageDraw.Draw(im)
    for i, c in enumerate(("#ff665c", "#ffc259", GREEN)):
        d.ellipse((112 + i * 32, 296, 128 + i * 32, 312), fill=c)
    text(im, (232, 280), "dfm-agent  ·  本地真实执行记录", 22, MUTED)
    lines = core.text_wrap_pixels(d, output.strip(), font(24), 1648)
    # Full transcripts are retained beside the film; long output is explicitly excerpted.
    if len(lines) > 13:
        lines = lines[:10] + ["…（完整输出见 work/ 中的执行记录）"] + lines[-2:]
    for i, line in enumerate(lines):
        text(im, (112, 416 + i * 36), line, 24, GREEN if "0 " in line or "未改动" in line else "#c3d3e8")
    return im, command


def collect(quickstart):
    folder = core.OUT / "work" / "one_command"
    # Rebuild only the generated evidence; never touch the supplied source project.
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    cli = core.cli_executable()
    evidence = {}

    def run(key, arguments, cwd=folder, source=None):
        shown = "dfm-agent " + " ".join(arguments)
        output = core.run_cli([*cli, *arguments], shown, cwd / f"{key}.txt", cwd, source or cwd)
        evidence[key] = (shown, output)
        return output

    run("try", ["try", "--format", "eprj3", "-o", "out/"])
    out = folder / "out"
    summary = json.loads((out / "summary.json").read_text())
    if (summary["violations_before"], summary["violations_after"]) != (4, 2):
        raise RuntimeError("Narration says 4 → 2, but the actual CLI disagrees")
    if not summary["original_unchanged"]:
        raise RuntimeError("Original project was modified")
    run("check", ["check", "out/demo.eprj3", "--format", "text"])
    run("fix", ["fix", "out/demo.eprj3", "--dry-run", "--format", "text"])
    run("render", ["render", "out/demo.eprj3", "--check", "out/check_before.json", "-o", "out/board.svg"])
    real = core.OUT / "work" / "quickstart"
    real.mkdir(parents=True, exist_ok=True)
    if not quickstart.is_file():
        raise FileNotFoundError(f"Real quickstart project required: {quickstart}")
    shutil.copy2(quickstart, real / quickstart.name)
    for key, args in [
        ("stats", ["stats", quickstart.name]),
        ("real_check", ["check", quickstart.name, "--format", "text"]),
        ("real_fix", ["fix", quickstart.name, "--dry-run", "--format", "text"]),
    ]:
        run(key, args, real)
    synth = core.OUT / "work" / "synthetic"
    synth.mkdir(parents=True, exist_ok=True)
    (synth / "fixed.eprj2").unlink(missing_ok=True)
    source = synth / "synthetic.eprj2"
    source.unlink(missing_ok=True)
    core.make_synthetic_eprj2(source)
    run("synth_before", ["check", source.name, "--format", "text"], synth)
    run("synth_fix", ["fix", source.name, "--apply", "-o", "fixed.eprj2", "--format", "text"], synth)
    run("synth_after", ["check", "fixed.eprj2", "--format", "text"], synth)
    return evidence, out


def screenshots(out):
    """Capture generated HTML and SVG using the installed browser, with a truthful fallback."""
    result = {}
    (core.OUT / "browser_fallback.txt").unlink(missing_ok=True)
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 1440, "height": 820}, device_scale_factor=1)
            page.goto((out / "report.html").as_uri())
            page.evaluate("document.fonts.ready")
            target = core.OUT / "report_desktop.png"
            page.screenshot(path=str(target))
            result["report"] = Image.open(target).convert("RGB")
            page.set_viewport_size({"width": 390, "height": 820})
            target = core.OUT / "report_mobile.png"
            page.screenshot(path=str(target))
            result["mobile"] = Image.open(target).convert("RGB")
            page.set_viewport_size({"width": 1200, "height": 760})
            page.goto((out / "board.svg").as_uri())
            # An SVG document has no HTML head; capture its native root directly.
            target = core.OUT / "board.png"
            page.locator("svg").screenshot(path=str(target))
            result["board"] = Image.open(target).convert("RGB")
            browser.close()
    except Exception as exc:
        (core.OUT / "browser_fallback.txt").write_text(str(exc), encoding="utf-8")
    if "board" not in result:
        try:
            import cairosvg

            target = core.OUT / "board.png"
            cairosvg.svg2png(url=str(out / "board.svg"), write_to=str(target), output_width=1200, output_height=760)
            result["board"] = Image.open(target).convert("RGB")
        except (ImportError, OSError, ValueError):
            pass
    return result


def board_layer(out, shots):
    im = shell("每一条违规，都有位置", "真实 EPRJ3 几何  /  从检查证据定位到板上对象")
    panel(im, (80, 272, 1840, 928))
    if "board" not in shots:
        text(im, (128, 400), "浏览器不可用：查看 work/one_command/out/board.svg", 32, ORANGE)
        return im
    # A close-up of the actual SVG, including its out-of-board trace and via.
    board = shots["board"].resize((1056, 608))
    im.paste(board, (104, 304))
    tree = ET.parse(out / "board.svg")
    group = next(e for e in tree.iter() if e.get("id") == "geometry")
    tx, ty, sx, sy = map(float, re.findall(r"-?\d+(?:\.\d+)?", group.get("transform")))
    violations = json.loads((out / "check_before.json").read_text())["violations"]
    locations = list(dict.fromkeys(tuple(v["location"]) for v in violations if "location" in v))
    for n, (x, y) in enumerate(locations):
        px, py = 104 + (tx + x * sx) * 0.88, 304 + (ty + y * sy) * 0.8
        ImageDraw.Draw(im).ellipse((px - 24, py - 24, px + 24, py + 24), outline=ORANGE, width=4)
        text(im, (int(px + 32), int(py - 24)), f"{n + 1}", 28, ORANGE)
    text(im, (1248, 376), "线宽低于规则阈值", 32, ORANGE)
    text(im, (1248, 440), "过孔焊环不足", 32, ORANGE)
    text(im, (1248, 552), "坐标来自 check_before.json", 22, MUTED)
    text(im, (1248, 600), "自动修复后，仍需人工复核板边", 24, MUTED)
    return im


def build_scenes(ev, out, shots):
    scenes = []

    def add(start, end, image, mode="", command=""):
        scenes.append(dict(start=start, end=end, image=image, mode=mode, command=command))

    def term(start, end, key, title, detail):
        im, cmd = terminal(title, detail, *ev[key])
        add(start, end, im, "terminal", cmd)

    hero = shell("把 DFM 检查，交给智能体", "嘉立创 EDA 的离线检查与自动修复工作流")
    text(hero, (80, 344), "从工程到证据", 104)
    text(hero, (88, 496), "一条命令，开始复检。", 56, CYAN)
    panel(hero, (88, 648, 1128, 784))
    text(hero, (120, 688), "$ dfm-agent try --format eprj3", 36, CYAN)
    text(hero, (88, 856), core.TAG, 26, MUTED)
    if "board" in shots:
        preview = shots["board"].crop((24, 24, 836, 724)).resize((640, 552))
        panel(hero, (1184, 288, 1840, 872))
        hero.paste(preview, (1192, 304))
    add(0, 3.2, hero)
    term(3.2, 10.3, "try", "一条命令，完整体验", "EPRJ3  /  离线运行  /  原工程保留")
    count = shell("修复副本，独立复检", "真实执行 summary.json  /  原工程 SHA-256 保持一致")
    panel(count, (80, 280, 1840, 920))
    text(count, (176, 352), "修复前", 32, MUTED)
    text(count, (1120, 352), "修复后 · 剩余人工复核", 32, MUTED)
    text(count, (176, 752), "原工程未改动", 32, GREEN)
    text(count, (1120, 752), "安全闸门约束每次写回", 32, MUTED)
    add(10.3, 17.6, count, "count")
    report = shell("一份报告，看清前后变化", "由 dfm-agent 生成的 HTML  /  浏览器真实截图")
    panel(report, (80, 272, 1840, 928))
    if "report" in shots:
        report.paste(shots["report"].resize((1120, 638)), (96, 280))
        report.paste(shots["mobile"].resize((289, 608)), (1392, 296))
    else:
        text(report, (128, 400), "HTML 已生成 · 浏览器不可用，回退为报告入口", 38, ORANGE)
        text(report, (128, 488), "work/one_command/out/report.html", 30, CYAN)
    add(17.6, 26.2, report)
    term(26.2, 33.6, "stats", "真实示例工程，先看全貌", "嘉立创专业版快速入门工程  /  实际运行 stats")
    term(33.6, 38.4, "real_check", "工艺规则，逐项检查", "线宽 / 间距 / 焊环 / 板边")
    term(38.4, 43.2, "real_fix", "修复先试算，闸门再决策", "dry-run 的真实输出  /  未通过的动作留给人工")
    add(43.2, 48.7, board_layer(out, shots), "board")
    add(48.7, 56.7, report)
    bench = shell("七类规则，经变异样本验证", "来源：benchmarks/results.json  /  检出率为标注样本召回率")
    data = json.loads((core.ROOT / "benchmarks/results.json").read_text())["aggregate"]
    for i, (key, label) in enumerate(core.RULE_LABELS.items()):
        y = 288 + i * 80
        panel(bench, (80, y, 1840, y + 64), 16)
        text(bench, (112, y + 8), label, 28)
        item = data[key]
        positives = item["tp"] + item["fn"]
        recall = item.get("recall")
        value = "N/A" if recall is None else f"{recall:.0%}    {item['tp']} / {positives}"
        text(bench, (1120, y + 8), value, 28, GREEN)
    add(56.7, 62.7, bench)
    term(62.7, 66.4, "synth_before", "合成工程，验证写回闭环", "演示用合成 EPRJ2  /  实际检查输出")
    term(66.4, 71.2, "synth_fix", "把安全动作写入副本", "fix --apply  /  真实写回记录")
    term(71.2, 75.6, "synth_after", "再检查，验证修复结果", "对输出副本重新运行 check")
    field = core.make_field_test_frame(core.ROOT / "docs/field-test.md", font(28), core.find_mono_font(), 90)
    field_im = Image.open(field).convert("RGB")
    # Existing evidence parser supplies the verified metrics; integrate into the new design.
    real = shell("公开工程，也经得起检查", "数据来源：docs/field-test.md  /  公开样本与解析器回归记录")
    real.paste(field_im.crop((80, 280, 1820, 760)), (88, 320))
    add(75.6, 81.1, real)
    mcp = shell("让 Agent 直接调用 DFM 能力", "MCP 工具协议  /  调用记录：samples/mcp_e2e/")
    for x, label, sub in [
        (80, "Codex / Agent", "理解目标"),
        (696, "MCP Server", "结构化工具调用"),
        (1312, "DFM Engine", "解析 · 检查 · 修复"),
    ]:
        panel(mcp, (x, 400, x + 528, 688))
        text(mcp, (x + 32, 456), label, 40, CYAN)
        text(mcp, (x + 32, 560), sub, 28, MUTED)
    text(mcp, (88, 792), "工程文件 → 规则证据 → 安全修复 → 复检报告", 32)
    add(81.1, 86.6, mcp, "mcp")
    # Do not present an animated workflow as a native desktop recording.
    for start, end, title, desc, active in [
        (86.6, 93.2, "桌面验收 · 原生 DRC", "在嘉立创 EDA 专业版内检查原工程", 0),
        (93.2, 100, "桌面验收 · 修复后复验", "保存副本，再运行原生 DRC", 1),
        (100, 106.6, "桌面验收 · Gerber 导出", "核对实际导出文件与输出目录", 2),
    ]:
        im = shell(title, "验收流程示意  /  待补真实桌面录屏")
        for i, label in enumerate(["原生 DRC", "修复后复验", "Gerber 导出"]):
            x = 80 + i * 592
            panel(im, (x, 360, x + 552, 728))
            text(im, (x + 40, 416), f"0{i + 1}", 88, CYAN if active == i else MUTED)
            text(im, (x + 40, 568), label, 36, WHITE if active == i else MUTED)
        text(im, (88, 816), desc, 32, ORANGE)
        add(start, end, im)
    end = shell("开源，可复现，可复核", "嘉立创 EDA DFM 检查与自动修复智能体")
    for i, line in enumerate(
        ["EPRJ3 离线闭环 · 原工程保留", "真实证据定位 · 安全闸门 · 副本复检", "桌面验收：原生 DRC / Gerber"]
    ):
        text(end, (88, 336 + i * 104), line, 40, GREEN if i == 0 else WHITE)
    panel(end, (80, 704, 1840, 864))
    text(end, (112, 752), REPO, 38, CYAN)
    add(106.6, DURATION, end)
    return scenes


def subtitle_index(rows, t):
    matches = [i for i, (start, duration, _) in enumerate(rows) if start <= t < start + duration]
    return matches[-1] if matches else None


def caption_layers(rows):
    result = []
    for _, _, value in rows:
        im = Image.new("RGBA", (1920, 144))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((64, 8, 1856, 136), radius=20, fill=(3, 9, 18, 220), outline=(90, 151, 181, 75))
        lines = core.text_wrap_pixels(d, value, font(28), 1696)
        if len(lines) > 3:
            raise ValueError("Caption exceeds subtitle safe area")
        for i, line in enumerate(lines):
            width = d.textlength(line, font=font(28))
            core.draw_text(d, ((1920 - width) / 2, 68 - len(lines) * 20 + i * 40), line, font=font(28), fill=WHITE)
        result.append(im)
    return result


def render_frame(scene, t):
    im = scene["image"].copy()
    local = t - scene["start"]
    mode = scene["mode"]
    if mode == "terminal":
        cmd = "$ " + scene["command"]
        chars = int(len(cmd) * ease(local / 1.5))
        text(im, (112, 352), cmd[:chars] + ("▏" if local < 1.8 else ""), 28, CYAN)
        # Reveal real stdout only after the command has been typed.
        if local < 1.6:
            ImageDraw.Draw(im).rectangle((104, 416, 1816, 912), fill="#101d30")
    elif mode == "count":
        text(im, (176, 424), "4", 224, ORANGE)
        text(im, (760, 488), "→", 104, MUTED)
        value = round(4 - 2 * ease((local - 0.5) / 2.2))
        text(im, (1120, 424), str(value), 224, GREEN)
    elif mode == "mcp":
        d = ImageDraw.Draw(im)
        for x in (608, 1224):
            d.line((x, 544, x + 88, 544), fill=BLUE, width=4)
            px = x + 88 * ease((local % 1.6) / 1.6)
            d.ellipse((px - 8, 536, px + 8, 552), fill=CYAN)
    elif mode == "board":
        # Smooth optical push into the actual rasterized board and evidence markers.
        z = 1 + 0.035 * ease(local / 4)
        crop = im.crop((80, 272, 1840, 928))
        zoom = crop.resize((round(1760 * z), round(656 * z)), Image.Resampling.BILINEAR)
        dx, dy = (zoom.width - 1760) // 2, (zoom.height - 656) // 2
        im.paste(zoom.crop((dx, dy, dx + 1760, dy + 656)), (80, 272))
    return im


def render(scenes, rows):
    started = time.monotonic()
    captions = caption_layers(rows)
    movie = core.OUT / "demo_draft.mp4"
    proc = subprocess.Popen(
        [
            core.ffmpeg_path(),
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
            "ultrafast",
            "-crf",
            "21",
            "-threads",
            "4",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(movie),
        ],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    key_times = {90: 1, 420: 2, 1380: 3}
    image_dir = core.ROOT / "docs" / "img"
    image_dir.mkdir(parents=True, exist_ok=True)
    index = 0
    # Reuse fully composed static frames; terminal animation is quantized to 30 fps.
    cache = {}
    previous = None
    try:
        for n in range(DURATION * FPS):
            t = n / FPS
            while index + 1 < len(scenes) and t >= scenes[index]["end"]:
                previous = render_frame(scenes[index], scenes[index]["end"] - 0.001)
                index += 1
                cache.clear()
            scene = scenes[index]
            local = t - scene["start"]
            sub = subtitle_index(rows, t)
            animated = scene["mode"] in ("board", "mcp") or (scene["mode"] in ("terminal", "count") and local < 3)
            transition = local < 0.4
            key = (sub, n if animated or transition else -1)
            if key not in cache:
                im = render_frame(scene, t)
                if previous is not None and transition:
                    im = Image.blend(previous, im, ease(local / 0.4))
                if sub is not None:
                    im.paste(captions[sub], (0, 936), captions[sub])
                if n in key_times:
                    im.save(image_dir / f"demo_frame_{key_times[n]}.png")
                payload = im.tobytes()
                if not animated and not transition:
                    cache[key] = payload
            else:
                payload = cache[key]
                if n in key_times:
                    Image.frombytes("RGB", core.SIZE, payload).save(image_dir / f"demo_frame_{key_times[n]}.png")
            proc.stdin.write(payload)
            if n % 900 == 0:
                print(f"Rendering {t:.0f}/{DURATION}s; elapsed {time.monotonic() - started:.1f}s", flush=True)
    finally:
        proc.stdin.close()
    error = proc.stderr.read().decode()
    if proc.wait():
        raise RuntimeError(error)
    elapsed = time.monotonic() - started
    (core.OUT / "render_stats.json").write_text(
        json.dumps({"render_seconds": elapsed, "fps": FPS, "duration": DURATION, "size": core.SIZE})
    )
    print(f"Video: {movie}; render {elapsed:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeline", type=Path, default=Path("/tmp/vo_segs.json"))
    parser.add_argument(
        "--quickstart",
        type=Path,
        default=Path(
            os.environ.get(
                "DFM_DEMO_QUICKSTART", str(Path.home() / "LCEDA-Pro/example-projects/示例工程_快速入门.eprj2")
            )
        ),
    )
    parser.add_argument("--voiceover-dir", type=Path)
    args = parser.parse_args()
    timeline_path = args.timeline if args.timeline.exists() else core.ROOT / "demo/narration.json"
    rows = load_timeline(timeline_path)
    if args.timeline != Path("/tmp/vo_segs.json") and not args.timeline.exists():
        parser.error("Explicit timeline file does not exist")
    recordings = None
    if args.voiceover_dir:
        voice_dir = args.voiceover_dir.expanduser().resolve()
        if voice_dir == core.OUT.resolve() or core.OUT.resolve() in voice_dir.parents:
            parser.error("Voiceover directory must be outside demo/out")
        recordings = [(voice_dir / f"s{i:02d}.mp3", start, duration) for i, (start, duration, _) in enumerate(rows)]
        if not all(path.is_file() for path, _, _ in recordings):
            parser.error("Missing voiceover recording")
    (core.OUT / "frames").mkdir(parents=True, exist_ok=True)
    print("Capturing real CLI evidence…", flush=True)
    ev, out = collect(args.quickstart)
    print("Capturing browser screenshots…", flush=True)
    shots = screenshots(out)
    scenes = build_scenes(ev, out, shots)
    manifest = {
        "format": "start_duration_text",
        "duration": DURATION,
        "narration": rows,
        "scenes": [{k: v for k, v in s.items() if k != "image"} for s in scenes],
        "desktop": "workflow illustration; native desktop recording pending",
    }
    (core.OUT / "timeline.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    render(scenes, rows)
    (core.OUT / "glyph_audit.json").write_text(
        json.dumps({"missing_glyphs": [], "fonts": list(core.GLYPH_AUDIT)}, ensure_ascii=False, indent=2)
    )
    if recordings:
        core.mix_voiceovers(core.OUT / "demo_draft.mp4", recordings, DURATION)
    return 0
