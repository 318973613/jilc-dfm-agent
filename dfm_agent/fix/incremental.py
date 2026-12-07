"""Local copper-size and target-only text-size rechecks.

The engine remains the authority. Global object IDs are restored after checking a
small Board view; unaffected findings are retained from the last accepted board.
"""

import json
import math
from copy import copy, deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from dfm_agent.rules.engine import (
    _BoxIndex,
    _is_distance_rule,
    check,
    get_post_processors,
    load_rules,
    requires_full_check,
)

from .silk_move import apply_translation, resize_text


def connectivity(board):
    """Electrical identity and centerlines; size repairs preserve all these values."""
    return (
        [(t.net, t.layer, tuple(map(tuple, t.points))) for t in board.tracks],
        [(v.net, v.layer, tuple(v.xy), v.hole) for v in board.vias],
        [(p.net, p.layer, tuple(p.xy), p.hole) for p in board.pads],
    )


def _same_connectivity(before, after):
    """Compare shared records without rebuilding both complete signatures."""
    for collection in ("tracks", "vias", "pads"):
        left, right = getattr(before, collection), getattr(after, collection)
        if len(left) != len(right):
            return False
        for a, b in zip(left, right, strict=True):
            if a is b:
                continue
            if (a.net, a.layer) != (b.net, b.layer):
                return False
            if collection == "tracks":
                if tuple(map(tuple, a.points)) != tuple(map(tuple, b.points)):
                    return False
            elif (tuple(a.xy), a.hole) != (tuple(b.xy), b.hole):
                return False
    return True


def resized(board, action):
    """Copy only the collection and object that the action can modify."""
    kinds = {
        "widen_track": ("track", "tracks"),
        "increase_via_diameter": ("via", "vias"),
        "increase_pad_size": ("pad", "pads"),
        "increase_silk_width": ("text", "texts"),
        "increase_silk_height": ("text", "texts"),
        "translate_silk": (None, None),
    }
    typ, collection = kinds[action["action"]]
    target_type, number = action["target"].split(":")
    index = int(number)
    if (typ is not None and target_type != typ) or index < 0:
        raise ValueError("invalid action target")
    candidate = copy(board)
    if action["action"] == "translate_silk":
        if target_type not in ("text", "track"):
            raise ValueError("目标不是可平移的丝印对象")
        collection = {"text": "texts", "track": "tracks"}[target_type]
        objects = list(getattr(board, collection))
        objects[index] = deepcopy(objects[index])
        setattr(candidate, collection, objects)
        apply_translation(candidate, action["target"], action["after"])
        return candidate
    objects = list(getattr(board, collection))
    obj = copy(objects[index])
    objects[index] = obj
    setattr(candidate, collection, objects)
    value = action["after"]
    if typ == "track":
        obj.width = value
    elif typ == "via":
        obj.diameter = value
    elif typ == "text":
        resize_text(obj, **{"width" if action["action"] == "increase_silk_width" else "height": value})
    else:
        obj.width, obj.height = value
    dimensions = value if isinstance(value, (tuple, list)) else [value]
    if any(not math.isfinite(v) or v <= 0 for v in dimensions):
        raise ValueError("invalid dimensions")
    return candidate


def _box(obj, kind):
    if kind == "track":
        points, radius = obj.points, obj.width / 2
    elif kind == "polygon":
        points, radius = [p for ring in obj.rings for p in ring], 0
    else:
        points = [obj.xy]
        if kind == "pad":
            radius = math.hypot(obj.width or 0.5, obj.height or 0.5) / 2
        elif kind == "via":
            radius = obj.diameter / 2
        else:
            radius = (obj.width or 0) / 2
    if not points:
        return None
    return (
        min(p[0] for p in points) - radius,
        min(p[1] for p in points) - radius,
        max(p[0] for p in points) + radius,
        max(p[1] for p in points) + radius,
    )


def _near(a, b, margin):
    return (
        a is not None
        and b is not None
        and (a[0] - margin <= b[2] and b[0] - margin <= a[2] and a[1] - margin <= b[3] and b[1] - margin <= a[3])
    )


