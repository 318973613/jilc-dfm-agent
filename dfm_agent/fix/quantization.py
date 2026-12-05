"""Native mil scalar encoding shared by planning and all offline writers."""

import math

SCALE_MM = 0.0254
# Keep a micrometre beyond the manufacturing clearance, independently of the
# checker's floating point comparison tolerance (1e-6 mm).
CLEARANCE_MARGIN_MM = 0.001


def native_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("写回尺寸必须是数字")
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError("写回尺寸必须是有限的非负数")
    return f"{value:.12f}".rstrip("0").rstrip(".") or "0"


def written_mm(value):
    """Exactly the dimension seen by the parser after mil token writeback."""
    return float(native_number(value / SCALE_MM)) * SCALE_MM


def planned_mm(board, value):
    """Native projects use writer precision; standalone mm Boards keep their API.

    The clearance proof always uses written_mm as an additional conservative
    check, including standalone/JSON Boards with no native writeback format.
    """
    return written_mm(value) if getattr(board, "pcb_index", None) is not None else value


def coordinate_mm(value):
    """Signed board coordinate at the same native mil precision as dimensions."""
    if not math.isfinite(value):
        raise ValueError('坐标必须是有限数值')
    return math.copysign(written_mm(abs(value)), value)
