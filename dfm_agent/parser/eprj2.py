"""Parser for PCB records stored in EasyEDA Pro .eprj2 SQLite projects."""
import json
import sqlite3
from pathlib import Path
from dfm_agent.models import Board, Pad, Text, Track, Via

SCALE_MM = 0.0254

def parse(path: str | Path) -> Board:
    board = Board()
    with sqlite3.connect(str(path)) as db:
        rows = db.execute("SELECT dataStr FROM documents WHERE docType = 3").fetchall()
    if not rows:
        raise ValueError("project has no PCB document (documents.docType=3)")
    component = None
    for (data,) in rows:
        for line in data.splitlines():
            try: r = json.loads(line)
            except (TypeError, json.JSONDecodeError): continue
            if not isinstance(r, list) or not r: continue
            k = r[0]
            try:
                if k == "COMPONENT": component = str(r[1])
                elif k == "LAYER": board.layers.append(str(r[3] if len(r)>3 else r[2]))
                elif k == "LINE" and len(r)>=11:
                    board.tracks.append(Track(float(r[9])*SCALE_MM,int(r[4]),str(r[3] or ""),[(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM)]))
                elif k == "ARC" and len(r)>=11:
                    board.arcs.append(dict(net=str(r[3] or ""),layer=int(r[4]),start=(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),end=(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM),angle=float(r[9]),width=float(r[10])*SCALE_MM))
                    # Approximate the arc as its chord for existing geometry checks.
                    a=board.arcs[-1]; board.tracks.append(Track(a['width'],a['layer'],a['net'],[a['start'],a['end']]))
                elif k == "VIA" and len(r)>=10:
                    board.vias.append(Via(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM,str(r[3] or ""),(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM)))
                elif k == "PAD" and len(r)>=11:
                    shape=r[9]; hole=r[8]
                    dims=shape[1:] if isinstance(shape,list) else []
                    board.pads.append(Pad(str(r[3] or ""),int(r[4]),(float(r[6])*SCALE_MM,float(r[7])*SCALE_MM),str(shape[0]) if isinstance(shape,list) and shape else None,float(dims[0])*SCALE_MM if dims else None,float(dims[1])*SCALE_MM if len(dims)>1 else None,float(hole[1])*SCALE_MM if isinstance(hole,list) and len(hole)>1 else None,component))
                elif k == "STRING" and len(r)>=12:
                    board.texts.append(Text(int(r[3]),(float(r[4])*SCALE_MM,float(r[5])*SCALE_MM),str(r[6]),float(r[9])*SCALE_MM,float(r[10])*SCALE_MM))
                elif k == "POUR" and len(r)>=12:
                    board.pours.append(dict(net=str(r[5] or ""),layer=int(r[6]),path=r[10]))
                elif k == "POLY" and len(r)>=7 and int(r[4])==11:
                    path_data=r[6]; pts=[]
                    if isinstance(path_data,list):
                        for i in range(1,len(path_data)-1,2):
                            if isinstance(path_data[i],(int,float)) and isinstance(path_data[i+1],(int,float)): pts.append((float(path_data[i])*SCALE_MM,float(path_data[i+1])*SCALE_MM))
                    if pts: board.board_outline.append(pts)
            except (ValueError,TypeError,IndexError): continue
    return board
