"""Best-effort reader for folder-based EasyEDA Pro .eprj3 projects.

The format is a directory tree, not a SQLite database. PCB record decoding
shares the JSON-line record decoder used by eprj2; unknown layouts fail clearly.
"""
import json
from pathlib import Path
from dfm_agent.models import Board, Track, Via, Pad, Text
from dfm_agent.parser.eprj2 import SCALE_MM

def parse(path):
    root = Path(path)
    if root.is_file():
        raise ValueError(".eprj3 must be a project directory")
    board = Board()
    # eprj3 stores project documents as JSON files under its project tree.
    # Only consume files that contain PCB-style line records; avoid guessing
    # at binary assets and unrelated project metadata.
    candidates = []
    for f in root.rglob("*.json"):
        try:
            raw = f.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if '"LINE"' in raw or '["LINE"' in raw or '"DOCTYPE PCB' in raw:
            candidates.append(raw)
    if not candidates:
        raise ValueError("no readable PCB JSON records found in .eprj3 project directory")
    for raw in candidates:
        for line in raw.splitlines():
            try: rec = json.loads(line)
            except (TypeError, json.JSONDecodeError): continue
            if not isinstance(rec, list) or not rec: continue
            try:
                if rec[0] == "LINE" and len(rec) >= 11:
                    _, _, _, net, layer, x1, y1, x2, y2, width, *_ = rec
                    board.tracks.append(Track(float(width)*SCALE_MM, int(layer), str(net or ""), [(float(x1)*SCALE_MM,float(y1)*SCALE_MM),(float(x2)*SCALE_MM,float(y2)*SCALE_MM)]))
                elif rec[0] == "LAYER": board.layers.append(str(rec[3] if len(rec)>3 else rec[2]))
                elif rec[0] == "PAD" and len(rec)>=9: board.pads.append(Pad(str(rec[3]),int(rec[4]),(float(rec[6])*SCALE_MM,float(rec[7])*SCALE_MM)))
                elif rec[0] == "STRING" and len(rec)>=8: board.texts.append(Text(int(rec[3]),(float(rec[4])*SCALE_MM,float(rec[5])*SCALE_MM),str(rec[6])))
                elif rec[0] == "VIA":
                    nums=[float(x) for x in rec if isinstance(x,(int,float))]
                    if len(nums)>=4: board.vias.append(Via(nums[-1]*SCALE_MM,nums[-2]*SCALE_MM,"",(nums[-4]*SCALE_MM,nums[-3]*SCALE_MM)))
            except (ValueError,TypeError,IndexError): continue
    if not (board.tracks or board.vias or board.pads or board.texts):
        raise ValueError(".eprj3 PCB document layout is not recognized")
    return board
