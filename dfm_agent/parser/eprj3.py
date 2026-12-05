"""Read-only reader for the folder based EasyEDA Pro ``.eprj3`` format.

An eprj3 project is an index JSON file plus one or more ``pcb/*.epcb2``
line-oriented containers.  The container grammar is shared with the V3 log
reader, so this module delegates record validation and geometry decoding to
the existing EPRU/EPRJ2 readers.  Older local fixtures containing one legacy
JSON array per file remain supported.
"""

import json
import os
import warnings
from pathlib import Path

from dfm_agent.parser.common import ProjectError, legacy_board, select_boards
from dfm_agent.parser.eprj2 import decode_documents
from dfm_agent.parser.epru import _doc_records, decode_text


def _checked_source(source, root):
    """Check containment before opening even a dangling or chained symlink."""
    try:
        resolved = source.resolve()
        if not resolved.is_relative_to(root.resolve()):
            raise ProjectError(f"拒绝读取指向工程外的符号链接：{source}；请将文件复制到工程内")
    except (OSError, RuntimeError) as exc:
        raise ProjectError(f"无法解析工程文件路径：{source}；请检查符号链接是否损坏或循环") from exc
    return resolved


def _project_files(root, suffix, recursive=True):
    """Walk without following directory links, validating paths before reads."""
    def traversal_error(exc):
        raise exc

    sources = []
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=traversal_error):
        for name in list(dirs):
            source = Path(directory) / name
            if source.is_symlink():
                _checked_source(source, root)
                dirs.remove(name)
                warnings.warn(f"跳过工程内的目录符号链接：{source}", UserWarning, stacklevel=3)
        for name in files:
            if name.endswith(suffix):
                source = Path(directory) / name
                _checked_source(source, root)
                sources.append(source)
        if not recursive:
            break
    return sorted(sources)


def _read_source(source, root):
    return _checked_source(source, root).read_text(encoding="utf-8-sig")


def _decode_container(raw, source, pcb=None):
    # The shared adapter uses ``value or 0`` for layers and ``value or {}``
    # for pad shapes. Reject falsey containers before they lose their type.
    for doc in _doc_records(raw, str(source)):
        for head, value in doc["records"]:
            if "layerId" in value and (
                isinstance(value["layerId"], bool) or not isinstance(value["layerId"], (int, float, str))
            ):
                raise ProjectError(f"{source} 图元 {head['type']} 的 layerId 字段类型错误；请重新保存工程")
            if head["type"] == "PAD":
                for key in ("hole", "defaultPad"):
                    if key in value and value[key] is not None and not isinstance(value[key], dict):
                        raise ProjectError(f"{source} 焊盘 {key} 字段必须是对象；请重新保存工程")
    return decode_text(raw, str(source), pcb)


def _index_titles(root):
    """Return ``PCB document uuid -> display title`` from the project index."""
    indexes = _project_files(root, ".eprj3", recursive=False)
    if not indexes:
        return {}
    index = indexes[0]
    try:
        data = json.loads(_read_source(index, root))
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
        for source in _project_files(root, ".json"):
            raw = _read_source(source, root)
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
    containers = _project_files(root, ".epcb2")
    if not containers:
        return []
    titles = _index_titles(root)
    boards = []
    try:
        for source in containers:
            raw = _read_source(source, root)
            if not any(line.strip() for line in raw.splitlines()):
                raise ProjectError(f"EPRJ3 PCB 容器为空：{source}；请在编辑器中保存 PCB 后重试")
            for board in _decode_container(raw, source):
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
    """Translate malformed input failures into actionable project diagnostics."""
    try:
        return _parse_all(path, pcb)
    except ProjectError:
        raise
    except (OSError, UnicodeError, RuntimeError) as exc:
        raise ProjectError(f"无法读取 EPRJ3 工程“{path}”；请检查路径、符号链接、权限和 UTF-8 编码") from exc
    except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError) as exc:
        raise ProjectError(f"EPRJ3 工程“{path}”字段类型或数值无效；请检查图元并在编辑器中重新保存") from exc


def _parse_all(path, pcb=None):
    root = Path(path).expanduser()
    # A standalone entry has no enclosing project boundary. Reject links in
    # its path rather than treating an external target as the project itself.
    if any(part.is_symlink() for part in (root, *root.absolute().parents)):
        raise ProjectError(f"拒绝通过符号链接打开 EPRJ3 工程：{root}；请使用工程内的实际路径")
    if root.is_file() and root.suffix.lower() == ".epcb2":
        try:
            boards = _decode_container(root.read_text(encoding="utf-8-sig"), root, pcb)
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
    for source in _project_files(root, ".epcb"):
        try:
            first = next((line for line in _read_source(source, root).splitlines() if line.strip()), "")
        except (OSError, UnicodeError) as exc:
            raise ProjectError(f"无法读取 EPRJ3 工程“{root}”；请检查文件读取/目录遍历权限和 UTF-8 编码") from exc
        if "DOCHEAD" in first or "||" in first:
            raise ProjectError(f"暂不支持此 EPRJ3 命名字段/分隔记录布局：{source}；请在编辑器中导出 .eprj2 后检查")
    if not rows:
        raise ProjectError("工程为空或没有可识别的 PCB 文档；请从编辑器导出包含 PCB 的 .eprj2")
    return decode_documents(rows, {}, {}, [], pcb)


def parse(path, pcb=None):
    return legacy_board(parse_all(path, pcb))
