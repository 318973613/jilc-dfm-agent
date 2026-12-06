"""MCP options reach real workflows and remain isolated between requests."""

import json
import os
import sqlite3
import subprocess
import sys
from functools import wraps

import pytest

from dfm_agent import mcp_server as mcp
from dfm_agent.cli import _display_values
from dfm_agent.models import Board, Track
from dfm_agent.net_identity import canonicalization, net_policy
from dfm_agent.quickstart import generate_demo
from dfm_agent.rules.castellated import castellated_policy, process_option
from dfm_agent.rules.engine import recommendation_policy, recommendation_source
from tests.test_castellated import half_hole_project  # noqa: F401
from tests.test_mcp_server import Client, value
from tests.test_net_identity import board as identity_board
from tests.test_recommend_source import board_with_ring

POLICY_TOOLS = [name for name in mcp.TOOL_MAP if name != "dfm_stats"]
RECOMMENDATION_TOOLS = [name for name in POLICY_TOOLS if name != "dfm_diff"]
PROFILE_TOOLS = [name for name in POLICY_TOOLS if name not in ("dfm_diff", "dfm_manual_guide")]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "inputs"
    root.mkdir()
    source = root / "demo.eprj2"
    generate_demo(source)
    return mcp.Server(root, tmp_path / "outputs"), source


def arguments(name, source):
    if name == "dfm_diff":
        return {"old_project": source.name, "new_project": source.name}
    args = {"project": source.name}
    if name in ("dfm_fix_apply_copy", "dfm_render_svg", "dfm_report_html"):
        suffix = {"dfm_fix_apply_copy": ".eprj2", "dfm_render_svg": ".svg", "dfm_report_html": ".html"}[name]
        args["output"] = "result" + suffix
    return args


@pytest.mark.parametrize("name", POLICY_TOOLS)
@pytest.mark.parametrize("policy", [{}, {"net_canonicalize": True}, {"recommend_source": "capability"},
                                   {"net_canonicalize": False, "recommend_source": "serviceguide"}])
