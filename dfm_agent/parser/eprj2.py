"""Read PCB records from an EasyEDA Pro SQLite .eprj2 project."""
import json
import sqlite3
from pathlib import Path

from dfm_agent.models import Board, Pad, Text, Track, Via

# PCB data coordinates in the official format are mil (not the CANVAS display unit).
# Source: https://prodocs.lceda.cn/cn/format/pcb/common/ (PCB data unit is mil;
# CANVAS `unit` is display-only) and https://prodocs.lceda.cn/cn/api/guide/cli.html.
SCALE_MM = 0.0254


def parse(path: str | Path) -> Board:
    board = Board()
    with sqlite3.connect(str(path)) as db:
        rows = db.execute("SELECT dataStr FROM documents WHERE docType = 3").fetchall()
    if not rows:
        raise ValueError("project has no PCB document (documents.docType=3)")
    for (data,) in rows:
        for line in data.splitlines():
            try:
                record = json.loads(line)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(record, list) or not record:
                continue
            kind = record[0]
            try:
                if kind == "LAYER":
                    board.layers.append(str(record[3] if len(record) > 3 else record[2]))
                elif kind == "LINE" and len(record) >= 11:
                    _, _, _, net, layer, x1, y1, x2, y2, width, *_ = record
                    board.tracks.append(Track(float(width)*SCALE_MM, int(layer), "" if net is None else str(net),
                                              [(float(x1)*SCALE_MM,float(y1)*SCALE_MM),(float(x2)*SCALE_MM,float(y2)*SCALE_MM)]))
                elif kind == "VIA":
                    # VIA fields: id, ..., net, ..., x, y, diameter, hole (per PCB schema)
                    nums = [float(x) for x in record if isinstance(x, (int,float))]
                    if len(nums) >= 4:
                        board.vias.append(Via(nums[-1]*SCALE_MM, nums[-2]*SCALE_MM, "", (nums[-4]*SCALE_MM, nums[-3]*SCALE_MM)))
                elif kind == "PAD" and len(record) >= 9:
                    board.pads.append(Pad(str(record[3]), int(record[4]), (float(record[6])*SCALE_MM,float(record[7])*SCALE_MM)))
                elif kind == "STRING" and len(record) >= 8:
                    board.texts.append(Text(int(record[3]), (float(record[4])*SCALE_MM,float(record[5])*SCALE_MM), str(record[6])))
                elif kind == "POLY" and len(record) >= 7 and int(record[4]) == 11:
                    path_data = record[6]
                    pts=[]
                    for i in range(0,len(path_data)-1,2):
                        if isinstance(path_data[i],(int,float)) and isinstance(path_data[i+1],(int,float)):
                            pts.append((float(path_data[i])*SCALE_MM,float(path_data[i+1])*SCALE_MM))
                    if pts: board.board_outline.append(pts)
            except (ValueError, TypeError, IndexError):
                continue
    return board
