"""Shared diagnostics and PCB selection; no editor or filesystem writes."""

import math
import warnings
from collections import Counter


class ProjectError(ValueError):
    """An actionable project input error, safe to display without a traceback."""


def copper_layer_ids(board, configured=()):
    """Count physical copper layers, excluding multilayer pads/vias and artwork."""
    info = getattr(board, "parser_info", {}) or {}
    configured = set(configured) | set(info.get("copper_layer_ids", []))
    candidates = set(configured)
    for key in ("tracks", "pads", "vias", "copper_polygons", "pours", "arcs"):
        for obj in getattr(board, key, []):
            layer = obj.get("layer") if isinstance(obj, dict) else obj.layer
            if layer in configured or layer in (1, 2) or isinstance(layer, int) and 15 <= layer <= 46:
                candidates.add(layer)
    return candidates


def copper_layer_count(board):
    info = getattr(board, "parser_info", {}) or {}
    count = info.get("copper_layer_count")
    if type(count) is not int or count < 1:
        count = 0
    # A single populated surface (or no usable evidence) uses the two-layer tier.
    return max(2, count, len(copper_layer_ids(board)))


def number(value):
    """Bound native mil geometry before trigonometry or downstream operations."""
    if isinstance(value, bool):
        raise ProjectError("坐标/尺寸不能是布尔值；请在编辑器中检查并重新导出工程")
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ProjectError("坐标/尺寸不是有效数字；请在编辑器中修复对应图元") from exc
    if not math.isfinite(result) or abs(result) > 1_000_000_000:
        raise ProjectError("坐标/尺寸超出安全范围（绝对值须 ≤ 10⁹ mil 且为有限数）；请检查单位并重新导出")
    return result


def select_boards(boards, pcb=None):
    if pcb is None:
        return boards
    # Names take precedence, so a PCB literally named "2" can be selected.
    named = [b for b in boards if b.pcb_name == str(pcb)]
    if len(named) == 1:
        return named
    if len(named) > 1:
        raise ProjectError(f"PCB 名称“{pcb}”重复；请使用从 1 开始的序号选择")
    try:
        index = int(pcb)
    except (ValueError, TypeError):
        index = 0
    if 1 <= index <= len(boards):
        return [boards[index - 1]]
    choices = "、".join(f"{b.pcb_index}: {b.pcb_name}" for b in boards)
    raise ProjectError(f"找不到 PCB“{pcb}”；请使用名称或从 1 开始的序号。可选：{choices}")


def legacy_board(boards, pcb=None):
    """Keep the original Board API; new callers should use parse_all()."""
    selected = select_boards(boards, pcb)
    if len(selected) == 1:
        result = selected[0]
    else:
        from dfm_agent.models import Board

        result = Board()
        for key in ("tracks", "vias", "pads", "texts", "board_outline", "layers", "pours", "arcs", "copper_polygons"):
            setattr(result, key, [item for b in selected for item in getattr(b, key)])
        result.silkscreen_images = sum(b.silkscreen_images for b in selected)
        result.parser_info = {
            "unknown_primitives": dict(sum((Counter(b.parser_info["unknown_primitives"]) for b in selected), Counter()))
        }
        warnings.warn(
            (
                "多 PCB 工程：旧 parse() 返回兼容性合并视图，禁止用于跨板 DFM；请使用 "
                "parse_all() 或 python -m dfm_agent.parser "
                "check 工程路径按板检查"
            ),
            UserWarning,
            stacklevel=3,
        )
    result.pcbs = selected
    return result


def report_unknown(board):
    unknown = board.parser_info["unknown_primitives"]
    if unknown:
        warnings.warn(
            (
                f"PCB“{board.pcb_name}”存在未支持的图元，未纳入几何检查："
                f"{dict(unknown)}；请用编辑器 DRC 复核并提供格式样例"
            ),
            UserWarning,
            stacklevel=3,
        )
