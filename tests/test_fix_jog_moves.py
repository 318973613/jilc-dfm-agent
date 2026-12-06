"""Fixed endpoint jogs, independent gates and native split round trips."""

import json
import sqlite3
import zipfile
from copy import deepcopy

import pytest

from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.accept_moves import clearance_move_reason, propose, topology
from dfm_agent.models import Board, Pad, Track
from dfm_agent.parser import parse_all
from dfm_agent.rules.engine import check, load_rules
from dfm_agent.writer import write_applied_actions
from tests.test_fix_clearance_moves import _clearance_source
from tests.test_fix_silk import snapshot
from tests.test_writer_epro2 import record


def board():
    return Board(board_outline=[[(0, 0), (12, 0), (12, 10), (0, 10), (0, 0)]],
                 tracks=[Track(.2, 1, 'A', [(2, 4), (8, 4)])],
                 pads=[Pad('A', 1, (2, 4), 'RECT', .5, .5),
                       Pad('B', 1, (5, 4.25), 'RECT', .4, .4)])


def jog(b):
    return next(s for s in plan(b)['manual_suggestions'] if s.get('move', {}).get('mode') == 'clearance_jog')


def test_jog_is_opt_in_and_keeps_endpoints_and_contacts():
    b = board()
    original = deepcopy(b)
    p = plan(b)
    assert jog(b)['status'] == 'computed'
    unchanged, _ = apply_plan(b, p)
    assert unchanged == b
    fixed, result = apply_plan(b, p, accept_moves=True)
    assert result['violations_after'] == 0
    assert result['network_unchanged']
    assert fixed.tracks[0].points[0] == b.tracks[0].points[0]
    assert fixed.tracks[0].points[-1] == b.tracks[0].points[-1]
    assert len(fixed.tracks[0].points) == 6
    assert topology(fixed) == topology(b)
    assert b == original


@pytest.mark.parametrize('chain', [False, True])
def test_jog_ignores_existing_spacing_conflicts_on_unchanged_routes(chain):
    from dfm_agent.fix.suggestions import manual_suggestions

    b = chain_board() if chain else board()
    b.tracks.extend([
        Track(.2, 1, 'C', [(2, 8), (4, 8)]),
        Track(.2, 1, 'D', [(2, 8.25), (4, 8.25)]),
    ])
    before = check(b)['violations']
    unrelated_object = 'track:2/track:3' if chain else 'track:1/track:2'
    unrelated = next(v for v in before if v['rule_id'] == 'min_clearance'
                     and v['object'] == unrelated_object)
    target = next(v for v in before if v['rule_id'] == 'pad_track_clearance'
                  and v['object'] == 'pad:1/track:0')
    _, selected = load_rules()

    advice = manual_suggestions(b, [target], [{'action': 'manual_review'}], selected)[0]
    assert advice['status'] == 'computed'
    fixed, _ = propose(b, advice)
    assert any(v['rule_id'] == unrelated['rule_id'] and v['object'] == unrelated['object']
               for v in check(fixed)['violations'])


@pytest.mark.parametrize('failure', ['endpoint', 'angle', 'margin'])
def test_jog_independent_gates(failure):
    b = board()
    suggestion = jog(b)
    if failure == 'endpoint':
        suggestion['move']['target_mm'][0] = (2.01, 4)
        with pytest.raises(ValueError, match='端点'):
            propose(b, suggestion)
    elif failure == 'angle':
        suggestion['move']['target_mm'][2] = (5, 3)
        with pytest.raises(ValueError, match='45°|倒退'):
            propose(b, suggestion)
    else:
        fixed, _ = propose(b, suggestion)
        fixed.tracks[0].points[2] = (4.5, 3.95)
        _, selected = load_rules()
        assert clearance_move_reason(b, fixed, suggestion, selected)


