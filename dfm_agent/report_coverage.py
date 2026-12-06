"""Coverage of parsed geometry, shared by CLI, HTML and MCP outputs."""

from collections import Counter

from dfm_agent.rules.engine import check, load_rules


def coverage_status(board, checked, rules_path=None, *, heuristics=False):
    """Unknown geometry conservatively affects all enabled rules, regardless of findings.

    This describes omitted primitives, not geometric precision or manufacturability.
    Ignored parser metadata does not reduce coverage.
    """
    info = getattr(board, "parser_info", {}) or {}
    unsupported = Counter({k: v for k, v in info.get("unknown_primitives", {}).items() if v > 0})
    images = getattr(board, "silkscreen_images", 0)
    if images:
        unsupported["IMAGE"] += images
    affected = set()
    if unsupported:
        _, selected = load_rules(
            rules_path, layers=checked["layers"], copper=checked["copper"],
            profile=checked["profile"], edge=checked["edge"], process=checked["process"],
        )
        affected.update(r["id"] for r in selected if heuristics or r["kind"] != "acute_angle")
        if any(r["kind"] == "edge_clearance" for r in selected):
            affected.add("outside_board")
    return {
        "complete": not bool(unsupported),
        "unsupported": dict(sorted(unsupported.items())),
        "affected_rules": sorted(affected),
    }


def aggregate_coverage(statuses):
    statuses = list(statuses)
    counts = Counter()
    for status in statuses:
        counts.update(status["unsupported"])
    return {
        "complete": all(s["complete"] for s in statuses),
        "unsupported": dict(sorted(counts.items())),
        "affected_rules": sorted({r for s in statuses for r in s["affected_rules"]}),
    }


def check_with_coverage(board, *args, **kwargs):
    checked = check(board, *args, **kwargs)
    rules_path = args[0] if args else kwargs.get("rules_path")
    checked["coverage"] = coverage_status(board, checked, rules_path, heuristics=kwargs.get("heuristics", False))
    return checked
