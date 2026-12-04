"""Read PCB documents and their local footprint libraries from EPRJ2 SQLite."""
import json
import math
import sqlite3
from pathlib import Path
from dfm_agent.models import Board, Pad, Text, Track, Via

SCALE_MM = 0.0254


def records(data):
    for line in data.splitlines():
        try:
            r = json.loads(line)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(r, list) and r:
            yield r


def arc_points(start, end, angle):
    """Flatten a signed circular sweep, with steps no larger than one degree."""
    theta = math.radians(angle)
    if not 0 < abs(angle) < 360 or math.dist(start, end) < 1e-12:
        return [start, end]
    dx, dy = end[0]-start[0], end[1]-start[1]
    cx = (start[0]+end[0])/2 - dy/(2*math.tan(theta/2))
    cy = (start[1]+end[1])/2 + dx/(2*math.tan(theta/2))
    n = max(2, math.ceil(abs(angle)))
    a = math.atan2(start[1]-cy, start[0]-cx)
    rad = math.dist(start, (cx, cy))
    return [start] + [(cx+rad*math.cos(a+theta*i/n), cy+rad*math.sin(a+theta*i/n)) for i in range(1,n)] + [end]


def path_points(path):
    """Native mil path: R/CIRCLE or x,y,L,x,y,...,ARC,sweep,x,y."""
    if not isinstance(path, list) or not path:
        return []
    if isinstance(path[0], list):
        return [ring for p in path for ring in path_points(p)]
    if path[0] == 'R':
        x,y,w,h = map(float,path[1:5])
        angle = math.radians(float(path[5])) if len(path)>5 else 0
        # Rectangle height extends downwards in the native Cartesian canvas.
        radius = min(abs(w)/2,abs(h)/2,float(path[7])) if len(path)>7 else 0
        if radius>0 and w>0 and h>0:
            pts=[]
            for cx,cy,a in [(w-radius,-radius,90),(w-radius,-h+radius,0),(radius,-h+radius,-90),(radius,-radius,-180)]:
                pts.extend((cx+radius*math.cos(math.radians(a-i)),cy+radius*math.sin(math.radians(a-i))) for i in range(91))
            pts.append(pts[0])
        else:
            pts = [(0,0),(w,0),(w,-h),(0,-h),(0,0)]
        if len(path)>6 and path[6]: pts.reverse()
        pts = [(x+a*math.cos(angle)-b*math.sin(angle),y+a*math.sin(angle)+b*math.cos(angle)) for a,b in pts]
    elif path[0] == 'CIRCLE':
        x,y,r = map(float,path[1:4])
        pts = [(x+r*math.cos(math.tau*i/360),y+r*math.sin(math.tau*i/360)) for i in range(361)]
        pts[-1] = pts[0]
    else:
        pts = [(float(path[0]),float(path[1]))]
        i = 2
        while i < len(path):
            token = path[i]
            if token == 'L':
                i += 1
            elif token in ('ARC','CARC'):
                end = (float(path[i+2]),float(path[i+3]))
                pts.extend(arc_points(pts[-1],end,float(path[i+1]))[1:])
                i += 4
            elif isinstance(token, (int,float)):
                pts.append((float(token),float(path[i+1])))
                i += 2
            else:
                raise ValueError(f'unsupported path command: {token}')
    return [[(x*SCALE_MM,y*SCALE_MM) for x,y in pts]]


def _transform(x, y, component):
    if component is None:
        return x,y
    # Bottom-side footprints are mirrored in local Y before rotation.
    if int(component[3]) == 2:
        y = -y
    a = math.radians(float(component[6]))
    return (float(component[4])+x*math.cos(a)-y*math.sin(a),
            float(component[5])+x*math.sin(a)+y*math.cos(a))


def _pad(r, component=None, net=None):
    shape, hole = r[10], r[9]
    x,y = _transform(float(r[6]),float(r[7]),component)
    if shape[0] == 'POLY':
        w,h = None,None
    elif shape[0] == 'NGON':
        w=h=float(shape[1])*SCALE_MM
    else:
        w,h=float(shape[1])*SCALE_MM,float(shape[2])*SCALE_MM
    # Board's Pad has no angle field: preserve shape dimensions, rotating the
    # axes for quarter turns; arbitrary rotations remain an explicit limitation.
    angle = float(r[8]) + (float(component[6]) if component else 0)
    if w is not None and abs(angle % 180-90)<1e-6:
        w,h = h,w
    layer = int(r[4])
    if component is not None and int(component[3]) == 2 and layer in (1,2):
        layer = 3-layer
    return Pad(str(r[3] or '') if net is None else net,layer,(x*SCALE_MM,y*SCALE_MM),str(shape[0]),w,h,
               min(float(hole[1]),float(hole[2]))*SCALE_MM if hole else None,
               str(component[1]) if component else None)