def test_policies_reach_every_workflow_and_restore(project, monkeypatch, name, policy):
    server, source = project
    observed = []

    def spy(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            observed.append((canonicalization.get(), recommendation_source.get()))
            return function(*args, **kwargs)
        return wrapped

    for symbol in ("check", "plan", "apply_plan", "write_applied_actions", "build_guide",
                   "compare_projects", "render_svg", "create_report"):
        monkeypatch.setattr(mcp, symbol, spy(getattr(mcp, symbol)))
    # Incoming context must neither change omitted defaults nor leak on return.
    with net_policy(True), recommendation_policy("capability"):
        request_policy = {
            key: value for key, value in policy.items()
            if key != "recommend_source" or name != "dfm_diff"
        }
        result = server.call(name, {**arguments(name, source), **request_policy})
        assert canonicalization.get() is True
        assert recommendation_source.get() == "capability"
    assert result["isError"] is False, result
    expected = (request_policy.get("net_canonicalize", False), request_policy.get("recommend_source", "serviceguide"))
    assert observed and all(item == expected for item in observed)
    assert "strict_coverage" not in result["structuredContent"]
    assert "gate_failed" not in result["structuredContent"]


@pytest.mark.parametrize("name", PROFILE_TOOLS)
@pytest.mark.parametrize("options", [{}, {"profile": "auto", "edge": "vcut", "process": "fpc"},
                                    {"profile": "6layer", "edge": "cnc", "process": "standard"}])
def test_rule_options_and_existing_defaults(project, monkeypatch, name, options):
    server, source = project
    observed = []

    def spy(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            observed.append({key: kwargs[key] for key in ("profile", "edge", "process")})
            return function(*args, **kwargs)
        return wrapped

    for symbol in ("check", "plan", "apply_plan", "write_applied_actions", "build_guide", "create_report"):
        monkeypatch.setattr(mcp, symbol, spy(getattr(mcp, symbol)))
    result = server.call(name, {**arguments(name, source), **options})
    assert result["isError"] is False, result
    expected = options or {"profile": "auto" if name == "dfm_check" else "2layer",
                           "edge": "cnc", "process": "standard"}
    assert observed and all(item == expected for item in observed)



def test_manual_guide_preserves_cli_auto_profile_and_recommendation(project, monkeypatch):
    server, source = project
    observed = []
    build = mcp.build_guide

    def spy(*args, **kwargs):
        observed.append({key: kwargs[key] for key in ("profile", "edge", "process")})
        return build(*args, **kwargs)

    monkeypatch.setattr(mcp, "build_guide", spy)
    result = server.call("dfm_manual_guide", {"project": source.name})
    assert result["isError"] is False
    assert observed and all(
        item == {"profile": "auto", "edge": "cnc", "process": "standard"} for item in observed
    )


@pytest.mark.parametrize("complete", [True, False])
@pytest.mark.parametrize("multi", [True, False])
def test_strict_coverage_marks_gate_without_tool_error(project, monkeypatch, complete, multi):
    server, source = project
    boards = [Board() for _ in range(2 if multi else 1)]
    if not complete:
        boards[-1].parser_info = {"unknown_primitives": {"UNSUPPORTED": 1}}
    monkeypatch.setattr(mcp, "parse_all", lambda path: boards)
    baseline = server.call("dfm_check", {"project": source.name})
    disabled = server.call("dfm_check", {"project": source.name, "strict_coverage": False})
    assert baseline == disabled
    result = server.call("dfm_check", {"project": source.name, "strict_coverage": True})
    assert result["isError"] is False
    data = result["structuredContent"]
    assert data["gate_failed"] is (not complete)
    assert data["coverage"]["complete"] is complete
    if multi:
        assert [p["check"]["gate_failed"] for p in data["pcbs"]] == [False, not complete]


def test_stdio_real_strategy_effects_and_default_recovery(tmp_path):
    identity = tmp_path / "identity.json"
    identity_board().to_json(identity)
    ring = tmp_path / "ring.json"
    board_with_ring(.22).to_json(ring)
    original = identity.read_bytes(), ring.read_bytes()
    client = Client(tmp_path, tmp_path / "outputs")
    try:
        client.initialize()
        base = value(client.call("dfm_check", project=identity.name))
        assert base["violations"]
        assert not value(client.call("dfm_check", project=identity.name, net_canonicalize=True))["violations"]
        assert value(client.call("dfm_check", project=identity.name)) == base
        base = value(client.call("dfm_check", project=ring.name, profile="4layer"))
        assert base["violations"]
        assert not value(client.call("dfm_check", project=ring.name, profile="4layer",
                                     recommend_source="capability"))["violations"]
        assert value(client.call("dfm_check", project=ring.name, profile="4layer")) == base
    finally:
        client.close()
    assert original == (identity.read_bytes(), ring.read_bytes())


@pytest.mark.parametrize("name,key,bad", [(name, key, bad) for name in POLICY_TOOLS for key, bad in
    (("net_canonicalize", "true"), ("net_canonicalize", 1))] +
    [(name, key, bad) for name in RECOMMENDATION_TOOLS for key, bad in
    (("recommend_source", "other"), ("recommend_source", None))])
def test_invalid_policy_is_rpc_error(project, name, key, bad):
    server, source = project
    with pytest.raises(mcp.RpcError) as error:
        server.call(name, {**arguments(name, source), key: bad})
    assert error.value.code == -32602
    assert not server.output_dir.exists()


@pytest.mark.parametrize("bad", ["false", 0, None, []])
def test_strict_coverage_requires_boolean(project, bad):
    server, source = project
    with pytest.raises(mcp.RpcError) as error:
        server.call("dfm_check", {"project": source.name, "strict_coverage": bad})
    assert error.value.code == -32602


def test_schema_matches_defaults_and_tool_boundaries():
    for name in POLICY_TOOLS:
        schema = mcp.TOOL_MAP[name]["inputSchema"]
        props = schema["properties"]
        policy_props = {**props, **schema.get("patternProperties", {})}
        net_schema = policy_props.get("net_canonicalize", policy_props.get("^net_canonicalize$"))
        assert net_schema == {"type": "boolean", "default": False}
        if name in RECOMMENDATION_TOOLS:
            recommend_schema = policy_props.get("recommend_source", policy_props.get("^recommend_source$"))
            assert recommend_schema["default"] == "serviceguide"
            assert recommend_schema["enum"] == ["serviceguide", "capability"]
        else:
            assert "recommend_source" not in props
        assert ("strict_coverage" in props) is (name == "dfm_check")
        if name in PROFILE_TOOLS:
            assert props["profile"]["default"] == ("auto" if name == "dfm_check" else "2layer")
            assert props["edge"]["default"] == "cnc"
            assert props["process"]["default"] == "standard"
        elif name == "dfm_manual_guide":
            assert "profile" not in props and "edge" not in props and "process" not in props
        assert "net_canonicalize" not in schema["required"]
        assert not set(("recommend_source", "strict_coverage")) & set(schema["required"])
    assert set(mcp.TOOL_MAP["dfm_stats"]["inputSchema"]["properties"]) == {"project"}
    diff = mcp.TOOL_MAP["dfm_diff"]["inputSchema"]
    assert set(diff["properties"]) == {"old_project", "new_project", "pcb", "format"}
    assert "^net_canonicalize$" in diff["patternProperties"]
    guide = mcp.TOOL_MAP["dfm_manual_guide"]["inputSchema"]
    assert "^net_canonicalize$" in guide["patternProperties"]
    assert "^recommend_source$" in guide["patternProperties"]


def test_policy_restored_after_tool_failure(project, monkeypatch):
    server, source = project

    def fail(*args, **kwargs):
        assert canonicalization.get() is True
        assert recommendation_source.get() == "capability"
        raise ValueError("deliberate failure")

    monkeypatch.setattr(mcp, "check", fail)
    with net_policy(False), recommendation_policy("serviceguide"):
        result = server.call("dfm_check", {"project": source.name, "net_canonicalize": True,
                                           "recommend_source": "capability"})
        assert result["isError"] is True
        assert canonicalization.get() is False
        assert recommendation_source.get() == "serviceguide"


@pytest.mark.parametrize("name", POLICY_TOOLS)
@pytest.mark.parametrize("enabled", [False, True])
def test_castellated_policy_reaches_workflows_and_restores(project, monkeypatch, name, enabled):
    server, source = project
    observed = []

    def spy(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            observed.append(process_option.get())
            return function(*args, **kwargs)
        return wrapped

    for symbol in ("check", "plan", "apply_plan", "write_applied_actions", "build_guide",
                   "compare_projects", "create_report"):
        monkeypatch.setattr(mcp, symbol, spy(getattr(mcp, symbol)))
    options = {"process_option": "castellated"} if enabled else {}
    with castellated_policy(not enabled):
        result = server.call(name, {**arguments(name, source), **options})
        assert process_option.get() is (not enabled)
    assert result["isError"] is False, result
    assert observed and all(item is enabled for item in observed)


@pytest.mark.parametrize("name", POLICY_TOOLS)
@pytest.mark.parametrize("bad", [None, True, [], "standard", "CASTELLATED"])
def test_invalid_process_option_is_rpc_error(project, name, bad):
    server, source = project
    with pytest.raises(mcp.RpcError) as error:
        server.call(name, {**arguments(name, source), "process_option": bad})
    assert error.value.code == -32602
    assert not server.output_dir.exists()


def test_castellated_policy_restores_after_failure(project, monkeypatch):
    server, source = project

    def fail(*args, **kwargs):
        assert process_option.get() is True
        raise ValueError("deliberate failure")

    monkeypatch.setattr(mcp, "check", fail)
    with castellated_policy(False):
        result = server.call("dfm_check", {"project": source.name, "process_option": "castellated"})
        assert result["isError"] is True
        assert process_option.get() is False


def test_stdio_native_half_hole_workflows_and_recovery(half_hole_project, tmp_path):  # noqa: F811
    source = tmp_path / "inputs" / half_hole_project.name
    source.parent.mkdir()
    half_hole_project.rename(source)
    original = source.read_bytes()
    client = Client(source.parent, tmp_path / "outputs")
    try:
        client.initialize()
        tools = client.request("tools/list")["result"]["tools"]
        for tool in tools:
            schema = tool["inputSchema"]
            props = {**schema["properties"], **schema.get("patternProperties", {})}
            spec = props.get("process_option", props.get("^process_option$"))
            assert bool(spec) is (tool["name"] != "dfm_stats")
            if spec:
                assert spec["enum"] == ["castellated"]
                assert "process_option" not in schema["required"]
        base = value(client.call("dfm_check", project=source.name))
        options = {"project": source.name, "process_option": "castellated"}
        checked = value(client.call("dfm_check", **options))
        assert [v["rule_id"] for v in checked["violations"]] == ["castellated_hole_review"]
        limit = value(client.call("dfm_check", **options, tier="limit"))
        assert limit["violations"] == checked["violations"]
        fixed = value(client.call("dfm_fix_plan", **options))
        assert fixed["verification"]["remaining_violations"] == checked["violations"]
        copied = value(client.call("dfm_fix_apply_copy", **options, output="copy.eprj2"))
        assert copied["violations_before"] == copied["violations_after"] == 1
        assert copied["desktop_verified"] is False
        assert copied["output"] == str(tmp_path / "outputs" / "copy.eprj2")
        rechecked = value(client.call("dfm_check", project="copy.eprj2", process_option="castellated"))
        assert rechecked["violations"] == checked["violations"]
        guide = value(client.call("dfm_manual_guide", **options))
        assert guide["pcbs"][0]["items"][0]["rule_id"] == "castellated_hole_review"
        diff = value(client.call("dfm_diff", old_project=source.name, new_project="copy.eprj2",
                                 process_option="castellated"))
        assert diff["counts"] == {"added": 0, "resolved": 0, "persisting": 1}
        assert diff["persisting"][0]["rule_id"] == "castellated_hole_review"
        for tool, filename in (("dfm_render_svg", "half.svg"), ("dfm_report_html", "half.html")):
            rendered = value(client.call(tool, **options, output=filename))
            document = (tmp_path / "outputs" / filename).read_text()
            assert rendered["bytes"] > 0
            assert "castellated_hole_review" in document or "半孔专用工艺复核" in document
        for enabled in ({}, {"process_option": "castellated"}):
            for tier in ("all", "limit"):
                vcut = value(client.call("dfm_check", project=source.name, edge="vcut", tier=tier, **enabled))
                conflict = next(v for v in vcut["violations"] if v["rule_id"] == "castellated_requires_cnc")
                assert conflict["severity"] == "error"
            guide = value(client.call("dfm_manual_guide", project=source.name, edge="vcut", **enabled))
            assert guide["pcbs"][0]["edge"] == "vcut"
            assert "castellated_requires_cnc" in guide["pcbs"][0]["summary"]["categories"]
        assert value(client.call("dfm_check", project=source.name)) == base
    finally:
        client.close()
    assert source.read_bytes() == original


@pytest.mark.parametrize("bad", [None, True, [], "laser", "CNC"])
def test_manual_guide_rejects_invalid_edge(project, bad):
    server, source = project
    with pytest.raises(mcp.RpcError) as error:
        server.call("dfm_manual_guide", {"project": source.name, "edge": bad})
    assert error.value.code == -32602


def test_check_default_profile_matches_cli_auto_and_explicit_override(tmp_path):
    source = tmp_path / "four-layer.json"
    Board(tracks=[Track(.1016, layer, "N", [(0, y), (10, y)])
                  for y, layer in enumerate((1, 2, 15, 16))]).to_json(source)
    server = mcp.Server(tmp_path, tmp_path / "outputs")
    auto = server.call("dfm_check", {"project": source.name})["structuredContent"]
    explicit = server.call("dfm_check", {"project": source.name, "profile": "2layer"})["structuredContent"]
    assert auto["profile"] == "4layer"
    assert auto["profile_source"] == "auto(检测到4层)"
    assert explicit["profile"] == "2layer" and explicit["profile_source"] == "user"
    assert not any(v["rule_id"] == "min_track_width" for v in auto["violations"])
    assert any(v["rule_id"] == "min_track_width" for v in explicit["violations"])


@pytest.mark.parametrize("name,key,bad", [
    (name, "profile_compare", bad)
    for name in ("dfm_check", "dfm_manual_guide", "dfm_report_html")
    for bad in (None, True, 1, [], {}, "", "FPC", "standard")
] + [("dfm_manual_guide", "as_is", bad) for bad in (None, 0, 1, "true", [], {})]
  + [("dfm_manual_guide", "writer_audit", bad) for bad in (None, True, 1, [], {}, "", "\x00")])
def test_new_options_strict_validation(project, name, key, bad):
    server, source = project
    with pytest.raises(mcp.RpcError) as error:
        server.call(name, {**arguments(name, source), key: bad})
    assert error.value.code == -32602
    assert not server.output_dir.exists()


def cli_json(*args):
    result = subprocess.run([sys.executable, "-m", "dfm_agent", *map(str, args)],
                            capture_output=True, text=True, check=True,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return json.loads(result.stdout)


def test_stdio_profile_hints_comparisons_cards_and_recovery(tmp_path):
    from tests.test_guide_copper_cards import fixture
    from tests.test_guide_hole_cards import OUTLINE, pad

    board = fixture()
    board.pads.append(pad())
    board.board_outline = OUTLINE
    source = tmp_path / "FPC-input.json"
    board.to_json(source)
    original = source.read_bytes()
    client = Client(tmp_path, tmp_path / "outputs")
    try:
        client.initialize()
        tools = {t["name"]: t for t in client.request("tools/list")["result"]["tools"]}
        for name in ("dfm_check", "dfm_manual_guide", "dfm_report_html"):
            schema = tools[name]["inputSchema"]
            props = {**schema["properties"], **schema.get("patternProperties", {})}
            assert props.get("profile_compare", props.get("^profile_compare$"))["enum"] == ["fpc"]
        base = value(client.call("dfm_check", project=source.name))
        assert _display_values(base["profile_hint"]) == cli_json("check", source)["profile_hint"]
        compared = value(client.call("dfm_check", project=source.name, profile_compare="fpc"))
        expected = cli_json("check", source, "--profile-compare", "fpc")
        assert _display_values(compared["profile_hint"]) == expected["profile_hint"]
        assert all("rows" in c for c in compared["profile_hint"]["comparisons"])
        limited = value(client.call("dfm_check", project=source.name, profile_compare="fpc", tier="limit"))
        assert limited["profile_hint"] == compared["profile_hint"]
        assert value(client.call("dfm_check", project=source.name)) == base
        guide = value(client.call("dfm_manual_guide", project=source.name, as_is=True, profile_compare="fpc"))
        assert guide == cli_json("guide", source, "--as-is", "--profile-compare", "fpc", "--format", "json")
        pcb = guide["pcbs"][0]
        assert pcb["state"] == "input_check"
        assert pcb["hole_card_count"] > 0 and pcb["copper_card_count"] > 0
        assert pcb["hole_card_count"] == len(pcb["hole_cards"])
        assert pcb["copper_card_count"] == len(pcb["copper_cards"])
        md = client.call("dfm_manual_guide", project=source.name, as_is=True, format="md")["result"]
        assert "profile_hint" in md["content"][0]["text"]
        assert md["structuredContent"]["pcbs"][0]["hole_cards"] == pcb["hole_cards"]
        assert value(client.call("dfm_manual_guide", project=source.name))["pcbs"][0]["state"] == "fix_simulation"
        for args in ({"as_is": "true"}, {"profile_compare": "standard"},
                     {"writer_audit": "audit.json"}, {"as_is": True, "accept_moves": True}):
            assert client.call("dfm_manual_guide", project=source.name, **args)["error"]["code"] == -32602
    finally:
        client.close()
    assert source.read_bytes() == original
    assert not (tmp_path / "outputs").exists()


def test_stdio_writer_audit_attribution_and_rejection(tmp_path):
    from tests.test_guide_hole_cards import OUTLINE, pad

    source = tmp_path / "copy.json"
    Board(pads=[pad()], board_outline=OUTLINE).to_json(source)
    audit_path = tmp_path / "audit.json"
    audit = {"writeback": {"output": str(source), "manual_actions": [
        {"rule_id": "min_pth_annular_ring", "target": "pad:0", "reason": "shared footprint rejected"}
    ]}}
    audit_path.write_text(json.dumps(audit))
    client = Client(tmp_path, tmp_path / "outputs")
    try:
        client.initialize()
        base = value(client.call("dfm_manual_guide", project=source.name, as_is=True))
        result = value(client.call("dfm_manual_guide", project=source.name, as_is=True, writer_audit=audit_path.name))
        assert result == cli_json("guide", source, "--as-is", "--writer-audit", audit_path, "--format", "json")
        pcb = result["pcbs"][0]
        assert "shared footprint rejected" in json.dumps(pcb)
        assert pcb["total"] == base["total"]
        assert [i["original_violation"] for i in pcb["items"]] == [
            i["original_violation"] for i in base["pcbs"][0]["items"]]
        for invalid in (None, [], {}, {"pcbs": []}, {"pcbs": [{"check": None}]},
                        {"writeback": {"output": str(tmp_path / "other.json")}},
                        {"writeback": {"output": str(source), "manual_actions": [None]}}):
            audit_path.write_text(json.dumps(invalid))
            assert client.call("dfm_manual_guide", project=source.name, as_is=True,
                               writer_audit=audit_path.name)["error"]["code"] == -32602
        for path in ("../audit.json", "missing.json"):
            assert client.call("dfm_manual_guide", project=source.name, as_is=True,
                               writer_audit=path)["error"]["code"] == -32602
        assert value(client.call("dfm_manual_guide", project=source.name, as_is=True)) == base
    finally:
        client.close()



def test_writer_audit_multi_pcb_selection(project):
    server, source = project
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO documents SELECT 'second', docType, '第二块', dataStr FROM documents")
    entry = {"writeback": {"output": str(source), "manual_actions": []}}
    audit = source.parent / "audit.json"
    audit.write_text(json.dumps({"pcbs": [{"check": entry}, {"check": entry}]}))
    args = {"project": source.name, "as_is": True, "writer_audit": audit.name, "pcb": "2"}
    result = server.call("dfm_manual_guide", args)
    assert result["isError"] is False
    assert result["structuredContent"] == cli_json(
        "guide", source, "--as-is", "--writer-audit", audit, "--pcb", "2", "--format", "json")
    assert result["structuredContent"]["pcbs"][0]["pcb_index"] == 2
    audit.write_text(json.dumps({"pcbs": [{"check": entry}]}))
    with pytest.raises(mcp.RpcError) as error:
        server.call("dfm_manual_guide", args)
    assert error.value.code == -32602
    assert not server.output_dir.exists()


def test_profile_compare_report_reuses_renderer(project):
    server, source = project
    result = server.call("dfm_report_html", {"project": source.name, "output": "compare.html",
                                             "profile_compare": "fpc"})
    assert result["isError"] is False
    assert "profile_hint" in (server.output_dir / "compare.html").read_text()
