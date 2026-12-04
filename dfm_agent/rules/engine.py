import json
import math
from pathlib import Path


def _point_segment(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    if dx == dy == 0: return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.dist(p, (a[0]+t*dx, a[1]+t*dy))


def _segment_distance(a,b,c,d):
    def orient(p,q,r): return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
    def on_segment(p,q,r):
        return (min(p[0],r[0])-1e-12 <= q[0] <= max(p[0],r[0])+1e-12 and
                min(p[1],r[1])-1e-12 <= q[1] <= max(p[1],r[1])+1e-12)
    o1,o2,o3,o4=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
    if ((o1*o2<0 and o3*o4<0) or
        (abs(o1)<=1e-12 and on_segment(a,c,b)) or
        (abs(o2)<=1e-12 and on_segment(a,d,b)) or
        (abs(o3)<=1e-12 and on_segment(c,a,d)) or
        (abs(o4)<=1e-12 and on_segment(c,b,d))): return 0.0
    return min(_point_segment(a,c,d),_point_segment(b,c,d),_point_segment(c,a,b),_point_segment(d,a,b))


def check(board, rules_path=None, layers=2, copper="1oz"):
    path = Path(rules_path) if rules_path else Path(__file__).with_name("jlc_default.json")
    config=json.loads(path.read_text(encoding="utf-8")); violations=[]
    rules={r["kind"]:r for r in config["rules"] if layers in r["layers"] and (r["copper"] in ("any",copper))}
    def add(rule,obj,measured,location):
        if measured < rule["threshold_mm"]:
            violations.append({"rule_id":rule["id"],"severity":rule["severity"],"object":obj,"measured_mm":round(measured,6),"threshold_mm":rule["threshold_mm"],"location":location,"source":rule["source_url"]})
    for i,t in enumerate(board.tracks):
        if "track_width" in rules: add(rules["track_width"],f"track:{i}",t.width,t.points[0] if t.points else None)
        for poly in board.board_outline:
            for p,q in zip(poly,poly[1:]):
                dist=min((_segment_distance(a,b,p,q) for a,b in zip(t.points,t.points[1:])),default=float("inf"))-t.width/2
                if "edge_clearance" in rules and dist < 0:
                    violations.append({"rule_id":"outside_board","severity":"error","object":f"track:{i}","measured_mm":round(dist,6),"threshold_mm":0,"location":t.points[0] if t.points else None,"source":"board_outline"})
                elif "edge_clearance" in rules: add(rules["edge_clearance"],f"track:{i}",dist,t.points[0] if t.points else None)
    if "clearance" in rules:
        for i,a in enumerate(board.tracks):
            for j,b in enumerate(board.tracks[i+1:],i+1):
                shared_endpoint = any(math.dist(p, q) <= 1e-6 for p in a.points for q in b.points)
                unknown_net_at_junction = shared_endpoint and (not a.net or not b.net)
                if a.layer==b.layer and a.net!=b.net and not unknown_net_at_junction:
                    d=min((_segment_distance(p,q,r,s) for p,q in zip(a.points,a.points[1:]) for r,s in zip(b.points,b.points[1:])),default=float("inf"))-(a.width+b.width)/2
                    add(rules["clearance"],f"track:{i}/track:{j}",d,a.points[0] if a.points else None)
    for i,v in enumerate(board.vias):
        if "via_hole" in rules: add(rules["via_hole"],f"via:{i}",v.hole,v.xy)
        if "via_ring" in rules: add(rules["via_ring"],f"via:{i}",(v.diameter-v.hole)/2,v.xy)
    for i,t in enumerate(board.texts):
        if t.width is not None and "silk_width" in rules: add(rules["silk_width"],f"text:{i}",t.width,t.xy)
        if t.height is not None and "silk_height" in rules: add(rules["silk_height"],f"text:{i}",t.height,t.xy)
    return {"units":"mm","layers":layers,"copper":copper,"violations":violations}
