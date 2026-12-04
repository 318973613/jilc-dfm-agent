"""REGION normalization shared by legacy arrays and V3 object records."""

from dfm_agent.parser.common import ProjectError

PROHIBITIONS = {
    1: ("TRACK", "FILL"),
    2: ("COMPONENT",),
    3: ("VIA",),
    4: ("COPPER", "INNER"),
    5: ("TRACK",),
    6: ("FILL",),
    7: ("COPPER",),
    8: ("INNER",),
}


def region(row, path_decoder):
    types = row[5]
    if not isinstance(types, list):
        raise ProjectError("REGION prohibitType 必须是数组")
    normalized, unknown = set(), []
    for value in types:
        if type(value) is int and value in PROHIBITIONS:
            normalized.update(PROHIBITIONS[value])
        elif isinstance(value, str) and value in {"TRACK", "FILL", "COMPONENT", "VIA", "COPPER", "INNER"}:
            normalized.add(value)
        else:
            unknown.append(value)
    rings = path_decoder(row[6])
    for ring in rings:
        if len(ring) < 3:
            raise ProjectError("REGION 多边形至少需要三个点")
        if ring[-1] != ring[0]:
            ring.append(ring[0])
    return dict(
        id=str(row[1]),
        layer=int(row[3]),
        prohibit_types=sorted(normalized),
        unknown_types=unknown,
        rings=rings,
        region_type=row[9] if len(row) > 9 else "PROHIBIT",
    )