def parse(path: str | Path) -> Board:
    board = Board()
    with sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro', uri=True) as db:
        columns = {r[1] for r in db.execute('PRAGMA table_info(documents)')}
        id_column = 'uuid' if 'uuid' in columns else 'NULL'
        rows = db.execute(f'SELECT {id_column},dataStr FROM documents WHERE docType = 3').fetchall()
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        footprints = {str(uid):list(records(data)) for uid,data in db.execute('SELECT uuid,dataStr FROM components WHERE docType=4')} if 'components' in tables else {}
        device_footprints = {str(uid):str(value) for uid,value in db.execute("SELECT device_uuid,value FROM attributes WHERE key='Footprint'")} if 'attributes' in tables else {}
        copper_cache = db.execute('SELECT path,dataStr FROM coppers').fetchall() if 'coppers' in tables else []
    if not rows:
        raise ValueError('project has no PCB document (documents.docType=3)')
    for docid,data in rows:
        rs = list(records(data))
        pours = {}
        components = {str(r[1]):r for r in rs if r[0]=='COMPONENT'}
        attrs = {(str(r[3]),r[7]):r[8] for r in rs if r[0]=='ATTR' and len(r)>8}
        nets = {(str(r[1]),str(r[2])):str(r[3] or '') for r in rs if r[0]=='PAD_NET'}
        for r in rs:
            k = r[0]
            try:
                if k == 'LAYER': board.layers.append(str(r[3]))
                elif k == 'LINE':
                    if int(r[4]) == 11:
                        board.board_outline.append([(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM)])
                    else:
                        board.tracks.append(Track(float(r[9])*SCALE_MM,int(r[4]),str(r[3] or ''),[(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM)]))
                elif k == 'ARC':
                    a=dict(net=str(r[3] or ''),layer=int(r[4]),start=(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),end=(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM),angle=float(r[9]),width=float(r[10])*SCALE_MM)
                    board.arcs.append(a)
                    pts=arc_points(a['start'],a['end'],a['angle'])
                    if a['layer']==11: board.board_outline.append(pts)
                    else: board.tracks.append(Track(a['width'],a['layer'],a['net'],pts))
                elif k == 'VIA':
                    board.vias.append(Via(float(r[7])*SCALE_MM,float(r[8])*SCALE_MM,str(r[3] or ''),(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM)))
                elif k == 'PAD': board.pads.append(_pad(r))
                elif k == 'STRING' and int(r[3]) in (3,4):
                    board.texts.append(Text(int(r[3]),(float(r[4])*SCALE_MM,float(r[5])*SCALE_MM),str(r[6]),float(r[9])*SCALE_MM,float(r[8])*SCALE_MM))
                elif k == 'ATTR' and int(r[4]) in (3,4) and (r[9] or r[10]):
                    text = (str(r[7])+': ' if r[9] else '') + (str(r[8]) if r[10] else '')
                    board.texts.append(Text(int(r[4]),(float(r[5])*SCALE_MM,float(r[6])*SCALE_MM),text,float(r[13])*SCALE_MM,float(r[12])*SCALE_MM))
                elif k == 'POUR':
                    pour=dict(net=str(r[3] or ''),layer=int(r[4]),points=path_points(r[8]),filled=False)
                    pours[str(r[1])]=pour
                    board.pours.append(pour)
                elif k == 'POLY' and int(r[4])==11:
                    board.board_outline.extend(path_points(r[6]))
            except (ValueError,TypeError,IndexError):
                continue
        # Legacy POURED caches use 10 mil coordinates (unlike PCB's mil).
        # Restrict the cache to this PCB and its existing parent POUR records.
        for cache_path,cache_data in copper_cache:
            if not cache_path.startswith(str(docid)+'_'): continue
            for r in records(cache_data):
                if r[0] != 'POURED' or len(r)<6 or str(r[2]) not in pours: continue
                try:
                    polygons=path_points(r[5])
                    pours[str(r[2])].setdefault('fill_points',[]).append(
                        [[(10*x,10*y) for x,y in ring] for ring in polygons])
                except (ValueError,TypeError,IndexError): continue
        for cid, component in components.items():
            fp = attrs.get((cid,'Footprint')) or device_footprints.get(str(attrs.get((cid,'Device'),'')))
            for r in footprints.get(str(fp),[]):
                try:
                    if r[0]=='PAD': board.pads.append(_pad(r,component,nets.get((cid,str(r[5])),'')))
                except (ValueError,TypeError,IndexError):
                    continue
    return board
