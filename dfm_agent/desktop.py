"""Generate the desktop-client invoke sequence for a reviewed fix plan."""
import json
from dfm_agent.parser import parse
from dfm_agent.fix.planner import plan

def sequence(project):
    board = parse(project)
    actions = plan(board)
    steps = ["open-and-activate.js", "drc-before.js"]
    for n, item in enumerate(actions):
        if item.get("action") in ("increase_track_width", "increase_via_diameter"):
            steps.append(f"apply-{n}.js")
    steps += ["save.js", "drc-after.js", "gerber.js"]
    return {"project": str(project), "plan": actions, "invoke_sequence": steps,
            "status": "dry-run only; desktop invoke requires interactive client verification"}

def main(project): print(json.dumps(sequence(project), ensure_ascii=False, indent=2))
