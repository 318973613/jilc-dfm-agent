"""Advisory process evidence; never participates in profile/rule selection."""

import re
from pathlib import Path


def fpc_hint(board, process="standard", project_path=None):
    """Use board/project names only, never component names or ancestor paths.

    The current Board model does not retain physical stackup or thickness.
    Neither copper-layer count nor thin geometry establishes a flex process.
    Explicit FPC selection already acts on the recommendation.
    """
    if process == "fpc":
        return {}
    candidates = [("pcb_name", getattr(board, "pcb_name", None))]
    if project_path is not None:
        candidates.append(("project_name", Path(project_path).name))
    evidence = []
    for source, value in candidates:
        if not isinstance(value, str):
            continue
        # Treat underscores/digits as separators (Strap_FPC_A5, fpc-f04).
        # Avoid incidental matches such as reflex, flexible component names.
        matches = re.findall(r"软板|(?<![a-z])(?:fpc|flex)(?![a-z])", value, flags=re.IGNORECASE)
        for keyword in dict.fromkeys(match.lower() for match in matches):
            evidence.append({"source": source, "value": value, "keyword": keyword})
    if not evidence:
        return {}
    return {"process_notice": "疑似软板，建议 --process fpc 复查", "process_evidence": evidence}
