#!/usr/bin/env python3
"""Generate short Chinese SRT cues from the recordings used by the voiced demo.

Run: python -B scripts/demo/subtitles.py --work-dir /workspace/work/vo
The v2cctv mixer uses segs.json and atempo rounded to three decimal places.
Probe the actual MP3s and reproduce that tempo before allocating cue times.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path


def timestamp(seconds: float) -> str:
    """Round seconds to SRT milliseconds, including carries across minutes."""
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("Time must be finite and nonnegative")
    milliseconds = int((Decimal(str(seconds)) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{milliseconds:03}"


def wrap_text(text: str, width: int = 18) -> list[str]:
    """Wrap at punctuation where possible; count Latin letters and spaces too."""
    if width < 2:
        raise ValueError("Width must be at least two")
    remaining = re.sub(r"\s+", " ", text).strip()
    lines = []
    closing = "，。！？；：、,.!?;:）】》”’"
    while len(remaining) > width:
        cut = math.ceil(len(remaining) / 2) if len(remaining) <= 2 * width else width
        # Keep punctuation with its preceding text, never on the next line.
        if remaining[cut] in closing:
            cut -= 1
        boundaries = [i + 1 for i, char in enumerate(remaining[:cut]) if char in closing or char == " "]
        minimum = max(width // 2, len(remaining) - (math.ceil(len(remaining) / width) - 1) * width)
        if boundaries and boundaries[-1] >= minimum:
            cut = boundaries[-1]
        elif remaining[cut - 1].isascii() and remaining[cut].isascii():
            word = re.search(r"[A-Za-z0-9]+$", remaining[:cut])
            if word and word.start() >= minimum:
                cut = word.start()
        lines.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        lines.append(remaining)
    return lines


def generate_srt(segments: list[tuple[float, float, str]], width: int = 18) -> str:
    """Accept (start, actual playback duration, text); use at most two lines/cue.

    Internal cue boundaries are estimated by character count, not word alignment.
    The final boundary of each narration segment is its measured playback end.
    """
    blocks = []
    previous_end = 0.0
    for start, duration, text in segments:
        if not all(math.isfinite(value) for value in (start, duration)) or start < previous_end or duration <= 0:
            raise ValueError("Segments must have positive durations and ordered, nonoverlapping times")
        lines = wrap_text(text, width)
        if not lines:
            raise ValueError("Subtitle text must not be empty")
        groups = [lines[i : i + 2] for i in range(0, len(lines), 2)]
        total = sum(len(line) for line in lines)
        used = 0
        cue_start = start
        for group in groups:
            used += sum(len(line) for line in group)
            cue_end = start + duration * used / total
            if timestamp(cue_start) == timestamp(cue_end):
                raise ValueError("Cue duration must be at least one millisecond")
            blocks.append(f"{len(blocks) + 1}\n{timestamp(cue_start)} --> {timestamp(cue_end)}\n" + "\n".join(group))
            cue_start = cue_end
        previous_end = start + duration
    return "\n\n".join(blocks) + ("\n\n" if blocks else "")


def probe_duration(path: Path) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    duration = float(result.stdout.strip())
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Invalid media duration: {path}")
    return duration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path("/workspace/work/vo"))
    args = parser.parse_args()
    work = args.work_dir
    cctv = work / "v2cctv"
    audio_dir = cctv if cctv.is_dir() else work
    segment_file = cctv / "segs.json" if (cctv / "segs.json").is_file() else work / "segs.json"
    source = json.loads(segment_file.read_text(encoding="utf-8"))
    video_duration = probe_duration(work / "demo_voiced_v5_cctv.mp4")
    segments = []
    for index, (start, _window, text) in enumerate(source):
        duration = probe_duration(audio_dir / f"s{index:02d}.mp3")
        next_start = source[index + 1][0] if index + 1 < len(source) else video_duration
        window = next_start - start - 0.3
        tempo = max(1.0, min(1.3, duration / window)) if cctv.is_dir() and window > 0 else 1.0
        tempo = float(f"{tempo:.3f}")
        playback = min(duration / tempo, video_duration - start)
        segments.append((start, playback, text))
        print(f"s{index:02d}: mp3={duration:.6f}s tempo={tempo:.3f} start={start:.3f} end={start + playback:.3f}")
    output = work / "demo_v5.srt"
    output.write_text(generate_srt(segments), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
