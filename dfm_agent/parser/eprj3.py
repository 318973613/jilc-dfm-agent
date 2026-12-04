"""Read-only reader for the folder based EasyEDA Pro ``.eprj3`` format.

An eprj3 project is an index JSON file plus one or more ``pcb/*.epcb2``
line-oriented containers.  The container grammar is shared with the V3 log
reader, so this module delegates record validation and geometry decoding to
the existing EPRU/EPRJ2 readers.  Older local fixtures containing one legacy
JSON array per file remain supported.
"""

import json
from pathlib import Path

from dfm_agent.parser.common import ProjectError, legacy_board, select_boards
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.parser.epru import decode_text


def _index_titles(root):
    """Return ``PCB document uuid -> display title`` from the project index."""
    indexes = sorted(root.glob("*.eprj3"))
    if not indexes:
        return {}
    index = indexes[0]
    try:
        data = json.loads(index.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise ProjectError(f"无法读取 EPRJ3 工程索引“{index}”；请检查 UTF-8 JSON") from exc
    if not isinstance(data, dict) or data.get("format") not in (None, "folder"):
        raise ProjectError(f"EPRJ3 工程索引“{index}”格式不受支持；请使用编辑器重新保存")
    profile = data.get("profile")
    pcbs = profile.get("pcbs", {}) if isinstance(profile, dict) else {}
    if not isinstance(pcbs, dict):
        return {}
    titles = {}
    for key, value in pcbs.items():
        if not isinstance(value, dict):
            continue
        uid = str(value.get("uuid") or key)
        title = value.get("title") or value.get("name")
        if title:
            titles[uid] = str(title)
    return titles


def _legacy_rows(root):
    """Read the pre-container JSON/array fixtures used by older projects."""
    rows = []
    try:
        for source in sorted(root.rglob("*.json")):
            raw = source.read_text(encoding="utf-8-sig")
            first = next((line for line in raw.splitlines() if line.strip()), "")
            try:
                head = json.loads(first)
            except (ValueError, TypeError, RecursionError):
                head = None
            legacy = isinstance(head, list) and head and (
                head[:2] == ["DOCTYPE", "PCB"] or head[0] in ("LINE", "ARC", "PAD", "VIA", "POLY", "STRING")
            )
            if legacy:
                rows.append((str(source.relative_to(root)), source.stem, source.stem, raw))
            elif first and '"DOCHEAD"' in first:
                raise ProjectError(f"暂不支持此 EPRJ3 命名字段/分隔记录布局：{source}；请在编辑器中导出 .eprj2 后检查")
    except (OSError, UnicodeError) as exc:
        raise ProjectError(f"无法读取 EPRJ3 工程“{root}”；请检查文件读取/目录遍历权限和 UTF-8 编码") from exc
    return rows


def _modern_boards(root):
    """Decode all PCB containers below an eprj3 folder."""
    containers = sorted(root.rglob("*.epcb2"))
    if not containers:
        return []
    titles = _index_titles(root)
    boards = []
    try:
        for source in containers:
            raw = source.read_text(encoding="utf-8-sig")
            if not any(line.strip() for line in raw.splitlines()):
                raise ProjectError(f"EPRJ3 PCB 容器为空：{source}；请在编辑器中保存 PCB 后重试")
            for board in decode_text(raw, str(source)):
                if board.pcb_id in titles:
                    board.pcb_name = titles[board.pcb_id]
                boards.append(board)
    except ProjectError:
        raise
    except (OSError, UnicodeError) as exc:
        raise ProjectError(f"无法读取 EPRJ3 PCB 容器“{root}”；请检查文件权限和 UTF-8 编码") from exc
    for index, board in enumerate(boards, 1):
        board.pcb_index = index
    return boards


def parse_all(path, pcb=None):
    root = Path(path).expanduser()
    if root.is_file() and root.suffix.lower() == ".epcb2":
        try:
            boards = decode_text(root.read_text(encoding="utf-8-sig"), str(root), pcb)
        except ProjectError:
            raise
        except (OSError, UnicodeError) as exc:
            raise ProjectError(f"无法读取 EPRJ3 PCB 容器“{root}”；请检查文件权限和 UTF-8 编码") from exc
        for index, board in enumerate(boards, 1):
            board.pcb_index = index
        return boards
    if root.is_file() and root.suffix.lower() == ".eprj3":
        root = root.parent
    if not root.is_dir():
        raise ProjectError(f"EPRJ3 应是可读工程目录：{root}；请确认路径，或从编辑器导出 .eprj2")
    modern = _modern_boards(root)
    if modern:
        return select_boards(modern, pcb)
    rows = _legacy_rows(root)
    for source in sorted(root.rglob("*.epcb")):
        try:
            first = next((line for line in source.read_text(encoding="utf-8-sig").splitlines() if line.strip()), "")
        except (OSError, UnicodeError) as exc:
            raise ProjectError(f"无法读取 EPRJ3 工程“{root}”；请检查文件读取/目录遍历权限和 UTF-8 编码") from exc
        if "DOCHEAD" in first or "||" in first:
            raise ProjectError(f"暂不支持此 EPRJ3 命名字段/分隔记录布局：{source}；请在编辑器中导出 .eprj2 后检查")
    if not rows:
        raise ProjectError("工程为空或没有可识别的 PCB 文档；请从编辑器导出包含 PCB 的 .eprj2")
    return decode_documents(rows, {}, {}, [], pcb)


def parse(path, pcb=None):
    return legacy_board(parse_all(path, pcb))