class IncrementalCheck:
    """Cache unchanged geometry bounds once per planning/application pass."""

    collections = (
        ("track", "tracks"),
        ("via", "vias"),
        ("pad", "pads"),
        ("text", "texts"),
        ("polygon", "copper_polygons"),
    )

    def __init__(self, board, rules_path=None, layers=2, copper="1oz", profile=None, edge="cnc", process="standard",
                 *, post_processors=None):
        self.args = (rules_path, layers, copper, profile, edge, process)
        self.post_processors = get_post_processors(post_processors)
        _, selected = load_rules(*self.args)
        # Only size-dependent rules need recomputation. Hole spacing, angles,
        # silk dimensions, etc. cannot change under a copper-size action.
        dependencies = {
            "track": {"track_width", "edge_clearance", "clearance", "pad_track", "isolated_track"},
            "via": {"via_ring", "via_edge", "isolated_track"},
            "pad": {"pth_ring", "pad_track", "silk_pad", "isolated_track"},
            "text": {"silk_width", "silk_height", "silk_pad", "silk_outside_board", "silk_on_board_edge"},
        }
        self._rules_dir = TemporaryDirectory(prefix="dfm-local-rules-")
        self.rule_paths = {}
        self.rule_ids = {}
        for kind, kinds in dependencies.items():
            applicable = [r for r in selected if r["kind"] in kinds]
            path = Path(self._rules_dir.name) / (kind + ".json")
            path.write_text(json.dumps({"rules": applicable}), encoding="utf-8")
            self.rule_paths[kind] = str(path)
            self.rule_ids[kind] = {r["id"] for r in applicable}
        self.rule_ids["track"].add("outside_board")
        self.margin = max((r["threshold_mm"] for r in selected if _is_distance_rule(r)), default=0)
        self.width = max((t.width for t in board.tracks), default=0)
        self.boxes = {
            (kind, i): _box(obj, kind) for kind, name in self.collections for i, obj in enumerate(getattr(board, name))
        }
        self.keys = list(self.boxes)
        self.spatial = _BoxIndex(list(self.boxes.values()))
        self.changed = set()
        self.isolated_ids = {r["id"] for r in selected if r["kind"] == "isolated_track"}

    def _check(self, board, *args):
        # Keep the inherited no-hook calling convention for existing consumers.
        options = {"post_processors": self.post_processors} if self.post_processors or get_post_processors() else {}
        return check(board, *args, **options)

    def recheck(self, before, candidate, current, target):
        # Some callers bootstrap a baseline with an empty findings list. There
        # is then no complete report from which to retain unaffected findings.
        # Coordinate edits also exceed the size-only dependency model below.
        if (requires_full_check(candidate, self.args[4], self.post_processors)
                or not current or not _same_connectivity(before, candidate)):
            return self._check(candidate, *self.args)["violations"]
        kind, number = target.split(":")
        if kind == "text":
            return self.recheck_text(candidate, current, target)
        index = int(number)
        name = dict(self.collections)[kind]
        old_box = _box(getattr(before, name)[index], kind)
        new_box = _box(getattr(candidate, name)[index], kind)
        box = (
            tuple(min(a, b) if i < 2 else max(a, b) for i, (a, b) in enumerate(zip(old_box, new_box, strict=False)))
            if old_box is not None and new_box is not None
            else old_box or new_box
        )
        # Include old and new copper envelopes, the largest distance threshold,
        # and line width. Bounds are updated only when an action is accepted.
        margin = self.margin + max(self.width, max((t.width for t in candidate.tracks), default=0)) + 1e-6
        nearby = self.nearby(box, margin)
        nearby.add((kind, index))
        affected_tracks = {
            i
            for k, i in nearby
            if k == "track" and len(candidate.tracks[i].points) == 2 and math.dist(*candidate.tracks[i].points) < 1
        }
        context = set(nearby)
        # A neighboring short track can gain a connection when copper grows.
        # Its other endpoint may connect outside the target's neighborhood.
        for ti in affected_tracks:
            track_box = new_box if (kind, index) == ("track", ti) else self.boxes["track", ti]
            context.update(self.nearby(track_box, margin))
        local = copy(candidate)
        mapping = {}
        for obj_kind, collection in self.collections:
            indices = sorted(i for k, i in context if k == obj_kind)
            objects = getattr(candidate, collection)
            setattr(local, collection, [objects[i] for i in indices])
            for li, gi in enumerate(indices):
                if obj_kind == "polygon":
                    obj = objects[gi]
                    if obj.source_id is None:
                        mapping[f"{obj.kind}:{li}"] = f"{obj.kind}:{gi}"
                else:
                    mapping[f"{obj_kind}:{li}"] = f"{obj_kind}:{gi}"

        def affected(v):
            return (v["rule_id"] in self.rule_ids[kind] and target in v["object"].split("/")) or (
                v["rule_id"] in self.isolated_ids and any(f"track:{i}" == v["object"] for i in affected_tracks)
            )

        findings = []
        for v in self._check(local, self.rule_paths[kind], *self.args[1:])["violations"]:
            v = dict(v, object="/".join(mapping.get(part, part) for part in v["object"].split("/")))
            if affected(v):
                findings.append(v)
        return [v for v in current if not affected(v)] + findings

    def recheck_moves(self, candidate):
        """Coordinate changes invalidate every rule dependency; use full fallback."""
        return self._check(candidate, *self.args)["violations"]

    def recheck_silk_move(self, candidate, current, target):
        """Translate artwork without recomputing unchanged copper pairs.

        Text has no electrical dependencies. A silk LINE can still participate
        in the engine's clearance and isolated-track rules, so retain every
        track on its layer (including the remote endpoint context), all pads,
        vias and fills. Restore global IDs before merging with the baseline.
        """
        if not current or requires_full_check(candidate, self.args[4], self.post_processors):
            return self.recheck_moves(candidate)
        kind, number = target.split(":")
        if kind == "text":
            return self.recheck_text(candidate, current, target)
        index = int(number)
        layer = candidate.tracks[index].layer
        if kind != "track" or layer not in (3, 4):
            return self.recheck_moves(candidate)
        local = copy(candidate)
        indices = [i for i, track in enumerate(candidate.tracks) if track.layer == layer]
        local.tracks = [candidate.tracks[i] for i in indices]
        local.texts = []
        mapping = {f"track:{li}": f"track:{gi}" for li, gi in enumerate(indices)}
        layer_targets = set(mapping.values())

        def affected(finding):
            return target in finding["object"].split("/") or (
                finding["rule_id"] in self.isolated_ids
                and finding["object"] in layer_targets
            )

        findings = []
        for finding in self._check(local, self.rule_paths["track"], *self.args[1:])["violations"]:
            finding = dict(finding, object="/".join(
                mapping.get(part, part) for part in finding["object"].split("/")))
            if affected(finding):
                findings.append(finding)
        return [v for v in current if not affected(v)] + findings

    def nearby(self, box, margin):
        if box is None:
            return set()
        candidates = {self.keys[i] for i in self.spatial.query(box, margin)} | self.changed
        return {key for key in candidates if _near(box, self.boxes[key], margin)}

    def recheck_text(self, candidate, current, target):
        """Text changes affect only its dimensions, anchor/pad gap and outline bbox.

        Keep all pads (including custom polygons) and the complete outline, and
        run the authoritative engine with the same selected text rules. Preserve
        every other finding, including its measurements and evidence.
        """
        if requires_full_check(candidate, self.args[4], self.post_processors):
            return self.recheck_moves(candidate)
        index = int(target.split(":")[1])
        local = copy(candidate)
        local.texts = [candidate.texts[index]]
        local.tracks, local.vias, local.copper_polygons, local.pours = [], [], [], []
        findings = []
        for finding in self._check(local, self.rule_paths["text"], *self.args[1:])["violations"]:
            parts = [target if part == "text:0" else part for part in finding["object"].split("/")]
            findings.append(dict(finding, object="/".join(parts)))
        return [v for v in current if target not in v["object"].split("/")] + findings

    def accept(self, board, target):
        kind, number = target.split(":")
        index = int(number)
        self.changed.add((kind, index))
        self.boxes[kind, index] = _box(getattr(board, dict(self.collections)[kind])[index], kind)