@pytest.mark.parametrize('failure', ['endpoint', 'blocked', 'interior'])
def test_unavailable_has_reason(failure):
    b = board()
    if failure == 'endpoint':
        b.pads[1].xy = (2.1, 4.25)
    elif failure == 'blocked':
        b.tracks.append(Track(.2, 1, 'C', [(2, 3.6), (8, 3.6)]))
        b.tracks.append(Track(.2, 1, 'D', [(2, 4.6), (8, 4.6)]))
    else:
        b.pads.append(Pad('A', 1, (5, 4), 'RECT', .2, .2))
    p = plan(b)
    item = next(s for s in p['manual_suggestions'] if s['object'] == 'pad:1/track:0')
    assert item['status'] == 'unavailable'
    assert item['reason']


def source(tmp_path, fmt):
    path = _clearance_source(tmp_path, fmt, 'pad')
    # The middle pad is the obstacle; anchor the moving track at its start.
    pad = dict(netName='A', layerId=1, centerX=2/.0254, centerY=4/.0254,
               padAngle=0, plated=True, hole={'holeType': 'ROUND', 'width': 0, 'height': 0},
               defaultPad={'padType': 'RECT', 'width': .5/.0254, 'height': .5/.0254})
    if fmt == 'eprj2':
        from dfm_agent.parser.epru import _array_record

        with sqlite3.connect(path) as db:
            data = db.execute('SELECT dataStr FROM documents').fetchone()[0]
            data += json.dumps(_array_record({'type': 'PAD', 'id': 'anchor'}, pad)) + '\n'
            db.execute('UPDATE documents SET dataStr=?', (data,))
    elif fmt == 'epro2':
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
        members['pcb.epru'] += record('PAD', pad, 'anchor').encode()
        with zipfile.ZipFile(path, 'w') as z:
            for n, data in members.items():
                z.writestr(n, data)
    else:
        pcb = path / 'pcb' / 'pcb.epcb2'
        pcb.write_text(pcb.read_text() + record('PAD', pad, 'anchor'))
    return path


@pytest.mark.parametrize('fmt', ['eprj2', 'epro2', 'eprj3'])
@pytest.mark.parametrize('variant', ['normal', 'negative', 'multiple'])
def test_split_writeback_preserves_original_and_roundtrips(tmp_path, fmt, variant):
    path = source(tmp_path, fmt)
    if variant != 'normal':
        transform_source(path, fmt, variant)
    original = snapshot(path)
    b = parse_all(path)[0]
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert len(fixed.tracks[0].points) == 6
    assert result['violations_after'] == 0
    out = tmp_path / ('fixed.' + fmt)
    assert write_applied_actions(path, out, [(b, {'verification': result})]) == out
    after = parse_all(out)[0]
    assert len(after.tracks) == 5 * len(b.tracks)
    assert all((t.width, t.layer, t.net) == (.2, 1, 'A') for t in after.tracks)
    assert not check(after)['violations']
    assert snapshot(path) == original


