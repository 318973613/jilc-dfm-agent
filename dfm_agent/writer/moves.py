"""Atomic coordinate transactions for native property records."""

import json
from copy import deepcopy
from uuid import uuid4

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
        if kind == 'track' and action.get('move_mode') == 'clearance_jog':
            if len(points) < 2:
                raise ValueError('jog 拆段至少需要两个点')
            original = staged[line]
            head_text, _ = original.split('||', 1)
            head = json.loads(head_text.lstrip('\ufeff'))
            if head.get('type') != 'LINE' or not isinstance(head.get('id'), str):
                raise ValueError('此 V3 记录无安全可复制的 LINE 身份，jog 需人工写回')
            tickets = [json.loads(row.split('||', 1)[0].lstrip('\ufeff')).get('ticket', 0)
                       for entry in staged for row in entry.splitlines() if '||' in row]
            next_ticket = max((t for t in tickets if isinstance(t, int)), default=0) + 1
            records = []
            for i, (a, b) in enumerate(zip(points, points[1:], strict=False)):
                record = original
                for field, value in zip(fields, [*a, *b], strict=True):
                    record = patch(record, field, value / SCALE_MM)
                if i:
                    clone = deepcopy(head)
                    clone['ticket'] = next_ticket + i
                    ident = uuid4().hex
                    if clone['id'].startswith('['):
                        key = json.loads(clone['id'])
                        if len(key) != 2 or key[0] != 'LINE':
                            raise ValueError('V3 复合身份无法安全拆段，需人工写回')
                        clone['id'] = json.dumps(['LINE', ident], separators=(',', ':'))
                    else:
                        clone['id'] = ident
                    record = json.dumps(clone, separators=(',', ':')) + '||' + record.split('||', 1)[1]
                records.append(record.rstrip('\r\n') + ('\r\n' if original.endswith('\r\n') else '\n'))
            staged[line] = ''.join(records)
            continue
        if len(points) != (2 if kind == 'track' else 1):
            raise ValueError('位移仅支持 LINE/VIA')
        for field, value in zip(fields, [v for p in points for v in p], strict=True):
            staged[line] = patch(staged[line], field, value / SCALE_MM)
    lines[:] = staged


def logical_written_board(before, after, actions):
    """Verify every native split, then collapse only those planned LINE groups.

    All unchanged objects retain their original logical indices for independent
    clearance/topology and before/after violation comparisons.
    """
    splits = {int(target.split(':')[1]): (action, target) for action in actions
              if action.get('move_mode') == 'clearance_jog'
              for target in action.get('after', {}) if target.startswith('track:')}
    if not splits:
        return after
    from copy import copy

    tracks, cursor = [], 0
    for index, old in enumerate(before.tracks):
        split = splits.get(index)
        action, target = split if split else (None, None)
        count = len(action['after'][target]) - 1 if action else 1
        group = after.tracks[cursor:cursor+count]
        if len(group) != count:
            raise ValueError('写回复检：jog 拆段数量不符')
        if action:
            points = action['after'][target]
            for segment, a, b in zip(group, points, points[1:], strict=False):
                if (segment.width, segment.layer, segment.net) != (old.width, old.layer, old.net):
                    raise ValueError('写回复检：jog 线宽、层或网络变化')
                if len(segment.points) != 2 or any(
                    abs(x-y) > 1e-9 for p, q in zip(segment.points, (a, b), strict=True)
                    for x, y in zip(p, q, strict=True)
                ):
                    raise ValueError('写回复检：jog 拆段坐标与计划不符')
            track = copy(group[0])
            track.points = [tuple(p) for p in points]
            tracks.append(track)
        else:
            tracks.extend(group)
        cursor += count
    if cursor != len(after.tracks):
        raise ValueError('写回复检：存在计划外新增走线')
    logical = copy(after)
    logical.tracks = tracks
    return logical
