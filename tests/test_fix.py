from pathlib import Path
from dfm_agent.models import Board, Track, Via
from dfm_agent.fix import plan, apply_plan
from dfm_agent.rules.engine import check


def test_track_widen_passes_gate():
    b=Board(tracks=[Track(.08,1,"A",[(0,0),(1,0)])])
    p=plan(b); fixed,r=apply_plan(b,p)
    assert fixed.tracks[0].width == .127
    assert r["actions"][0]["status"] == "applied"


def test_too_close_track_is_manual_review():
    b=Board(tracks=[Track(.08,1,"A",[(0,0),(1,0)]),Track(.2,1,"B",[(0,.22),(1,.22)])])
    p=plan(b)
    assert p["actions"][0]["action"] == "manual_review"


def test_via_ring_fixed_net_preserved():
    b=Board(vias=[Via(.3,.46,"VCC",(2,2))])
    fixed,r=apply_plan(b,plan(b))
    assert fixed.vias[0].diameter == .5
    assert fixed.vias[0].net == "VCC" and r["network_unchanged"]
    assert not check(fixed)["violations"]


def test_bad_fixture_has_auto_and_manual_findings():
    b=Board.from_json(Path(__file__).parent/"fixtures/bad_board.json")
    assert check(b)["violations"]
    _,r=apply_plan(b,plan(b))
    assert r["violations_after"] < r["violations_before"]
    assert any(a["status"] == "manual_review" for a in r["actions"])
