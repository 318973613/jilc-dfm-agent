"""Atomic coordinate transactions for native property records."""

from dfm_agent.fix.quantization import SCALE_MM


def patch_properties(lines, targets, action, patch):
    staged = list(lines)
    for target, points in action['after'].items():
        kind, raw = target.split(':')
        index = int(raw)
        if kind not in {'track', 'via'} or index < 0:
            raise ValueError('位移目标无效')
        line = targets[kind][index]
        fields = ('startX', 'startY', 'endX', 'endY') if kind == 'track' else ('centerX', 'centerY')
        if len(points) != (2 if kind == 'track' else 1):
            raise ValueError('位移仅支持 LINE/VIA')
        for field, value in zip(fields, [v for p in points for v in p], strict=True):
            staged[line] = patch(staged[line], field, value / SCALE_MM)
    lines[:] = staged
