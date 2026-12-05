"""Measure the real folder-project pipeline; run with python -m benchmarks.perf_eprj3."""

from __future__ import annotations

import argparse
import contextlib
import gc
import hashlib
import io
import json
import math
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from dfm_agent.cli import main as cli_main
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check

STAGES = ("parse", "check", "fix_apply_copy", "recheck_copy")


def make_project(root: Path, size: int) -> Path:
    """Reuse the framing/geometry logic of tests.test_parser_eprj3's fixture.

    Native coordinates are mil. Each grid cell has one track ending at a via;
    only cell zero has a narrow track and an undersized via annular ring.
    """
    if size < 2 or size % 2:
        raise ValueError("size must be an even number >= 2 (tracks + vias)")
    (root / "pcb").mkdir(parents=True)
    uid = "0123456789abcdef"
    (root / "synthetic.eprj3").write_text(
        json.dumps({"format": "folder", "profile": {"pcbs": {uid: {"uuid": uid, "title": "Synthetic"}}}}),
        encoding="utf-8",
    )
    count = size // 2
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    ticket = 0
    with (root / "pcb" / "synthetic.epcb2").open("w", encoding="utf-8") as stream:

        def record(kind, ident, body):
            nonlocal ticket
            ticket += 1
            head = {"type": kind, "ticket": ticket, "id": ident}
            stream.write(json.dumps(head, separators=(",", ":")) + "||")
            stream.write(json.dumps(body, separators=(",", ":")) + "|\n")

        record("DOCHEAD", "doc", {"docType": "PCB", "uuid": uid, "version": "1", "editVersion": "2.3.0"})
        record("META", "META", {"title": "Synthetic"})
        for layer, kind in ((1, "TOP"), (2, "BOTTOM")):
            record("LAYER", f'["LAYER",{layer}]', {"layerId": layer, "layerType": kind, "use": True})
        for net in ("N1", "N2"):
            record("NET", json.dumps(["NET", net]), {"netType": None})
        record(
            "POLY",
            "outline",
            {
                "layerId": 11,
                "width": 10,
                "polyType": "BOARD_OUTLINE",
                "path": ["R", 0, (rows + 1) * 150, (cols + 1) * 150, (rows + 1) * 150, 0, 0],
            },
        )
        for index in range(count):
            x, y = (index % cols + 1) * 150, (index // cols + 1) * 150
            shared = {"partitionId": "", "groupId": 0, "netName": f"N{index % 2 + 1}", "locked": False, "zIndex": -1}
            record(
                "LINE",
                f"track-{index}",
                {
                    **shared,
                    "layerId": 1,
                    "startX": x,
                    "startY": y,
                    "endX": x + 50,
                    "endY": y,
                    "width": 2 if index == 0 else 10,
                },
            )
            record(
                "VIA",
                f"via-{index}",
                {
                    **shared,
                    "centerX": x + 50,
                    "centerY": y,
                    "holeDiameter": 12,
                    "viaDiameter": 13 if index == 0 else 24,
                    "viaType": "NORMAL",
                    "ruleName": "viaSize",
                    "topSolderExpansion": None,
                    "bottomSolderExpansion": None,
                    "unusedInnerLayers": [],
                },
            )
    (root / "opaque.bin").write_bytes(b"keep\x00exactly\r\n")
    return root


def measure(operation):
    """Wall time and independent stage-process lifetime peak RSS (including setup)."""
    gc.collect()
    started = perf_counter()
    value = operation()
    seconds = perf_counter() - started
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB, macOS reports bytes.
    peak_mib = peak / (1024**2 if sys.platform == "darwin" else 1024)
    return value, {"seconds": seconds, "peak_mib": peak_mib}


def hashes(root):
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file()
    }


def fix_copy(source, output):
    argv = sys.argv[:]
    captured = io.StringIO()
    try:
        sys.argv[:] = ["dfm-agent", "fix", str(source), "--apply", "-o", str(output)]
        with contextlib.redirect_stdout(captured):
            cli_main()
    finally:
        sys.argv[:] = argv
    return json.loads(captured.getvalue())


