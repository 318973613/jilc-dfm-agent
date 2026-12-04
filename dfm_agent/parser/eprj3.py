"""Conservative folder reader: only positively identified PCB documents."""

import json
from pathlib import Path

from dfm_agent.parser.common import ProjectError, legacy_board
from dfm_agent.parser.eprj2 import decode_documents


def parse_all(path, pcb=None):
    root = Path(path).expanduser()
    if not root.is_dir():
        raise ProjectError(f"EPRJ3 应是可读工程目录：{root}；请确认路径，或从编辑器导出 .eprj2")
    rows = []
    try:
        for source in sorted(root.rglob("*")):
            if not source.is_file() or source.suffix.lower() not in (".json", ".epcb", ".epcb2"):
                continue
            raw = source.read_text(encoding="utf-8-sig")
            first = next((line for line in raw.splitlines() if line.strip()), "")
            try:
                head = json.loads(first)
            except ValueError:
                head = None
            legacy = (
                isinstance(head, list)
                and head
                and (head[:2] == ["DOCTYPE", "PCB"] or head[0] in ("LINE", "ARC", "PAD", "VIA", "POLY", "STRING"))
            )
            if legacy:
                rows.append((str(source.relative_to(root)), source.stem, source.stem, raw))
            elif source.suffix.lower() in (".epcb", ".epcb2") or '"DOCHEAD"' in first:
                raise ProjectError(f"暂不支持此 EPRJ3 命名字段/分隔记录布局：{source}；请在编辑器中导出 .eprj2 后检查")
    except (OSError, UnicodeError) as exc:
        raise ProjectError(f"无法读取 EPRJ3 工程“{root}”；请检查文件读取/目录遍历权限和 UTF-8 编码") from exc
    if not rows:
        raise ProjectError("工程为空或没有可识别的 PCB 文档；请从编辑器导出包含 PCB 的 .eprj2")
    return decode_documents(rows, {}, {}, [], pcb)


def parse(path, pcb=None):
    return legacy_board(parse_all(path, pcb))