def transform_source(path, fmt, variant):
    """Shift the entire board to signed coordinates or append a second route."""
    from dfm_agent.parser.epru import _array_record

    if fmt == 'eprj2':
        with sqlite3.connect(path) as db:
            payload = db.execute('SELECT dataStr FROM documents').fetchone()[0]
    elif fmt == 'epro2':
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
        payload = members['pcb.epru'].decode()
    else:
        pcb = path / 'pcb' / 'pcb.epcb2'
        payload = pcb.read_text()
    lines = payload.splitlines()
    if variant == 'negative':
        result = []
        for line in lines:
            if fmt == 'eprj2':
                row = json.loads(line)
                for field in ((6, 8) if row[0] == 'LINE' else (7,) if row[0] == 'PAD' else ()):
                    row[field] -= 10/.0254
                if row[0] == 'POLY' and row[4] == 11:
                    row[6] = [0, -10/.0254, 'L', 12/.0254, -10/.0254,
                              'L', 12/.0254, 0, 'L', 0, 0, 'L', 0, -10/.0254]
                result.append(json.dumps(row))
            else:
                head, value = line.split('||', 1)
                obj = json.loads(value.rstrip('| \r\n'))
                for field in ('startY', 'endY', 'centerY'):
                    if field in obj:
                        obj[field] -= 10/.0254
                if json.loads(head)['type'] == 'POLY' and obj.get('layerId') == 11:
                    obj['path'] = [0, -10/.0254, 'L', 12/.0254, -10/.0254,
                                   'L', 12/.0254, 0, 'L', 0, 0, 'L', 0, -10/.0254]
                result.append(head + '||' + json.dumps(obj) + '|')
        payload = '\n'.join(result) + '\n'
    else:
        additions = []
        for line in lines:
            if fmt == 'eprj2':
                row = json.loads(line)
                if row[0] == 'LINE' and row[4] != 11:
                    row[1] += '-second'
                    row[6] += 3/.0254
                    row[8] += 3/.0254
                    additions.append(json.dumps(row))
                elif row[0] == 'PAD':
                    row[1] += '-second'
                    row[7] += 3/.0254
                    additions.append(json.dumps(row))
            else:
                head, value = line.split('||', 1)
                h, obj = json.loads(head), json.loads(value.rstrip('| \r\n'))
                row = _array_record(h, obj)
                if (h['type'] == 'LINE' and row[4] != 11) or h['type'] == 'PAD':
                    h['id'] = 'second-' + str(len(additions))
                    for field in ('startY', 'endY', 'centerY'):
                        if field in obj:
                            obj[field] += 3/.0254
                    additions.append(json.dumps(h) + '||' + json.dumps(obj) + '|')
        payload += '\n'.join(additions) + '\n'
    if fmt == 'eprj2':
        with sqlite3.connect(path) as db:
            db.execute('UPDATE documents SET dataStr=?', (payload,))
    elif fmt == 'epro2':
        members['pcb.epru'] = payload.encode()
        with zipfile.ZipFile(path, 'w') as z:
            for n, data in members.items():
                z.writestr(n, data)
    else:
        pcb.write_text(payload)


@pytest.mark.parametrize('angle', [90, 45, 180])
def test_jog_uses_segment_normal_in_either_direction(angle):
    import math

    b = board()
    radians = math.radians(angle)

    def rotate(p):
        x, y = p[0]-5, p[1]-5
        return (5+x*math.cos(radians)-y*math.sin(radians),
                5+x*math.sin(radians)+y*math.cos(radians))

    b.tracks[0].points = [rotate(p) for p in b.tracks[0].points]
    for pad in b.pads:
        pad.xy = rotate(pad.xy)
        pad.rotation_degrees = angle
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert result['violations_after'] == 0
    assert len(fixed.tracks[0].points) == 6
    assert topology(fixed) == topology(b)


def test_jog_uses_explicit_threshold_and_writeback_checks_each_segment():
    from dfm_agent.fix.suggestions import manual_suggestions
    from dfm_agent.writer.moves import logical_written_board

    b = board()
    _, selected = load_rules()
    for r in selected:
        if r['id'] == 'pad_track_clearance':
            r['threshold_mm'] = .3
    finding = next(v for v in check(b)['violations'] if v['rule_id'] == 'pad_track_clearance')
    advice = manual_suggestions(b, [finding], [{'action': 'manual_review'}], selected)[0]
    assert advice['status'] == 'computed'
    fixed, updates = propose(b, advice)
    assert clearance_move_reason(b, fixed, advice, selected) is None
    physical = deepcopy(b)
    points = fixed.tracks[0].points
    physical.tracks = [Track(.2, 1, 'A', [a, c]) for a, c in zip(points, points[1:], strict=False)]
    action = dict(target='track:0', move_mode='clearance_jog', after=updates)
    assert logical_written_board(b, physical, [action]).tracks == fixed.tracks
    physical.tracks[2].points[0] = (0, 0)
    with pytest.raises(ValueError, match='拆段坐标'):
        logical_written_board(b, physical, [action])


def test_legacy_epro_split_is_explicit_manual_writeback():
    from dfm_agent.writer.epro import _patch_action

    with pytest.raises(ValueError, match='EPRO.*人工写回'):
        _patch_action([], {}, {'move_mode': 'clearance_jog'})


