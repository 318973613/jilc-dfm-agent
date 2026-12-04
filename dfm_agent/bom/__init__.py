"""BOM extraction and local snapshot checks."""

import csv
import json
import re
import sqlite3
from pathlib import Path


def _value(row, *keys):
    low = {str(k).lower(): v for k, v in row.items()}
    for k in keys:
        v = low.get(k.lower())
        if v not in (None, ""):
            return v


def _row_objects(db, table):
    try:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(f'SELECT * FROM "{table}"')]
    except sqlite3.Error:
        return []


def extract_project(path):
    """Extract placed PCB instances, then enrich them from library device attributes."""
    with sqlite3.connect(str(path)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        devices = {}
        if "attributes" in tables:
            for key, value, uuid in db.execute("SELECT key,value,device_uuid FROM attributes"):
                devices.setdefault(str(uuid), {})[str(key)] = value
        comps = []
        pcb_refs = []
        if "documents" in tables:
            for (data,) in db.execute("SELECT dataStr FROM documents WHERE docType=3"):
                instances = {}
                for line in (data or "").splitlines():
                    try:
                        rec = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(rec, list) or not rec:
                        continue
                    if rec[0] == "COMPONENT" and len(rec) > 7 and isinstance(rec[7], dict):
                        instances[str(rec[1])] = {"attrs": dict(rec[7])}
                    elif rec[0] == "ATTR" and len(rec) > 7:
                        inst = instances.get(str(rec[3]))
                        if inst is not None:
                            inst["attrs"][str(rec[7])] = rec[8]
                for inst in instances.values():
                    attrs = inst["attrs"]
                    ref = attrs.get("Designator")
                    if not ref:
                        continue
                    pcb_refs.append(str(ref))
                    lib = devices.get(str(attrs.get("Device", "")), {})

                    def pick(*keys, attrs=attrs, lib=lib):
                        for source in (attrs, lib):
                            val = _value(source, *keys)
                            if val not in (None, ""):
                                return val

                    package = pick("Supplier Footprint", "Footprint")
                    if package and re.fullmatch(r"[0-9a-fA-F]{32}", str(package)):
                        package = None  # Library UUID is not a human-readable package name.
                    comps.append(
                        {
                            "reference": str(ref),
                            "value": pick("Value", "LCSC Part Name", "Manufacturer Part"),
                            "package": package,
                            "lcsc_part": pick("Supplier Part", "LCSC Part", "LCSC Part Number"),
                            "manufacturer_part": pick("Manufacturer Part"),
                            "quantity": 1,
                            "source_table": "documents",
                        }
                    )
    uniq = {c["reference"]: c for c in comps}
    return {
        "schema_version": 1,
        "source": str(path),
        "is_sample": False,
        "components": list(uniq.values()),
        "pcb_references": sorted(set(pcb_refs), key=str),
        "unmatched_pcb_references": sorted(set(pcb_refs) - set(uniq), key=str),
        "extraction_note": "Best-effort SQLite field mapping; null means field was absent or unsupported.",
    }


def check(bom, snapshot_path, rules_path=None):
    if isinstance(bom, (str, Path)):
        p = Path(bom)
        if p.suffix.lower() == ".json":
            bom = json.loads(p.read_text(encoding="utf-8"))
        else:
            bom = extract_project(p)
    cfg = Path(rules_path) if rules_path else Path(__file__).with_name("rules.json")
    rules = json.loads(cfg.read_text(encoding="utf-8"))
    with open(snapshot_path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    parts = {r.get("lcsc_part", "").strip().upper(): r for r in rows if r.get("lcsc_part", "").strip()}
    violations = []

    def add(rule, c, **extra):
        violations.append(
            {
                "rule_id": "bom_" + rule,
                "severity": "warning",
                "object": c.get("reference"),
                "message": extra.pop("message", rule.replace("_", " ")),
                **extra,
            }
        )

    for c in bom.get("components", []):
        part = (c.get("lcsc_part") or "").strip().upper()
        qty = int(c.get("quantity") or 1)
        if not part:
            add("missing_part_number", c, message="缺少嘉立创/立创商城编号")
            continue
        snap = parts.get(part)
        if snap is None:
            add("part_not_found", c, lcsc_part=part, message="编号不在本地快照中")
            continue
        try:
            stock = int(float(snap.get("stock", "0")))
        except (ValueError, TypeError):
            stock = 0
        if stock == 0:
            add("zero_stock", c, lcsc_part=part, stock=stock, quantity=qty, message="快照库存为0")
        elif stock < qty:
            add("low_stock", c, lcsc_part=part, stock=stock, quantity=qty, message="快照库存低于需求数量")
        if snap.get("basic_or_extended", "").strip().lower() in ("extended", "扩展", "扩展件"):
            add(
                "extended_part",
                c,
                lcsc_part=part,
                fee_cny=rules.get("extended_smt_fee_cny"),
                fee_source=rules.get("fee_source"),
                message="扩展件可能产生贴片附加费用",
            )
        bp = (c.get("package") or "").strip().lower()
        sp = (snap.get("package") or "").strip().lower()
        if bp and sp and bp != sp:
            add(
                "package_mismatch",
                c,
                lcsc_part=part,
                bom_package=c.get("package"),
                snapshot_package=snap.get("package"),
                message="封装与快照不一致",
            )
    return {
        "units": "件",
        "snapshot": str(snapshot_path),
        "is_sample": any(r.get("is_sample", "").lower() == "true" for r in rows),
        "violations": violations,
    }
