"""Generate the desktop-client invoke sequence for a reviewed fix plan."""
import json
from dfm_agent.parser import parse
from dfm_agent.fix.planner import plan

def sequence(project):
    board = parse(project)
    actions = plan(board)["actions"]
    steps = ["open-and-activate.js", "drc-before.js"]
    for item in actions:
        if item.get("action") == "widen_track":
            steps.append("apply-track.js")
        elif item.get("action") == "increase_via_diameter":
            steps.append("apply-via.js")
    steps += ["save.js", "drc-after.js", "gerber.js"]
    return {"project": str(project), "plan": actions, "invoke_sequence": steps,
            "status": "dry-run only; desktop invoke requires interactive client verification"}

def main(project): print(json.dumps(sequence(project), ensure_ascii=False, indent=2))