def chain_board(vertex=4, reverse=False):
    b = board()
    b.pads[1].xy = (4, 4.25)
    b.pads.append(Pad('A', 1, (8, 4), 'RECT', .5, .5))
    b.tracks = [Track(.2, 1, 'A', [(2, 4), (vertex, 4)]),
                Track(.2, 1, 'A', [(vertex, 4), (8, 4)])]
    if reverse:
        b.tracks[1].points.reverse()
    return b


@pytest.mark.parametrize('vertex', [3.5, 4, 6])
@pytest.mark.parametrize('reverse', [False, True])
def test_chain_moves_shared_vertex_and_keeps_only_outer_endpoints(vertex, reverse):
    b = chain_board(vertex, reverse)
    p = plan(b)
    assert apply_plan(b, p)[0] == b
    fixed, result = apply_plan(b, p, accept_moves=jog(b)['move']['target'])
    assert result['violations_after'] == 0
    assert fixed.tracks[0].points[0] == (2, 4)
    assert fixed.tracks[1].points[0 if reverse else -1] == (8, 4)
    shared = fixed.tracks[0].points[-1]
    assert shared == fixed.tracks[1].points[-1 if reverse else 0]
    if vertex <= 4:
        assert shared != (vertex, 4)
    assert topology(fixed) == topology(b)


@pytest.mark.parametrize('failure', ['outer', 'shared', 'backward', 'branch', 'copper'])
def test_chain_independent_gate_rejects_changed_topology_or_fixed_contact(failure):
    from dfm_agent.fix.accept_moves import jog_chain_reason

    b = chain_board()
    fixed, _ = propose(b, jog(b))
    if failure == 'outer':
        fixed.tracks[0].points[0] = (2.01, 4)
    elif failure == 'shared':
        fixed.tracks[1].points[0] = (4.01, 3.822)
    elif failure == 'backward':
        fixed.tracks[0].points[1:3] = reversed(fixed.tracks[0].points[1:3])
    elif failure == 'branch':
        b.tracks.append(Track(.2, 1, 'A', [(4, 4), (4, 6)]))
        fixed.tracks.append(deepcopy(b.tracks[-1]))
    else:
        # A wide pad still touches both routes, but its interior contact moved.
        pad = Pad('A', 1, (4, 4), 'RECT', .2, 1)
        b.pads.append(pad)
        fixed.pads.append(deepcopy(pad))
    assert jog_chain_reason(b, fixed, [0, 1])


def split_chain_source(path, fmt):
    """Split the original native LINE at the obstacle and add a far terminal."""
    if fmt == 'eprj2':
        with sqlite3.connect(path) as db:
            payload = db.execute('SELECT dataStr FROM documents').fetchone()[0]
    elif fmt == 'epro2':
        with zipfile.ZipFile(path) as z:
            members = {n: z.read(n) for n in z.namelist()}
        payload = members['pcb.epru'].decode()
    else:
        pcb = path / 'pcb' / 'pcb.epcb2'
        payload = pcb.read_text()
    result = []
    for line in payload.splitlines():
        if fmt == 'eprj2':
            row = json.loads(line)
            if row[0] == 'LINE' and row[4] != 11:
                second = deepcopy(row)
                row[7] = second[5] = 4 / .0254
                second[1] += '-chain'
                result.extend([json.dumps(row), json.dumps(second)])
                continue
            if row[0] == 'PAD' and row[3] == 'A':
                far = deepcopy(row)
                far[1] += '-far'
                far[6] = 8 / .0254
                result.append(json.dumps(far))
        else:
            head, value = line.split('||', 1)
            h, obj = json.loads(head), json.loads(value.rstrip('| \r\n'))
            if h['type'] == 'LINE' and obj['layerId'] != 11:
                second = deepcopy(obj)
                obj['endX'] = second['startX'] = 4 / .0254
                result.extend([record('LINE', obj, h['id']), record('LINE', second, h['id']+'-chain')])
                continue
            if h['type'] == 'PAD' and obj.get('netName') == 'A':
                far = deepcopy(obj)
                far['centerX'] = 8 / .0254
                result.append(record('PAD', far, h['id']+'-far'))
        result.append(line)
    payload = '\n'.join(result) + '\n'
    if fmt == 'eprj2':
        with sqlite3.connect(path) as db:
            db.execute('UPDATE documents SET dataStr=?', (payload,))
    elif fmt == 'epro2':
        members['pcb.epru'] = payload.encode()
        with zipfile.ZipFile(path, 'w') as z:
            for n, data in members.items():
                z.writestr(n, data)
    else:
        pcb.write_text(payload)


