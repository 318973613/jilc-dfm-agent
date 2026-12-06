"""Offline SARIF 2.1.0 serialization for PCB manufacturing findings."""

import os
from pathlib import Path
from urllib.parse import quote

from dfm_agent.rules.engine import load_rules


def to_sarif(report, project, rules_path=None):
    """Use invocation-directory-relative artifact URIs and one run per PCB."""
    uri = quote(Path(os.path.relpath(Path(project).expanduser().resolve(), Path.cwd())).as_posix(), safe="/.")
    entries = report.get("pcbs", [{"name": "PCB", "check": report}])
    runs = []
    for entry in entries:
        checked = entry["check"]
        _, selected = load_rules(
            rules_path,
            layers=checked["layers"],
            copper=checked["copper"],
            profile=checked["profile"],
            edge=checked["edge"],
            process=checked["process"],
        )
        definitions = {rule["id"]: rule for rule in selected}
        descriptors = {}
        results = []
        for finding in [*checked["violations"], *checked.get("heuristics", [])]:
            rule_id = finding["rule_id"]
            level = "error" if finding["severity"] == "error" else "warning"
            degrees = "threshold_degrees" in finding
            threshold_key = "threshold_degrees" if degrees else "threshold_mm"
            unit = "°" if degrees else "mm"
            threshold = finding[threshold_key]
            source = finding.get("source", "unverified")
            if rule_id not in descriptors:
                definition = definitions.get(rule_id, {})
                properties = {
                    threshold_key: definition.get("threshold_mm", threshold),
                    "source_url": definition.get("source_url", source),
                    "unit": unit,
                    "observed_thresholds": [],
                }
                descriptor = {
                    "id": rule_id,
                    "shortDescription": {"text": f"DFM 规则：{rule_id}"},
                    "defaultConfiguration": {"level": level},
                    "properties": properties,
                }
                if definition.get("note"):
                    descriptor["fullDescription"] = {"text": definition["note"]}
                if source.startswith(("https://", "http://")):
                    descriptor["helpUri"] = source
                descriptors[rule_id] = descriptor
            thresholds = descriptors[rule_id]["properties"]["observed_thresholds"]
            if threshold not in thresholds:
                thresholds.append(threshold)
            object_id = finding.get("object_id", finding["object"])
            location = {
                "physicalLocation": {"artifactLocation": {"uri": uri}},
                "logicalLocations": [
                    {"name": object_id, "fullyQualifiedName": f"{entry['name']}::{object_id}", "kind": "member"}
                ],
            }
            if finding.get("location") is not None:
                location["properties"] = {"coordinates_mm": list(finding["location"])}
            measured = finding.get("measured_degrees" if degrees else "measured_mm")
            results.append(
                {
                    "ruleId": rule_id,
                    "level": level,
                    "message": {
                        "text": (
                            f"图元 {object_id} 违反规则 {rule_id}；测量值 {measured} {unit}，阈值 {threshold} {unit}。"
                        )
                    },
                    "locations": [location],
                    "properties": dict(finding),
                }
            )
        coverage = checked.get("coverage")
        invocations = []
        if coverage is not None:
            invocations.append({
                "executionSuccessful": True,
                "toolExecutionNotifications": [] if coverage["complete"] else [{
                    "descriptor": {"id": "incomplete-coverage"},
                    "level": "warning",
                    "message": {"text": (
                        "覆盖不完整：存在未纳入几何检查的图元；"
                        "零违规不代表完整通过，请用编辑器 DRC 复核。"
                    )},
                    "properties": {"coverage": coverage},
                }],
            })
        runs.append(
            {
                "tool": {"driver": {"name": "dfm-agent", "rules": list(descriptors.values())}},
                "results": results,
                **({"invocations": invocations} if invocations else {}),
                "properties": {"pcb": entry["name"], "profile": checked["profile"], "process": checked["process"],
                               **({"coverage": coverage} if coverage is not None else {})},
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": runs,
        **({"properties": {"coverage": report["coverage"]}} if "coverage" in report else {}),
    }
