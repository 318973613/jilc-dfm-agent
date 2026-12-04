"""Read legacy ZIP exports in memory; never extract untrusted member paths."""

import json
import zipfile
import zlib

from dfm_agent.parser.common import ProjectError
from dfm_agent.parser.eprj2 import decode_documents, records

EXPORT_HELP = (
    "请在嘉立创EDA专业版打开/导入工程，在文件菜单导出/另存为旧版 "
    "EPRJ2（.eprj2，包含 PCB 和本地封装库）；若当前版本没有此选项，"
    "请使用兼容的 2.x 编辑器转换。勿仅修改扩展名"
)
MAX_MEMBER = 128 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024


def unsupported_log():
    return ProjectError("暂不支持 V3 .epru/.epro2 工程日志（DOCHEAD/||，非 EPRJ2 数组格式）；" + EXPORT_HELP)


def _sections(text, name):
    """Some 2.x PCB exports prepend instance-local FOOTPRINT documents."""
    sections = []
    for r in records(text, name):
        if r[0] == "DOCTYPE":
            if len(r) < 2 or r[1] not in ("PCB", "FOOTPRINT"):
                raise ProjectError(f"{name} 包含不支持的文档类型；{EXPORT_HELP}")
            sections.append((r[1], []))
        if not sections:
            raise ProjectError(f"{name} 缺少 DOCTYPE 文档头；{EXPORT_HELP}")
        sections[-1][1].append(r)
    return sections


def _text(rs):
    return "\n".join(json.dumps(r, ensure_ascii=False) for r in rs)


def parse_all(path, pcb=None):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ProjectError(f"ZIP 中有重名成员，不能可靠选择文档；{EXPORT_HELP}")
            consumed = 0

            def read(name):
                nonlocal consumed
                info = archive.getinfo(name)
                consumed += info.file_size
                if info.file_size > MAX_MEMBER or consumed > MAX_TOTAL:
                    raise ProjectError(f"工程包文档解压大小超限；{EXPORT_HELP}")
                return archive.read(info).decode("utf-8-sig")

            # EPRJ3/V3 is a ZIP containing project2.json and one or more
            # object-record logs. Decode those observed key/value records via
            # the V3 adapter; do not confuse them with legacy array documents.
            if "project2.json" in names:
                from dfm_agent.parser.epru import decode_text

                project = json.loads(read("project2.json"))
                if not isinstance(project, dict):
                    raise ProjectError(f"project2.json 结构错误；{EXPORT_HELP}")
                logs = [n for n in names if n.lower().endswith(".epru")]
                if len(logs) != 1:
                    raise ProjectError(f"V3 工程应包含一个 .epru 文档日志，实际为 {len(logs)} 个；{EXPORT_HELP}")
                return decode_text(read(logs[0]), logs[0], pcb=pcb)
            if any(n.lower().endswith(".epru") for n in names):
                raise unsupported_log()
            if "project.json" not in names:
                raise ProjectError(f"ZIP 缺少 project.json，不是受支持的旧版工程包；{EXPORT_HELP}")
            meta = json.loads(read("project.json"))
            if not isinstance(meta, dict) or not isinstance(meta.get("pcbs"), dict):
                raise ProjectError(f"project.json 缺少有效 pcbs 映射；{EXPORT_HELP}")
            devices = meta.get("devices", {})
            if not isinstance(devices, dict):
                raise ProjectError(f"project.json devices 结构错误；{EXPORT_HELP}")
            device_fp = {}
            for uid, device in devices.items():
                if not isinstance(device, dict) or not isinstance(device.get("attributes", {}), dict):
                    raise ProjectError(f"器件 {uid} 属性结构错误；{EXPORT_HELP}")
                fp = device.get("attributes", {}).get("Footprint")
                if fp:
                    device_fp[str(uid)] = str(fp)
            rows, footprints, caches = [], {}, []
            for name in names:
                if name.startswith("FOOTPRINT/") and name.endswith(".efoo"):
                    uid = name[len("FOOTPRINT/") : -len(".efoo")]
                    sections = _sections(read(name), name)
                    if len(sections) != 1 or sections[0][0] != "FOOTPRINT":
                        raise ProjectError(f"{name} 封装文档结构错误；{EXPORT_HELP}")
                    footprints[uid] = _text(sections[0][1])
            for uid, title in meta["pcbs"].items():
                name = f"PCB/{uid}.epcb"
                if name not in names:
                    raise ProjectError(f"工程包缺少 PCB 文档 {name}；{EXPORT_HELP}")
                pcb_sections = []
                for kind, rs in _sections(read(name), name):
                    if kind == "FOOTPRINT":
                        head = next((r[1] for r in rs if r[0] == "HEAD" and len(r) > 1), None)
                        if not isinstance(head, dict) or not isinstance(head.get("uuid"), str):
                            raise ProjectError(f"{name} 内嵌封装缺少 HEAD.uuid；{EXPORT_HELP}")
                        footprints[head["uuid"]] = _text(rs)
                    else:
                        pcb_sections.append(rs)
                if len(pcb_sections) != 1:
                    raise ProjectError(f"{name} 应包含一个 PCB 文档；{EXPORT_HELP}")
                rs = pcb_sections[0]
                # POURED in legacy exports is the same 10 mil cache layout.
                poured = [r for r in rs if r[0] == "POURED"]
                if poured:
                    caches.append((str(uid) + "_archive", _text(poured)))
                rows.append((str(uid), title, title, _text([r for r in rs if r[0] != "POURED"])))
            if not rows:
                raise ProjectError(f"工程没有 PCB 文档；{EXPORT_HELP}")
    except ProjectError:
        raise
    except (
        OSError,
        zipfile.BadZipFile,
        RuntimeError,
        NotImplementedError,
        UnicodeError,
        ValueError,
        KeyError,
        TypeError,
        RecursionError,
        EOFError,
        zlib.error,
    ) as exc:
        raise ProjectError(f"工程 ZIP 损坏、加密、编码或元数据结构不兼容：{exc}；{EXPORT_HELP}") from exc
    return decode_documents(rows, footprints, device_fp, caches, pcb=pcb)