@pytest.mark.parametrize('fmt', ['eprj2', 'epro2', 'eprj3'])
def test_chain_native_split_writeback_and_independent_recheck(tmp_path, fmt):
    path = source(tmp_path, fmt)
    split_chain_source(path, fmt)
    original = snapshot(path)
    b = parse_all(path)[0]
    assert len(b.tracks) == 2
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert result['violations_after'] == 0
    assert fixed.tracks[0].points[-1] == fixed.tracks[1].points[0]
    assert fixed.tracks[0].points[-1] != b.tracks[0].points[-1]
    out = tmp_path / ('chain.' + fmt)
    write_applied_actions(path, out, [(b, {'verification': result})])
    after = parse_all(out)[0]
    assert len(after.tracks) == 6
    assert not check(after)['violations']
    assert snapshot(path) == original


@pytest.mark.parametrize('terminal', ['via', 'copper', 'third_track'])
def test_chain_stops_at_fixed_terminal(terminal):
    from dfm_agent.models import CopperPolygon, Via

    b = chain_board()
    b.pads.pop()
    if terminal == 'via':
        b.vias.append(Via(.3, .6, 'A', (8, 4)))
    elif terminal == 'copper':
        b.copper_polygons.append(CopperPolygon('A', 1, [[
            (7.8, 3.8), (8.2, 3.8), (8.2, 4.2), (7.8, 4.2), (7.8, 3.8)
        ]], source_id='terminal'))
    else:
        b.tracks.append(Track(.2, 1, 'A', [(8, 4), (8, 6)]))
    advice = jog(b)
    assert advice['move']['chain_indices'] == [0, 1]
    fixed, result = apply_plan(b, plan(b), accept_moves=True)
    assert result['violations_after'] == 0
    assert fixed.tracks[1].points[-1] == (8, 4)
    assert topology(fixed) == topology(b)


@pytest.mark.parametrize('chain', [False, True])
def test_compact_ramps_fit_short_route_without_relaxing_gates(chain):
    """The old outside-only ramps start before the fixed endpoint here."""
    b = board()
    b.tracks[0].points = [(4.4, 4), (5.6, 4)]
    b.pads[0].xy = (4.4, 4)
    b.pads[0].width = b.pads[0].height = .01
    if chain:
        b.tracks[0].points[-1] = (5, 4)
        b.tracks.append(Track(.2, 1, 'A', [(5, 4), (5.6, 4)]))
        b.pads.append(Pad('A', 1, (5.6, 4), 'RECT', .01, .01))
    original = deepcopy(b)
    p = plan(b)
    advice = next(s for s in p['manual_suggestions'] if s['object'] == 'pad:1/track:0')
    assert advice['status'] == 'computed'
    assert apply_plan(b, p)[0] == original
    fixed, result = apply_plan(b, p, accept_moves=True)
    assert result['violations_after'] == 0
    assert topology(fixed) == topology(original)
    assert fixed.tracks[0].points[0] == (4.4, 4)
    assert fixed.tracks[-1].points[-1] == (5.6, 4)
    _, selected = load_rules()
    assert clearance_move_reason(b, fixed, advice, selected) is None
    # The same candidate cannot be reused to route through foreign copper.
    fixed.pads[1].xy = (5, 3.73)
    assert clearance_move_reason(b, fixed, advice, selected)
    assert b == original
