from pathlib import Path
import sqlite3

from dfm_agent.desktop import sequence


def test_dry_run_sequence_files_and_action_mapping(tmp_path):
    root = Path(__file__).parents[1]
    project = tmp_path / "probe.eprj2"
    with sqlite3.connect(project) as db:
        db.execute("CREATE TABLE documents (docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES (3, ?)", ('["LINE","id",0,"N",1,0,0,100,0,2]\n',))
    result = sequence(project)
    steps = result["invoke_sequence"]
    assert steps[:2] == ["open-and-activate.js", "drc-before.js"]
    assert steps[-3:] == ["save.js", "drc-after.js", "gerber.js"]
    assert all((root / "scripts" / "desktop" / step).is_file() for step in steps)
    for action in result["plan"]:
        name = {"widen_track": "apply-track.js", "increase_via_diameter": "apply-via.js"}.get(action["action"])
        if name:
            assert name in steps
            assert (root / "scripts" / "desktop" / name).is_file()
        else:
            assert not any(step in ("apply-track.js", "apply-via.js") for step in steps)
