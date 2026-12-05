#!/usr/bin/env python3
"""Run the real EPRJ3 quickstart and render its unedited output (requires Pillow).

Run from any directory: python scripts/demo/make_try_gif.py
Uses a system Noto CJK font; exports a transcript and the decoded final PNG to /tmp.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "img" / "try.gif"
WIDTH = 900
PADDING = 26
LINE_HEIGHT = 31


def system_font() -> ImageFont.FreeTypeFont:
    """Fontconfig selects the Simplified Chinese face in the system collection."""
    try:
        match = subprocess.run(
            ["fc-match", "-f", "%{file}|%{index}|%{family}", "Noto Sans Mono CJK SC"],
            capture_output=True,
            text=True,
            check=True,
        )
        filename, index, family = match.stdout.split("|", 2)
        if "Noto" in family and "CJK" in family:
            return ImageFont.truetype(filename, size=20, index=int(index))
    except (OSError, ValueError, subprocess.CalledProcessError):
        pass
    fallback = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
    if fallback.is_file():
        return ImageFont.truetype(str(fallback), size=20, index=2)
    raise RuntimeError("Install the system fonts-noto-cjk package before generating the GIF.")


def check_glyphs(font: ImageFont.FreeTypeFont, text: str) -> int:
    """Compare rasterized characters against FreeType's missing-glyph bitmap."""
    missing = font.getmask("\U0010ffff")
    characters = {char for char in text if not char.isspace()}
    for char in sorted(characters):
        mask = font.getmask(char)
        if mask.size == missing.size and bytes(mask) == bytes(missing):
            raise RuntimeError(f"Missing glyph: {char!r} (U+{ord(char):04X})")
    return len(characters)


def wrap_line(text: str, font: ImageFont.FreeTypeFont) -> list[str]:
    """Wrap at measured glyph widths without deleting or replacing characters."""
    rows = []
    row = ""
    for char in text:
        if row and font.getlength(row + char) > WIDTH - 2 * PADDING:
            rows.append(row)
            row = ""
        row += char
    rows.append(row)
    return rows


def render(rows: list[tuple[str, str]], height: int, font: ImageFont.FreeTypeFont) -> Image.Image:
    frame = Image.new("RGB", (WIDTH, height), "#101720")
    draw = ImageDraw.Draw(frame)
    draw.rectangle((0, 0, WIDTH, 48), fill="#202b38")
    for x, color in ((25, "#ff6b6b"), (48, "#f5c267"), (71, "#57c79a")):
        draw.ellipse((x - 5, 19, x + 5, 29), fill=color)
    draw.text((100, 8), "DFM Agent · EPRJ3", font=font, fill="#c8d5e5")
    for number, (line, color) in enumerate(rows):
        draw.text((PADDING, 66 + number * LINE_HEIGHT), line, font=font, fill=color)
    return frame


def main() -> None:
    font = system_font()
    # Only the invoked command is added as a shell prompt. All following text is
    # captured verbatim, including generated paths and the real violation count.
    with tempfile.TemporaryDirectory(prefix="dfm-try-", dir="/tmp") as directory:
        arguments = ["-m", "dfm_agent", "try", "--format", "eprj3", "-o", str(Path(directory) / "out")]
        result = subprocess.run(
            [sys.executable, *arguments],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            check=True,
        )
        command = "$ " + shlex.join(["python", *arguments])
        transcript = command + "\n" + result.stdout
        Path("/tmp/dfm-try-output.txt").write_text(transcript, encoding="utf-8")
        print(transcript, end="")

    title = "DFM Agent · EPRJ3"
    glyph_count = check_glyphs(font, title + transcript)
    groups = [wrap_line(command, font)]
    groups.extend(wrap_line(line, font) for line in result.stdout.splitlines())
    if len(groups) < 2:
        raise RuntimeError("The CLI did not produce any output.")
    height = 66 + sum(map(len, groups)) * LINE_HEIGHT + PADDING
    rows: list[tuple[str, str]] = []
    frames = []
    for number, group in enumerate(groups):
        color = "#78e0b5" if number == 0 else "#dce6f2"
        rows.extend((line, color) for line in group)
        frames.append(render(rows, height, font))

    # One shared palette keeps text antialiasing consistent and GIF size small.
    palette = frames[-1].quantize(colors=64)
    indexed = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    indexed[0].save(
        TARGET,
        save_all=True,
        append_images=indexed[1:],
        duration=[650] * (len(indexed) - 1) + [3000],
        loop=0,
        optimize=True,
        disposal=1,
    )

    # Verify the actual encoded file and export its decoded final frame.
    if TARGET.stat().st_size >= 1_500_000:
        raise RuntimeError("GIF exceeds the 1.5 MB limit.")
    with Image.open(TARGET) as decoded:
        if decoded.n_frames != len(frames) or decoded.size != (WIDTH, height):
            raise RuntimeError("Encoded GIF frame count or dimensions are incorrect.")
        for index in range(decoded.n_frames):
            decoded.seek(index)
            decoded.load()
            if decoded.size != (WIDTH, height):
                raise RuntimeError(f"Invalid dimensions in frame {index}")
        if decoded.info.get("duration") != 3000:
            raise RuntimeError("The final frame must last exactly three seconds.")
        decoded.convert("RGB").save("/tmp/dfm-try-last.png")
    print(f"GIF: {len(frames)} frames, {WIDTH}x{height}, {TARGET.stat().st_size:,} bytes; final hold 3000 ms")
    print(f"Font: {font.path}, face {font.index}; {glyph_count} characters checked, no missing glyphs")
    print("Decoded final frame: /tmp/dfm-try-last.png; transcript: /tmp/dfm-try-output.txt")


if __name__ == "__main__":
    main()
