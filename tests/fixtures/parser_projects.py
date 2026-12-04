"""Small SQLite inputs built in tests; never commit binary engineering projects."""

import json
import sqlite3


def line(net="N", x=0, layer=1):
    return ["LINE", "line", 0, net, layer, x, 0, x + 100, 0, 10, 0]


def make_project(path, pcbs=None, *, documents=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    with sqlite3.connect(path) as db:
        if not documents:
            db.execute("CREATE TABLE unrelated (id INTEGER)")
        if documents:
            db.execute(
                (
                    "CREATE TABLE documents (uuid TEXT, title TEXT, display_title TEXT, docType INTEGER, "
                    "dataStr TEXT, sort_ticket INTEGER)"
                )
            )
            for i, item in enumerate(pcbs or []):
                name, data = item[:2]
                dtype = item[2] if len(item) > 2 else 3
                data = (
                    data
                    if isinstance(data, str) or data is None
                    else "\n".join(json.dumps(r, ensure_ascii=False) for r in data)
                )
                db.execute("INSERT INTO documents VALUES (?,?,?,?,?,?)", (f"pcb-{i + 1}", name, name, dtype, data, i))
    return path
