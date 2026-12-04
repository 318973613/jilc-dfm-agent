"""Project parser dispatch."""
from pathlib import Path
from dfm_agent.parser.eprj2 import parse as parse_eprj2
from dfm_agent.parser.eprj3 import parse as parse_eprj3

def parse(path):
    p = Path(path)
    if p.is_dir() or p.suffix.lower() == ".eprj3": return parse_eprj3(p)
    if p.suffix.lower() == ".eprj2": return parse_eprj2(p)
    if p.open("rb").read(16).startswith(b"SQLite format 3"): return parse_eprj2(p)
    raise ValueError(f"unsupported project format: {p}")
