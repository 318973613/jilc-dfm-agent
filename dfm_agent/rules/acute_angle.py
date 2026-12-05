"""Heuristic screening for acute angles between connected traces."""

import math
from collections import defaultdict


def _settings(params):
    if isinstance(params, (int, float)):
        return {"threshold_degrees": params}
    if params is None:
        return {}
    if not isinstance(params, dict):
        raise TypeError("params must be a mapping, a number, or None")
    nested = params.get("acute_angle")
    if isinstance(nested, dict):
        return nested
    return params


def _endpoint_ray(points, endpoint_index):
    """Return the first non-zero ray from an endpoint into its trace."""
    vertex = points[endpoint_index]
    neighbor_indices = range(1, len(points)) if endpoint_index == 0 else range(len(points) - 2, -1, -1)
    for index in neighbor_indices:
        neighbor = points[index]
        ray = (neighbor[0] - vertex[0], neighbor[1] - vertex[1])
        if ray != (0, 0):
            return ray
    return None


def _endpoint_connections(tracks):
    """Count distinct same-net/layer traces, including short branches."""
    tolerance = 1e-6
    buckets = defaultdict(list)
    endpoints = {}
    for index, track in enumerate(tracks):
        if not track.net or len(track.points) < 2:
            continue
        for end in (0, -1):
            vertex = track.points[end]
            cell = tuple(math.floor(value / tolerance) for value in vertex)
            key = (track.net, track.layer, *cell)
            buckets[key].append((index, vertex))
            endpoints[index, end] = (key, vertex)

    connections = {}
    for endpoint, (key, vertex) in endpoints.items():
        net, layer, x, y = key
        connections[endpoint] = {
            index
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for index, other in buckets.get((net, layer, x + dx, y + dy), ())
            if math.dist(vertex, other) <= tolerance
        }
    return connections


def _overlapping_copper(first_vertex, first_ray, first_width, second_vertex, second_ray, second_width, angle):
    """Exclude nearly parallel copper strips that overlap throughout their common length."""
    if angle > 1:
        return False
    common_length = min(math.hypot(*first_ray), math.hypot(*second_ray))
    # At the end of the shared axial span, separation normal to the angle
    # bisector is 2 * length * sin(angle / 2). Include endpoint mismatch as
    # a conservative bound; touching copper alone must not suppress a finding.
    lateral_offset = math.dist(first_vertex, second_vertex) + 2 * common_length * math.sin(math.radians(angle / 2))
    return lateral_offset < (first_width + second_width) / 2


def check_acute_angles(board, params=None):
    """Report acute angles at endpoints connecting exactly two same-net/layer traces.

    ``params`` may contain ``threshold_degrees`` (default 90), or the legacy
    rule configuration key ``threshold_mm``. Numeric params are also accepted
    as a threshold in degrees. ``min_length_width_ratio`` (default 2) excludes
    endpoint segments shorter than this multiple of their own trace width;
    zero disables this filter. ``angle_tolerance_deg`` (default 0.01) excludes
    angles within that distance below the threshold; ``angle_tolerance_degrees``
    is a legacy alias. Rays at most 1 degree apart are excluded when their
    copper strips overlap throughout the common endpoint-segment length.
    """
    options = _settings(params)
    threshold = float(options.get("threshold_degrees", options.get("threshold_deg", options.get("threshold_mm", 90))))
    if not math.isfinite(threshold) or not 0 < threshold <= 180:
        raise ValueError("acute-angle threshold must be greater than 0 and at most 180 degrees")
    min_ratio = float(options.get("min_length_width_ratio", 2))
    angle_tolerance = float(options.get("angle_tolerance_deg", options.get("angle_tolerance_degrees", 0.01)))
    if not math.isfinite(min_ratio) or min_ratio < 0:
        raise ValueError("min_length_width_ratio must be finite and non-negative")
    if not math.isfinite(angle_tolerance) or angle_tolerance < 0:
        raise ValueError("angle_tolerance_deg must be finite and non-negative")

    rule_id = options.get("id", "acute_trace_angle")
    severity = options.get("severity", "warning")
    source = options.get("source_url", options.get("source", "unverified"))
    message = options.get("note", "Heuristic acute-angle screening; not a manufacturing limit")
    tracks = board.tracks
    connections = _endpoint_connections(tracks)
    findings = []
    seen = set()

    for first_index, first in enumerate(tracks):
        if not first.net or len(first.points) < 2:
            continue
        for second_index in range(first_index + 1, len(tracks)):
            second = tracks[second_index]
            if not second.net or first.net != second.net or first.layer != second.layer or len(second.points) < 2:
                continue

            for first_end in (0, -1):
                if len(connections[first_index, first_end]) != 2:
                    continue
                first_vertex = first.points[first_end]
                first_ray = _endpoint_ray(first.points, 0 if first_end == 0 else len(first.points) - 1)
                if first_ray is None or math.hypot(*first_ray) < first.width * min_ratio:
                    continue
                for second_end in (0, -1):
                    if len(connections[second_index, second_end]) != 2:
                        continue
                    second_vertex = second.points[second_end]
                    if math.dist(first_vertex, second_vertex) > 1e-6:
                        continue
                    second_ray = _endpoint_ray(second.points, 0 if second_end == 0 else len(second.points) - 1)
                    if second_ray is None or math.hypot(*second_ray) < second.width * min_ratio:
                        continue

                    vertex_key = (first_index, second_index, first_vertex)
                    if vertex_key in seen:
                        continue
                    seen.add(vertex_key)
                    dot = first_ray[0] * second_ray[0] + first_ray[1] * second_ray[1]
                    magnitude = math.hypot(*first_ray) * math.hypot(*second_ray)
                    cosine = max(-1.0, min(1.0, dot / magnitude))
                    angle = math.degrees(math.acos(cosine))
                    if angle >= threshold - angle_tolerance:
                        continue
                    if _overlapping_copper(
                        first_vertex, first_ray, first.width, second_vertex, second_ray, second.width, angle
                    ):
                        continue

                    first_id, second_id = f"track:{first_index}", f"track:{second_index}"
                    findings.append(
                        {
                            "rule_id": rule_id,
                            "severity": severity,
                            "object": f"{first_id}/{second_id}",
                            "object_id": f"{first_id}/{second_id}",
                            "track_ids": [first_id, second_id],
                            "location": tuple(first_vertex),
                            "vertex": tuple(first_vertex),
                            "angle_degrees": round(angle, 6),
                            "measured_degrees": round(angle, 6),
                            "threshold_degrees": threshold,
                            "source": source,
                            "message": message,
                            "approximation": "endpoint connectivity and straight trace segments are assumed",
                        }
                    )
    return findings
