"""Check explicit REGION prohibitions against normalized PCB geometry."""

from copy import deepcopy

SOURCE = "https://prodocs.lceda.cn/cn/format/pcb/shape/#region-区域"


def violations(board, rule):
    from dfm_agent.rules.engine import (
        _boxes_near,
        _BoxIndex,
        _fill_geometry_cache,
        _polygon_box,
        _prepared_copper,
        _segment_polygon_distance,
    )

    info = getattr(board, "parser_info", {})
    regions = [r for r in info.get("regions", []) if r.get("region_type", "PROHIBIT") == "PROHIBIT"]
    if not regions:
        return []
    objects = list(info.get("keepout_objects", []))
    if not objects:
        for i, t in enumerate(board.tracks):
            objects.append(
                dict(
                    id=getattr(t, "source_id", f"track:{i}"),
                    kind="TRACK",
                    layer=t.layer,
                    points=t.points,
                    radius=t.width / 2,
                )
            )
        for i, v in enumerate(board.vias):
            objects.append(
                dict(
                    id=getattr(v, "source_id", f"via:{i}"),
                    kind="VIA",
                    layer=v.layer or 12,
                    points=[v.xy],
                    radius=v.diameter / 2,
                )
            )
    for i, poly in enumerate(board.copper_polygons):
        objects.append(
            dict(
                id=poly.source_id or f"{poly.kind}:{i}",
                kind="TRACK" if poly.kind == "teardrop" else "FILL",
                layer=poly.layer,
                rings=poly.rings,
            )
        )
    # A POUR boundary describes intent, not deposited copper. Only cached fill
    # geometry proves that a copper prohibition has been violated.
    for i, pour in enumerate(board.pours):
        fills = pour.get("fill_points", [])
        if not fills and pour.get("filled", True):
            fills = [pour.get("points", [])]
        for rings in fills:
            objects.append(dict(id=pour.get("id", f"pour:{i}"), kind="COPPER", layer=pour["layer"], rings=rings))
    # Polygon/region rings are immutable within the existing repair transaction.
    # Snapshot the remaining inputs: fallback track/via envelopes can change
    # during repairs even though parser-backed keepout objects usually do not.
    cache = _fill_geometry_cache.get()
    cache_key = None
    if cache is not None:
        cache_key = (
            'keepout', rule['id'], rule['severity'], rule['source_url'],
            tuple((r['id'], id(r['rings']), r['layer'], tuple(r['prohibit_types'])) for r in regions),
            tuple((o['id'], o['kind'], o['layer'], id(o['rings']) if 'rings' in o else None,
                   tuple(map(tuple, o.get('points', []))), o.get('radius', 0)) for o in objects),
        )
        if cache_key in cache:
            return deepcopy(cache[cache_key][2])
    # Normalize each object once per check, rather than once per region.
    geometry = []
    boxes = []
    prepared = []
    for obj in objects:
        copper = _prepared_copper(obj['rings']) if 'rings' in obj else None
        obj_rings = copper.rings if copper is not None else []
        prepared.append(copper)
        points = obj.get("points", [])
        radius = obj.get("radius", 0)
        obj_box = copper.box if obj_rings else _polygon_box([points])
        geometry.append((obj_rings, points, radius, obj_box))
        boxes.append(
            (obj_box[0] - radius, obj_box[1] - radius, obj_box[2] + radius, obj_box[3] + radius) if obj_box else None
        )
    index = _BoxIndex(boxes)
    findings, seen = [], set()
    for region in regions:
        region_copper = _prepared_copper(region["rings"])
        rings = region_copper.rings
        box = region_copper.box
        if not box:
            continue
        for oi in index.query(box):
            obj = objects[oi]
            kind, layer = obj["kind"], obj["layer"]
            kinds = {kind}
            if kind == "COPPER" and 15 <= layer <= 46:
                kinds.add("INNER")
            if not kinds.intersection(region["prohibit_types"]):
                continue
            if region["layer"] != 12 and layer != 12 and region["layer"] != layer:
                continue
            # Non-copper artwork is never a routed trace.
            if kind == "TRACK" and layer not in {1, 2, 12, *range(15, 47)}:
                continue
            obj_rings, points, radius, obj_box = geometry[oi]
            if not obj_box or not _boxes_near(box, obj_box, radius):
                continue
            if obj_rings:
                # Prepared polygons are shared only for the existing repair
                # transaction, whose fill geometry is immutable. Keep references
                # as keys so identities cannot be recycled; standalone checks
                # prepare fresh geometry and observe caller edits.
                if not hasattr(region_copper, "keepout_hits"):
                    region_copper.keepout_hits = {}
                other = prepared[oi]
                if other not in region_copper.keepout_hits:
                    region_copper.keepout_hits[other] = region_copper.touches(other)
                hit = region_copper.keepout_hits[other]
            else:
                segments = list(zip(points, points[1:], strict=False)) or [(p, p) for p in points]
                hit = any(_segment_polygon_distance(a, b, rings) <= radius + 1e-9 for a, b in segments)
            key = (region["id"], kind, obj["id"])
            if not hit or key in seen:
                continue
            seen.add(key)
            item = dict(
                rule_id=rule["id"],
                severity=rule["severity"],
                object=f"{kind.lower()}:{obj['id']}/region:{region['id']}",
                object_id=obj["id"],
                region_id=region["id"],
                object_type=kind,
                measured_mm=0,
                threshold_mm=0,
                location=points[0] if points else obj_rings[0][0],
                source=rule["source_url"],
            )
            if kind == "COMPONENT":
                item["approximation"] = "仅核对元件放置原点；未解析封装外形的越界部分"
            findings.append(item)
    if cache_key is not None:
        # Retain source objects so identity keys cannot be recycled, and isolate
        # findings from post-processors that annotate the returned dictionaries.
        cache[cache_key] = objects, regions, deepcopy(findings)
    return findings
