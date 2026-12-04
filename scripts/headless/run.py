#!/usr/bin/env python3
"""Run under xvfb-run -a dbus-run-session -- python scripts/headless/run.py.

Only closes sessions returned by this runner's own open command. JSON envelopes,
stderr, expectations and input hashes are retained next to this script.
"""

import hashlib
import json
import sqlite3
import subprocess
import zipfile
from pathlib import Path

from dfm_agent.parser import parse
from dfm_agent.parser.eprj2 import records
from dfm_agent.parser.epru import _doc_records

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "evidence"
CLI = "/workspace/work/eda/client/lceda-pro/lceda-pro"
OUT.mkdir(exist_ok=True)


def command(name, args, timeout=35):
    try:
        p = subprocess.run([CLI, *args], capture_output=True, text=True, timeout=timeout)
        raw, err, code = p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as exc:
        raw = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else exc.stdout or ""
        err, code = "subprocess timeout", 124
    (OUT / (name + ".stdout")).write_text(raw)
    (OUT / (name + ".stderr")).write_text(err)
    try:
        envelope = json.loads(raw)
    except ValueError:
        envelope = {"ok": False, "raw": raw}
    print(json.dumps({"step": name, "exit": code, "result": envelope}, ensure_ascii=False), flush=True)
    return envelope


def verify(path, expected):
    label = path.stem

    def digest():
        return hashlib.sha256(path.read_bytes()).hexdigest()

    before = digest()
    (OUT / (label + "-expected.json")).write_text(json.dumps(expected, ensure_ascii=False, indent=2))
    opened = command(label + "-open", ["open", "--headless", "true", "--path", str(path)], 50)
    sid = opened.get("value", {}).get("sessionId") if opened.get("ok") else None
    try:
        if sid:
            command(label + "-doctor", ["doctor"])
            command(label + "-mode", ["mode", "query"])
            command(
                label + "-verify",
                [
                    "invoke",
                    "--session",
                    str(sid),
                    "--code-file",
                    str(ROOT / "verify_open.js"),
                    "--args",
                    json.dumps(expected),
                    "--timeout",
                    "140000",
                ],
                150,
            )
    finally:
        if sid:
            command(label + "-close", ["session", "close", "--session", str(sid), "--destroy"])
        (OUT / (label + "-hash.json")).write_text(
            json.dumps(
                {"path": str(path), "sha256_before": before, "sha256_after": digest(), "unchanged": before == digest()},
                indent=2,
            )
        )


if __name__ == "__main__":
    projects = Path.home() / "LCEDA-Pro/projects"
    p = projects / "wb_test.eprj2"
    board = parse(p)
    with sqlite3.connect(f"file:{p}?mode=ro", uri=True) as db:
        uuid, data = db.execute("SELECT uuid, dataStr FROM documents WHERE docType=3").fetchone()
    rows = list(records(data))
    expected = {
        "pcbUuid": uuid,
        "parserTrackCount": len(board.tracks),
        "lineCount": sum(r[0] == "LINE" for r in rows),
        "viaCount": len(board.vias),
        "objects": [
            {"kind": "line", "id": "thin", "mm": board.tracks[0].width},
            {"kind": "via", "id": "small-ring", "mm": board.vias[0].diameter},
        ],
    }
    verify(p, expected)
    p = projects / "wb_v3.epro2"
    board = parse(p)
    # V3 field sample has no applied actions. No claim of modified dimensions.
    with zipfile.ZipFile(p) as archive:
        log = next(n for n in archive.namelist() if n.endswith(".epru"))
        docs = _doc_records(archive.read(log).decode("utf-8-sig"), str(p))
    pcb = next(d for d in docs if d["head"].get("docType") == "PCB")
    verify(
        p,
        {
            "pcbUuid": pcb["head"]["uuid"],
            "parserTrackCount": len(board.tracks),
            "lineCount": sum(h["type"] == "LINE" for h, v in pcb["records"]),
            "viaCount": len(board.vias),
            "objects": [],
            "note": "No automatically applied LINE/VIA actions in field sample",
        },
    )
