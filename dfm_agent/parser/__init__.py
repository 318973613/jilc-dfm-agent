"""Read-only project dispatch and independent PCB selection."""

import zipfile
from pathlib import Path

from dfm_agent.parser.common import ProjectError, legacy_board
from dfm_agent.parser.eprj2 import parse as parse_eprj2  # noqa: F401 -- public compatibility export
from dfm_agent.parser.eprj3 import parse as parse_eprj3  # noqa: F401 -- public compatibility export


def parse_all(path, pcb=None):
    p = Path(path).expanduser()
    if not p.exists():
        raise ProjectError(f"工程路径不存在：{p}；请检查文件名，中文或含空格的路径请用引号包围")
    if p.suffix.lower() == ".epru":
        from dfm_agent.parser.epru import parse_file_all as reader
    elif p.is_dir() or p.suffix.lower() in (".eprj3", ".epcb2"):
        from dfm_agent.parser.eprj3 import parse_all as reader
    else:
        try:
            with p.open("rb") as stream:
                header = stream.read(256)
                sqlite = header.startswith(b"SQLite format 3\x00")
        except OSError as exc:
            raise ProjectError(f"无法读取工程：{p}；请检查路径和读取权限") from exc
        if not sqlite and not zipfile.is_zipfile(p) and b"DOCHEAD" in header and b"||" in header:
            from dfm_agent.parser.archive import unsupported_log

            raise unsupported_log()
        if not sqlite and (zipfile.is_zipfile(p) or p.suffix.lower() in (".epro", ".epro2")):
            from dfm_agent.parser.archive import parse_all as reader
        else:
            from dfm_agent.parser.eprj2 import parse_all as reader
    return reader(p, pcb)


def parse(path, pcb=None):
    return legacy_board(parse_all(path, pcb))
