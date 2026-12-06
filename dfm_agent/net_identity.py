"""Conservative, per-PCB NET declaration evidence; never rewrite source networks."""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy

# CLI workflows call the engine through several independent modules. A scoped
# context carries the comparison policy through every verification, not writers.
canonicalization = ContextVar("net_canonicalize", default=False)


@contextmanager
def net_policy(enabled=False):
    token = canonicalization.set(enabled)
    try:
        yield
    finally:
        canonicalization.reset(token)


def network_objects(board):
    for kind, attr in (("track", "tracks"), ("pad", "pads"), ("via", "vias"),
                       ("polygon", "copper_polygons"), ("pour", "pours"), ("arc", "arcs")):
        for index, obj in enumerate(getattr(board, attr, [])):
            key = (f"{obj.kind}:{obj.source_id if obj.source_id is not None else index}"
                   if kind == "polygon" else f"{kind}:{index}")
            yield key, obj


def _net(obj):
    return obj.get("net", "") if isinstance(obj, dict) else obj.net


class NetIdentity:
    def __init__(self, board):
        self.status = getattr(board, "net_table_status", "unknown")
        self.declared = defaultdict(set)
        if self.status == "known":
            for name in board.net_table_names:
                if isinstance(name, str) and name:
                    self.declared[name.casefold()].add(name)
        self.names = {key: _net(obj) for key, obj in network_objects(board)}
        observed = defaultdict(set)
        for name in self.names.values():
            if name:
                observed[name.casefold()].add(name)
        self.conflicts = []
        for folded in sorted(self.declared.keys() | observed.keys()):
            declared = sorted(self.declared[folded])
            names = sorted(observed[folded] | set(declared))
            if len(names) < 2:
                continue
            self.conflicts.append({
                "casefold": folded, "original_names": names, "declared_names": declared,
                "canonical_name": declared[0] if len(declared) == 1 else None,
                "status": ("suspected_same_net" if len(declared) == 1 else
                           "ambiguous" if len(declared) > 1 else "unknown"),
                "evidence": self.evidence(declared),
            })

    def evidence(self, declared):
        return {"source": "PCB.NET", "net_table_status": self.status,
                "declared_names": declared, "unique_casefold_match": len(declared) == 1}

    def canonical(self, name):
        matches = self.declared.get(name.casefold(), ()) if name else ()
        return next(iter(matches)) if len(matches) == 1 else name

    def annotate(self, violation):
        # Only electrical clearance findings compare networks. Physical holes,
        # solder mask and silk pairs must never be labelled same-net violations.
        if violation["rule_id"] not in ("min_clearance", "pad_track_clearance", "via_track_clearance"):
            return
        parts = violation.get("object", "").split("/")
        if len(parts) != 2:
            return
        names = [self.names.get(part, "") for part in parts]
        a, b = names
        if not a or a == b or a.casefold() != b.casefold():
            return
        matches = sorted(self.declared.get(a.casefold(), ()))
        if len(matches) == 1:
            violation.update(net_identity="suspected_same_net", net_identity_evidence={
                "objects": parts, "original_names": names, "canonical_name": matches[0],
                "evidence": self.evidence(matches),
            })

    def checking_board(self, board):
        """Clone network-bearing records only; share untouched geometry read-only."""
        cloned = copy(board)
        for attr in ("tracks", "pads", "vias", "copper_polygons", "pours", "arcs"):
            values = []
            for obj in getattr(board, attr, []):
                item = copy(obj)
                name = self.canonical(_net(obj))
                if isinstance(item, dict):
                    if "net" in item:
                        item["net"] = name
                else:
                    item.net = name
                values.append(item)
            setattr(cloned, attr, values)
        return cloned


def summary(report):
    conflicts = report.get("net_name_conflicts", [])
    suspected = sum(v.get("net_identity") == "suspected_same_net" for v in report.get("violations", []))
    ambiguous = sum(c["status"] == "ambiguous" for c in conflicts)
    mode = "已开启检查模型归一化" if report.get("net_canonicalize") else "默认仅诊断，计数保留"
    return (f"网络名身份：{len(conflicts)} 组拼写差异，{ambiguous} 组 NET 声明歧义；"
            f"疑似同网违规 {suspected} 条；{mode}。NET 表：{report.get('net_table_status', 'unknown')}。"
            "仅采用每板唯一 NET 声明；无声明或歧义不推断，需编辑器 DRC 复核。")