def phase_worker(stage, source, output):
    if stage == "parse":
        value, metrics = measure(lambda: parse_all(source))
        payload = {"boards": len(value), "tracks": len(value[0].tracks), "vias": len(value[0].vias)}
    elif stage == "check":
        board = parse_all(source)[0]  # Input preparation excluded from wall time, included in RSS.
        payload, metrics = measure(lambda: check(board))
    elif stage == "fix_apply_copy":
        payload, metrics = measure(lambda: fix_copy(source, output))
    else:

        def recheck():
            boards = parse_all(output)
            board = boards[0]
            return {"boards": len(boards), "tracks": len(board.tracks), "vias": len(board.vias), "report": check(board)}

        payload, metrics = measure(recheck)
    return {"metrics": metrics, "payload": payload}


def worker(size):
    with tempfile.TemporaryDirectory(prefix="dfm-perf-eprj3-") as directory:
        root = Path(directory)
        source = make_project(root / "source.eprj3", size)
        original = hashes(source)
        output = root / "repaired.eprj3"
        phases = {}
        values = {}
        for stage in STAGES:
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "benchmarks.perf_eprj3",
                    "--phase",
                    stage,
                    "--source",
                    str(source),
                    "--copy",
                    str(output),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            result = json.loads(completed.stdout)
            phases[stage] = result["metrics"]
            values[stage] = result["payload"]
        expected_counts = {"boards": 1, "tracks": size // 2, "vias": size // 2}
        if values["parse"] != expected_counts:
            raise RuntimeError("generated project object counts do not match")
        report = values["check"]
        expected = {("min_track_width", "track:0"), ("min_via_annular_ring", "via:0")}
        if {(v["rule_id"], v["object"]) for v in report["violations"]} != expected:
            raise RuntimeError(f"unexpected initial findings: {len(report['violations'])}")
        fixed = values["fix_apply_copy"]
        applied = sum(a["status"] == "applied" for a in fixed["verification"]["actions"])
        after = values["recheck_copy"]
        if {k: after[k] for k in expected_counts} != expected_counts:
            raise RuntimeError("copy lost objects")
        if applied != 2 or after["report"]["violations"] or hashes(source) != original:
            raise RuntimeError("repair/copy/source integrity validation failed")
        if (output / "opaque.bin").read_bytes() != (source / "opaque.bin").read_bytes():
            raise RuntimeError("opaque file was not preserved")
        return {
            "stages": phases,
            "applied": applied,
            "violations_before": len(report["violations"]),
            "violations_after": len(after["report"]["violations"]),
            "source_unchanged": True,
            "source_bytes": sum(p.stat().st_size for p in source.rglob("*") if p.is_file()),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[1000, 5000, 10000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, help="JSON raw samples and medians; defaults to stdout")
    parser.add_argument("--worker", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--phase", choices=STAGES, help=argparse.SUPPRESS)
    parser.add_argument("--source", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--copy", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.phase is not None:
        print(json.dumps(phase_worker(args.phase, args.source, args.copy)))
        return
    if args.worker is not None:
        print(json.dumps(worker(args.worker)))
        return
    if args.repeats < 1 or any(size < 2 or size % 2 for size in args.sizes):
        parser.error("repeats must be positive; sizes must be even and >= 2")
    result = {
        "machine": {
            "utc": datetime.now(timezone.utc).isoformat(),
            "platform": platform.platform(),
            "python": sys.version,
            "nproc": subprocess.check_output(["nproc"], text=True).strip(),
            "os_cpu_count": os.cpu_count(),
        },
        "method": {
            "repeats": args.repeats,
            "warmup": 0,
            "objects": "50% tracks + 50% vias",
            "clock": "perf_counter",
            "memory": "resource independent stage-process lifetime peak RSS including imports/setup, MiB",
            "isolation": "fresh subprocess per stage per repeat; generation/imports outside wall timing",
            "fix": "real CLI main: fix SOURCE --apply -o COPY; includes reparsing and writer verification",
            "recheck": "parse copy + full check",
        },
        "results": [],
    }
    for size in args.sizes:
        samples = []
        for repeat in range(args.repeats):
            completed = subprocess.run(
                [sys.executable, "-m", "benchmarks.perf_eprj3", "--worker", str(size)],
                check=True,
                capture_output=True,
                text=True,
            )
            samples.append(json.loads(completed.stdout))
            print(f"{size}: {repeat + 1}/{args.repeats} complete", file=sys.stderr, flush=True)
        medians = {
            stage: {
                metric: statistics.median(s["stages"][stage][metric] for s in samples)
                for metric in ("seconds", "peak_mib")
            }
            for stage in STAGES
        }
        result["results"].append(
            {"size": size, "tracks": size // 2, "vias": size // 2, "medians": medians, "samples": samples}
        )
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        print(exc.stderr, file=sys.stderr)
        raise
