"""Validate the SARIF key-field JSON Schema locally, without downloads or extras."""

import json
import subprocess
import sys
import zipfile

import pytest

from dfm_agent.models import Board, Track
from dfm_agent.rules.engine import check
from dfm_agent.sarif import to_sarif


def _object(required, **properties):
    return {"type": "object", "required": required.split(), "properties": properties}


def _array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


TEXT = _object("text", text={"type": "string", "minLength": 1})
LEVEL = {"enum": ["error", "warning"]}
LOCATION = _object(
    "physicalLocation logicalLocations",
    physicalLocation=_object("artifactLocation", artifactLocation=_object("uri", uri={"type": "string"})),
    logicalLocations=_array(_object("name fullyQualifiedName", name={"type": "string"}), 1),
    properties=_object("coordinates_mm", coordinates_mm=_array({"type": "number"}, 2)),
)
RULE = _object(
    "id shortDescription properties",
    id={"type": "string"},
    shortDescription=TEXT,
    properties=_object("source_url unit observed_thresholds", source_url={"type": "string"}),
)
RESULT = _object(
    "ruleId level message locations",
    ruleId={"type": "string"},
    level=LEVEL,
    message=TEXT,
    locations=_array(LOCATION, 1),
)
SCHEMA = _object(
    "$schema version runs",
    version={"const": "2.1.0"},
    runs=_array(
        _object(
            "tool results",
            tool=_object("driver", driver=_object("name rules", name={"const": "dfm-agent"}, rules=_array(RULE))),
            results=_array(RESULT),
        ),
        1,
    ),
)


def validate(value, schema):
    """Evaluate only the JSON Schema keywords used by this key-field schema."""
    types = {"object": dict, "array": list, "string": str, "number": (int, float)}
    if "type" in schema:
        assert isinstance(value, types[schema["type"]])
    if "const" in schema:
        assert value == schema["const"]
    if "enum" in schema:
        assert value in schema["enum"]
    for key in schema.get("required", []):
        assert key in value
    for key, child in schema.get("properties", {}).items():
        if key in value:
            validate(value[key], child)
    if "items" in schema:
        assert len(value) >= schema.get("minItems", 0)
        for item in value:
            validate(item, schema["items"])
    if "minLength" in schema:
        assert len(value) >= schema["minLength"]


def invoke(project, *args):
    completed = subprocess.run(
        [sys.executable, "-m", "dfm_agent", "check", str(project), "--format", "sarif", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    document = json.loads(completed.stdout)
    validate(document, SCHEMA)
    return document


@pytest.mark.parametrize("process,threshold", [("standard", 0.127), ("fpc", 0.1016)])
def test_cli_schema_threshold_source_and_relative_uri(tmp_path, monkeypatch, process, threshold):
    # Exercise a relative path containing spaces, Chinese characters and URI punctuation.
    project = tmp_path / "电源 #1.json"
    board = Board(tracks=[Track(0.05, 1, "N", [(1, 2), (4, 2)])])
    board.to_json(project)
    document = invoke(project, "--process", process)
    run = document["runs"][0]
    checked = check(board, process=process)
    assert len(run["results"]) == len(checked["violations"])
    result = run["results"][0]
    assert result["ruleId"] == "min_track_width"
    assert result["level"] == ("error" if process == "standard" else "warning")  # FPC 未配置加工极限
    assert "违反规则" in result["message"]["text"]
    location = result["locations"][0]
    uri = location["physicalLocation"]["artifactLocation"]["uri"]
    assert not uri.startswith(("/", "file:"))
    assert uri.endswith("%E7%94%B5%E6%BA%90%20%231.json")
    assert location["logicalLocations"][0]["name"] == "track:0"
    assert location["properties"]["coordinates_mm"] == [1, 2]
    assert "region" not in location["physicalLocation"]
    rule = next(r for r in run["tool"]["driver"]["rules"] if r["id"] == result["ruleId"])
    assert rule["properties"]["threshold_mm"] == threshold
    assert rule["properties"]["source_url"] == checked["violations"][0]["source"]
    monkeypatch.chdir(tmp_path)
    relative = to_sarif(checked, project.name)
    assert relative["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == (
        "%E7%94%B5%E6%BA%90%20%231.json"
    )


def test_empty_run_and_schema_rejects_missing_fields(tmp_path):
    project = tmp_path / "empty.json"
    Board().to_json(project)
    document = invoke(project)
    assert document["runs"][0]["results"] == []
    del document["runs"][0]["tool"]["driver"]["rules"]
    with pytest.raises(AssertionError):
        validate(document, SCHEMA)
    for key in RESULT["required"]:
        result = {
            "ruleId": "test",
            "level": "error",
            "message": {"text": "违规"},
            "locations": [
                {
                    "physicalLocation": {"artifactLocation": {"uri": "pcb.eprj3"}},
                    "logicalLocations": [{"name": "track:0", "fullyQualifiedName": "PCB::track:0"}],
                }
            ],
        }
        del result[key]
        with pytest.raises(AssertionError):
            validate(result, RESULT)


def test_multi_pcb_error_warning_and_missing_coordinates(tmp_path):
    project = tmp_path / "multi.epro2"
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("project.json", json.dumps({"pcbs": {"a": "电源", "b": "控制"}}))
        for uid in ("a", "b"):
            rows = [["DOCTYPE", "PCB", "1.8"], ["LINE", "track", 0, "N", 1, 0, 0, 100, 0, 3, 0]]
            archive.writestr(f"PCB/{uid}.epcb", "\n".join(json.dumps(row) for row in rows))
    document = invoke(project)
    assert len(document["runs"]) == 2
    names = [run["results"][0]["locations"][0]["logicalLocations"][0]["fullyQualifiedName"] for run in document["runs"]]
    assert names == ["电源::track:0", "控制::track:0"]
    checked = check(Board())
    checked["violations"] = [
        {
            "rule_id": "outside_board",
            "severity": "error",
            "object": "track:0",
            "location": None,
            "threshold_mm": 0,
            "measured_mm": -1,
            "source": "board_outline",
        }
    ]
    converted = to_sarif(checked, project)
    validate(converted, SCHEMA)
    result = converted["runs"][0]["results"][0]
    assert result["level"] == "error"
    assert "properties" not in result["locations"][0]


def test_optional_heuristics_keep_degrees(tmp_path):
    project = tmp_path / "acute.json"
    Board(tracks=[Track(0.2, 1, "N", [(0, 0), (3, 0)]), Track(0.2, 1, "N", [(0, 0), (3, 3)])]).to_json(project)
    assert invoke(project)["runs"][0]["results"] == []
    run = invoke(project, "--heuristics")["runs"][0]
    assert len(run["results"]) == 1
    assert run["results"][0]["level"] == "warning"
    assert "°" in run["results"][0]["message"]["text"]
    assert run["tool"]["driver"]["rules"][0]["properties"]["threshold_degrees"] == 90
