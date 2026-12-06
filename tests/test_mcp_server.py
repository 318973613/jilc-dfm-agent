"""Real stdio subprocess integration, protocol recovery and filesystem boundaries."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

import pytest

from dfm_agent.fix import plan
from dfm_agent.mcp_server import MAX_MESSAGE_BYTES, PROTOCOL_VERSION, Server
from dfm_agent.models import Board
from dfm_agent.parser import parse_all
from dfm_agent.quickstart import generate_demo, generate_demo_eprj3
from dfm_agent.rules.engine import check
from tests.test_parser_eprj3 import make_eprj3_dfm_fixture
from tests.test_writer_eprj2 import make_mixed_project
from tests.test_writer_epro2 import make_project as make_epro2

ROOT = Path(__file__).resolve().parents[1]
BAD_BOARD = ROOT / "tests/fixtures/bad_board.json"


class Client:
    def __init__(self, root, output):
        self.process = subprocess.Popen(
            [sys.executable, "-m", "dfm_agent.mcp_server", "--root", str(root), "--output-dir", str(output)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.messages = Queue()
        self.sequence = 0

        def read():
            for line in self.process.stdout:
                self.messages.put(line)
            self.messages.put(None)

        self.reader = Thread(target=read, daemon=True)
        self.reader.start()

    def send(self, message):
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
        self.process.stdin.flush()

    def receive(self):
        try:
            line = self.messages.get(timeout=10)
        except Empty:
            pytest.fail("MCP did not flush a response within 10 seconds")
        assert line is not None, "MCP exited before replying"
        return json.loads(line)

    def request(self, method, params=None):
        self.sequence += 1
        self.send(
            {
                "jsonrpc": "2.0",
                "id": self.sequence,
                "method": method,
                **({"params": params} if params is not None else {}),
            }
        )
        result = self.receive()
        assert result["jsonrpc"] == "2.0" and result["id"] == self.sequence
        return result

    def initialize(self, version=PROTOCOL_VERSION):
        reply = self.request(
            "initialize",
            {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}},
        )
        assert reply["result"]["protocolVersion"] == PROTOCOL_VERSION
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return reply["result"]

    def call(self, name, **arguments):
        return self.request("tools/call", {"name": name, "arguments": arguments})

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            pytest.fail("MCP did not exit on stdin EOF")
        stderr = self.process.stderr.read().decode()
        self.reader.join(timeout=2)
        assert self.process.returncode == 0, stderr
        assert stderr == "", stderr
        assert self.messages.get(timeout=2) is None, "unsolicited stdout message"
        self.process.stdout.close()
        self.process.stderr.close()


@pytest.fixture
def session(tmp_path):
    root = tmp_path / "inputs"
    root.mkdir()
    board = root / "坏板.json"
    shutil.copyfile(BAD_BOARD, board)
    output = tmp_path / "outputs"
    client = Client(root, output)
    yield client, root, output, board
    client.close()


def value(reply):
    result = reply["result"]
    assert result["isError"] is False, result
    data = json.loads(result["content"][0]["text"])
    assert data == result["structuredContent"]
    return data


def rejected(reply):
    result = reply["result"]
    assert result["isError"] is True
    assert result["content"][0]["type"] == "text"
    return result["content"][0]["text"]


def test_initialize_list_check_bad_board(session):
    client, root, output, board = session
    before = board.read_bytes()
    init = client.initialize()
    assert init["capabilities"] == {"tools": {"listChanged": False}}
    assert init["serverInfo"]["name"] == "dfm-agent"
    assert init["serverInfo"]["version"] == "0.4.0"
    tools = client.request("tools/list")["result"]["tools"]
    assert len(tools) == 8
    assert {t["name"] for t in tools} == {
        "dfm_stats",
        "dfm_check",
        "dfm_diff",
        "dfm_fix_plan",
        "dfm_fix_apply_copy",
        "dfm_manual_guide",
        "dfm_render_svg",
        "dfm_report_html",
    }
    for tool in tools:
        assert tool["inputSchema"]["additionalProperties"] is False
        assert tool["annotations"]["destructiveHint"] is False
        if tool["name"] == "dfm_fix_apply_copy":
            assert tool["inputSchema"]["required"] == ["project", "output"]
            assert tool["annotations"]["readOnlyHint"] is False
            assert tool["annotations"]["idempotentHint"] is False
        if tool["name"] == "dfm_manual_guide":
            schema = tool["inputSchema"]
            assert schema["required"] == ["project"]
            assert set(schema["properties"]) == {"project", "pcb", "accept_moves", "format"}
            assert schema["properties"]["accept_moves"]["type"] == "boolean"
            assert schema["properties"]["accept_moves"]["default"] is False
            assert schema["properties"]["format"]["default"] == "json"
            assert tool["annotations"]["readOnlyHint"] is True
            assert tool["annotations"]["idempotentHint"] is True
        if tool["name"] == "dfm_diff":
            schema = tool["inputSchema"]
            assert schema["required"] == ["old_project", "new_project"]
            assert set(schema["properties"]) == {"old_project", "new_project", "pcb", "format"}
            assert schema["properties"]["format"]["enum"] == ["json", "md"]
            assert schema["properties"]["format"]["default"] == "json"
            assert tool["annotations"]["readOnlyHint"] is True
            assert tool["annotations"]["idempotentHint"] is True
    result = value(client.call("dfm_check", project=board.name, profile="2layer", edge="cnc"))
    expected = json.loads(json.dumps(check(Board.from_json(board), profile="2layer", edge="cnc")))
    expected["tier_counts"] = {
        tier: sum(v["tier"] == tier for v in expected["violations"])
        for tier in ("below_limit", "below_recommended")
    }
    expected["coverage"] = {"complete": True, "unsupported": {}, "affected_rules": []}
    assert result == expected
    assert result["units"] == "mm"
    findings = {v["rule_id"]: v for v in result["violations"]}
    assert {"min_track_width", "min_clearance", "min_via_annular_ring"} <= findings.keys()
    assert findings["min_track_width"]["measured_mm"] == pytest.approx(0.08)
    assert board.read_bytes() == before
    assert not output.exists()


def project_sha(path):
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    return {str(p.relative_to(path.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def test_diff_demo_repair_summary_and_read_only(session):
    client, root, output, _ = session
    source = generate_demo(root / "demo.eprj2")
    source_before = project_sha(source)
    client.initialize()
    repaired = value(client.call("dfm_fix_apply_copy", project=source.name, output="fixed.eprj2"))
    fixed_project = Path(repaired["output"])
    fixed_before = project_sha(fixed_project)
    root_entries = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
    output_entries = sorted(str(p.relative_to(output)) for p in output.rglob("*"))

    report = value(client.call("dfm_diff", old_project=source.name, new_project=fixed_project.name))
    assert report["counts"] == {"added": 0, "resolved": 2, "persisting": 2}
    assert project_sha(source) == source_before
    assert project_sha(fixed_project) == fixed_before
    assert sorted(str(p.relative_to(root)) for p in root.rglob("*")) == root_entries
    assert sorted(str(p.relative_to(output)) for p in output.rglob("*")) == output_entries

    markdown = client.call("dfm_diff", old_project=source.name,
                           new_project=fixed_project.name, format="md")["result"]
    assert markdown["isError"] is False
    assert markdown["structuredContent"] == report
    assert "新增 0，已解决 2，仍存在 2" in markdown["content"][0]["text"]
    assert project_sha(source) == source_before
    assert project_sha(fixed_project) == fixed_before


@pytest.mark.parametrize("generator,suffix", [(generate_demo, ".eprj2"), (generate_demo_eprj3, ".eprj3")])
def test_manual_guide_demo_json_markdown_and_read_only(session, generator, suffix):
    client, root, output, _ = session
    source = generator(root / ("demo" + suffix))
    before = project_sha(source)
    entries = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
    client.initialize()
    data = value(client.call("dfm_manual_guide", project=source.name))
    assert data["source"] == str(source)
    assert data["total"] == 2 and len(data["pcbs"]) == 1
    guide = data["pcbs"][0]
    assert guide["violations_before"] == 4 and guide["total"] == 2
    assert guide["summary"]["categories"] == {"copper_to_board_edge": 1, "drill_to_board_edge": 1}
    assert sum(row["count"] for row in guide["summary"]["workload_order"]) == 2
    assert all(item["objects"] and item["manual_steps"] for item in guide["items"])
    assert value(client.call("dfm_manual_guide", project=source.name, format="json",
                             pcb="1", accept_moves=False)) == data
    md = client.call("dfm_manual_guide", project=source.name, format="md")["result"]
    assert md["isError"] is False and md["structuredContent"] == data
    assert "# 人工修复清单" in md["content"][0]["text"]
    assert "## 按类别汇总" in md["content"][0]["text"]
    assert "已人工确认" not in md["content"][0]["text"]
    accepted = value(client.call("dfm_manual_guide", project=source.name, accept_moves=True))
    assert accepted["total"] == 0
    assert "找不到 PCB" in rejected(client.call("dfm_manual_guide", project=source.name, pcb="99"))
    assert project_sha(source) == before
    assert sorted(str(p.relative_to(root)) for p in root.rglob("*")) == entries
    assert not output.exists()


def test_manual_guide_multiple_pcbs_and_selection(session):
    client, root, _, _ = session
    source = generate_demo(root / "multi.eprj2")
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO documents SELECT 'second', docType, '第二块', dataStr FROM documents")
    before = project_sha(source)
    client.initialize()
    data = value(client.call("dfm_manual_guide", project=source.name))
    assert data["total"] == 4 and len(data["pcbs"]) == 2
    by_name = value(client.call("dfm_manual_guide", project=source.name, pcb="第二块"))
    assert by_name["total"] == 2 and by_name["pcbs"][0]["pcb"] == "第二块"
    assert value(client.call("dfm_manual_guide", project=source.name, pcb="2")) == by_name
    assert project_sha(source) == before


def test_manual_guide_board_json(session):
    client, _, output, board = session
    before = project_sha(board)
    client.initialize()
    data = value(client.call("dfm_manual_guide", project=board.name, pcb=board.stem))
    assert data["pcbs"][0]["pcb"] == board.stem
    assert data["total"] == sum(data["pcbs"][0]["summary"]["categories"].values())
    assert project_sha(board) == before
    assert not output.exists()


@pytest.mark.parametrize("arguments", [
    {"accept_moves": []}, {"accept_moves": "true"}, {"accept_moves": 1},
    {"format": "html"}, {"pcb": 1}, {"pcb": ""}, {"output": "guide.md"},
    {"profile": "2layer"},
])
def test_manual_guide_invalid_arguments(session, arguments):
    client, _, output, board = session
    client.initialize()
    reply = client.call("dfm_manual_guide", project=board.name, **arguments)
    assert reply["error"]["code"] == -32602
    assert not output.exists()


@pytest.mark.parametrize("profile", ["2layer", "4layer", "6layer"])
@pytest.mark.parametrize("edge", ["cnc", "vcut"])
def test_profiles_and_dry_run(session, profile, edge):
    client, _, output, board = session
    client.initialize()
    before = board.read_bytes()
    checked = value(client.call("dfm_check", project=str(board), profile=profile, edge=edge))
    assert checked["profile"] == profile and checked["edge"] == edge
    fixed = value(client.call("dfm_fix_plan", project=str(board), profile=profile, edge=edge))
    assert fixed["dry_run"] is True
    assert fixed["manual_suggestions"] == fixed["plan"]["manual_suggestions"]
    assert fixed["manual_suggestions"]
    assert fixed["verification"]["violations_before"] == len(checked["violations"])
    assert fixed["verification"]["network_unchanged"] is True
    assert fixed["verification"]["violations_after"] <= fixed["verification"]["violations_before"]
    assert board.read_bytes() == before and not output.exists()


def test_stats_and_new_output_files(session):
    client, _, output, board = session
    client.initialize()
    before = board.read_bytes()
    assert value(client.call("dfm_stats", project=board.name))["counts"]["tracks"] == 3
    svg = value(client.call("dfm_render_svg", project=board.name, output="图/board.svg"))
    assert Path(svg["output"]).is_relative_to(output)
    assert ET.parse(svg["output"]).getroot().tag == "{http://www.w3.org/2000/svg}svg"
    html = value(client.call("dfm_report_html", project=board.name, output="report.html", edge="vcut"))
    document = Path(html["output"]).read_text(encoding="utf-8")
    assert "<html" in document and "<svg" in document and "vcut" in document
    assert "未执行 BOM 检查" in document
    assert html["bytes"] == Path(html["output"]).stat().st_size
    rejected(client.call("dfm_report_html", project=board.name, output="report.html"))
    assert Path(html["output"]).read_text(encoding="utf-8") == document
    assert board.read_bytes() == before


@pytest.mark.parametrize("path", ["../outside.json", "missing.json", "../inputs/坏板.json"])
def test_bad_input_paths(session, tmp_path, path):
    client, _, output, _ = session
    shutil.copyfile(BAD_BOARD, tmp_path / "outside.json")
    client.initialize()
    rejected(client.call("dfm_check", project=path))
    rejected(client.call("dfm_check", project=str(tmp_path / "outside.json")))
    assert not output.exists()


@pytest.mark.parametrize("tool", ["dfm_stats", "dfm_check", "dfm_fix_plan"])
def test_read_tools_resolve_output_relative_and_absolute_paths(session, tool):
    client, _, output, board = session
    output.mkdir()
    copied = output / "子目录" / board.name
    copied.parent.mkdir()
    shutil.copyfile(board, copied)
    client.initialize()
    expected = value(client.call(tool, project=board.name))
    assert value(client.call(tool, project=str(copied.relative_to(output)))) == expected
    assert value(client.call(tool, project=str(copied))) == expected


def test_input_path_root_precedes_output_and_only_missing_paths_fall_back(session):
    client, _, output, board = session
    output.mkdir()
    copied = output / board.name
    copied.write_text("{broken", encoding="utf-8")
    client.initialize()
    assert value(client.call("dfm_stats", project=board.name))["counts"]["tracks"] == 3
    shutil.copyfile(board, copied)
    board.write_text("{broken", encoding="utf-8")
    assert "JSONDecodeError" in rejected(client.call("dfm_stats", project=board.name))


def test_missing_relative_input_lists_both_attempts_in_chinese(session):
    client, root, output, _ = session
    client.initialize()
    message = rejected(client.call("dfm_check", project="不存在.eprj3"))
    assert "未找到输入路径，已尝试：" in message
    assert str(root / "不存在.eprj3") in message
    assert str(output / "不存在.eprj3") in message
    assert message.index(str(root)) < message.index(str(output))
    assert not output.exists()


@pytest.mark.parametrize("base", ["root", "output"])
@pytest.mark.parametrize("dangling", [False, True])
def test_input_fallback_rejects_links(session, tmp_path, base, dangling):
    client, root, output, board = session
    output.mkdir()
    target = tmp_path / "outside.json" if dangling else board
    symlink(target, (root if base == "root" else output) / "linked.json")
    if base == "root":
        shutil.copyfile(board, output / "linked.json")
    client.initialize()
    assert "symbolic links/junctions" in rejected(client.call("dfm_check", project="linked.json"))


def test_input_fallback_rejects_replaced_output_directory(session, tmp_path):
    client, _, output, board = session
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    shutil.copyfile(board, elsewhere / board.name)
    client.initialize()
    # Ensure startup has completed before replacing the configured directory.
    symlink(elsewhere, output, target_is_directory=True)
    assert "symbolic links/junctions" in rejected(client.call("dfm_check", project=str(output / board.name)))
    assert "symbolic links/junctions" in rejected(client.call("dfm_check", project="missing.json"))


def test_output_project_members_still_reject_links(session):
    client, _, output, board = session
    folder = output / "copy.eprj3"
    folder.mkdir(parents=True)
    symlink(board, folder / "pcb.json")
    client.initialize()
    assert "symbolic links/junctions" in rejected(client.call("dfm_check", project=folder.name))


@pytest.mark.parametrize("base", ["root", "output"])
def test_plain_directory_hints_unique_eprj3_without_running_it(session, base):
    client, root, output, _ = session
    parent = (root if base == "root" else output) / "普通目录"
    parent.mkdir(parents=True)
    child = make_eprj3_dfm_fixture(parent / "工程.eprj3")
    (parent / "ignored.eprj3").write_text("not a directory", encoding="utf-8")
    before = snapshot(parent)
    client.initialize()
    message = rejected(client.call("dfm_check", project=parent.name))
    assert "发现唯一的 .eprj3 子目录，请使用：" in message
    assert str(child) in message
    assert snapshot(parent) == before
    assert value(client.call("dfm_stats", project=str(child)))["units"] == "mm"


@pytest.mark.parametrize("count", [0, 2])
def test_plain_directory_does_not_hint_without_unique_eprj3(session, count):
    client, root, _, _ = session
    parent = root / "ordinary"
    parent.mkdir()
    for index in range(count):
        (parent / f"project{index}.eprj3").mkdir()
    client.initialize()
    message = rejected(client.call("dfm_check", project=parent.name))
    assert "input directory must be an .eprj3 project" in message
    assert "请使用" not in message


@pytest.mark.parametrize("destination", ["../escape.svg", "wrong.eprj2", "wrong.json", "../outputs/a.svg"])
def test_bad_output_paths(session, destination):
    client, _, output, board = session
    client.initialize()
    rejected(client.call("dfm_render_svg", project=board.name, output=destination))
    rejected(client.call("dfm_report_html", project=board.name, output=str(board)))
    assert not output.exists()


def test_absolute_output_escape_and_hardlink(session, tmp_path):
    client, _, output, board = session
    client.initialize()
    victim = tmp_path / "original.svg"
    victim.write_bytes(b"original")
    rejected(client.call("dfm_render_svg", project=board.name, output=str(victim)))
    output.mkdir()
    os.link(board, output / "linked.svg")
    before = board.read_bytes()
    rejected(client.call("dfm_render_svg", project=board.name, output="linked.svg"))
    assert board.read_bytes() == before and victim.read_bytes() == b"original"


def symlink(target, link, **kwargs):
    try:
        link.symlink_to(target, **kwargs)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this platform")


def test_input_symlink_and_folder_member(session, tmp_path):
    client, root, _, board = session
    outside = tmp_path / "outside.json"
    shutil.copyfile(board, outside)
    symlink(outside, root / "linked.json")
    client.initialize()
    rejected(client.call("dfm_check", project="linked.json"))
    folder = root / "project.eprj3"
    folder.mkdir()
    symlink(outside, folder / "pcb.json")
    rejected(client.call("dfm_check", project=folder.name))


def test_output_symlink_escape_and_dangling_link(session, tmp_path):
    client, _, output, board = session
    output.mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    symlink(elsewhere, output / "escape", target_is_directory=True)
    symlink(elsewhere / "missing.svg", output / "dangling.svg")
    client.initialize()
    rejected(client.call("dfm_render_svg", project=board.name, output="escape/file.svg"))
    rejected(client.call("dfm_render_svg", project=board.name, output="dangling.svg"))
    assert not list(elsewhere.iterdir())
    # Replacing the configured directory after startup must not bypass checks.
    (output / "escape").unlink()
    (output / "dangling.svg").unlink()
    output.rmdir()
    symlink(elsewhere, output, target_is_directory=True)
    rejected(client.call("dfm_render_svg", project=board.name, output="file.svg"))
    assert not list(elsewhere.iterdir())


def test_cannot_write_inside_input_folder(session):
    client, root, output, _ = session
    # A folder without an extension cannot be used to disguise a project.
    disguised = root / "project"
    disguised.mkdir()
    client.initialize()
    rejected(client.call("dfm_check", project=str(disguised)))
    # Even a separately configured output directory may not enter an .eprj3.
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dfm_agent.mcp_server",
            "--root",
            str(root),
            "--output-dir",
            str(root / "project.eprj3" / "reports"),
        ],
        input=b"",
        capture_output=True,
        cwd=ROOT,
        timeout=10,
    )
    assert result.returncode == 2 and not result.stdout
    assert b".eprj3" in result.stderr
    assert not output.exists()


def test_project_formats(session):
    client, root, _, _ = session
    database = root / "board.eprj2"
    record = json.dumps(["LINE", "id", 0, "N", 1, 0, 0, 20, 0, 3, 0])
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE documents (docType INTEGER, dataStr TEXT)")
        db.execute("INSERT INTO documents VALUES (3, ?)", (record,))
    before = database.read_bytes()
    folder = root / "board.eprj3"
    folder.mkdir()
    (folder / "pcb.json").write_text(record + "\n")
    client.initialize()
    for source in (database, folder):
        assert value(client.call("dfm_stats", project=str(source)))["counts"]["tracks"] == 1
    assert database.read_bytes() == before


def test_invalid_requests_and_recovery(session):
    client, _, output, board = session
    assert client.request("tools/list")["error"]["code"] == -32000
    assert client.request("ping")["result"] == {}
    assert client.request("initialize", {})["error"]["code"] == -32602
    client.initialize(version="2099-01-01")  # Advertise the implemented version, never echo unknown versions.
    assert client.request("initialize", {})["error"]["code"] == -32600
    assert client.request("missing")["error"]["code"] == -32601
    assert client.call("missing")["error"]["code"] == -32602
    for args in (
        {},
        {"project": board.name, "profile": "8layer"},
        {"project": board.name, "edge": "bad"},
        {"project": board.name, "unknown": 1},
        {"project": 123},
        {"project": ""},
        {"project": "\x00"},
    ):
        assert client.request("tools/call", {"name": "dfm_check", "arguments": args})["error"]["code"] == -32602
    for message, code in (
        ([], -32600),
        ({"jsonrpc": "1.0", "id": 88, "method": "ping"}, -32600),
        ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600),
    ):
        client.send(message)
        assert client.receive()["error"]["code"] == code
    client.process.stdin.write(b'{broken\n\xff\n{"bad":NaN}\n')
    client.process.stdin.flush()
    for _ in range(3):
        assert client.receive()["error"]["code"] == -32700
    client.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 20}})
    client.send(
        {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "dfm_render_svg", "arguments": {"project": board.name, "output": "unasked.svg"}},
        }
    )
    assert client.request("ping")["result"] == {}  # No notification responses or side effects.
    assert not output.exists()
    assert value(client.call("dfm_stats", project=board.name))["units"] == "mm"


def test_large_message_and_parser_errors_recover(session):
    client, root, _, board = session
    client.initialize()
    client.process.stdin.write(b" " * (MAX_MESSAGE_BYTES + 1) + b"\n")
    client.process.stdin.flush()
    assert client.receive()["error"]["code"] == -32700
    invalid = root / "invalid.json"
    invalid.write_text("{broken", encoding="utf-8")
    rejected(client.call("dfm_check", project=invalid.name))
    assert value(client.call("dfm_stats", project=board.name))["units"] == "mm"


def snapshot(path):
    if path.is_file():
        return path.read_bytes()
    return {str(p.relative_to(path)): p.read_bytes() for p in path.rglob("*") if p.is_file()}


@pytest.mark.parametrize("suffix", [".eprj2", ".epro2", ".eprj3"])
def test_fix_apply_copy_formats_and_disk_recheck(session, suffix):
    client, root, output, _ = session
    source = root / ("原工程" + suffix)
    if suffix == ".eprj2":
        make_mixed_project(source)
    elif suffix == ".epro2":
        make_epro2(source)  # Two PCB documents must both be repaired.
    else:
        make_eprj3_dfm_fixture(source)
    original = snapshot(source)
    client.initialize()
    result = value(
        client.call("dfm_fix_apply_copy", project=source.name, output="新副本" + suffix, profile="4layer", edge="vcut")
    )
    destination = Path(result["output"])
    assert destination == output / ("新副本" + suffix)
    assert result["desktop_verified"] is False
    assert result["profile"] == "4layer" and result["edge"] == "vcut"
    expected_suggestions = [
        {**s, "pcb_index": index}
        for index, board in enumerate(parse_all(source), 1)
        for s in plan(
            board, profile="4layer", edge="vcut"
        )["manual_suggestions"]
    ]
    assert result["manual_suggestions"] == expected_suggestions
    assert result["applied_actions"]
    if suffix != ".epro2":
        assert result["manual_actions"]
    if suffix == ".eprj2":
        assert any("封装" in a.get("reason", "") for a in result["manual_actions"])
        assert all(a["action"] != "increase_pad_size" for a in result["applied_actions"])
    if suffix == ".epro2":
        assert {a["pcb_index"] for a in result["applied_actions"]} == {1, 2}
    for key, path in (("violations_before", source), ("violations_after", destination)):
        assert result[key] == sum(len(check(b, profile="4layer", edge="vcut")["violations"]) for b in parse_all(path))
    assert result["violations_after"] < result["violations_before"]
    assert snapshot(source) == original
    saved = snapshot(destination)
    server = Server(root, output)
    assert server.input_path(destination.name) == destination
    assert server.input_path(str(destination)) == destination
    # The multi-PCB .epro2 fixture uses parse_all above; read tools use parse().
    if suffix != ".epro2":
        rechecked = value(client.call("dfm_check", project=destination.name, profile="4layer", edge="vcut"))
        assert rechecked == value(client.call("dfm_check", project=str(destination), profile="4layer", edge="vcut"))
        assert len(rechecked["violations"]) == result["violations_after"]
    rejected(client.call("dfm_fix_apply_copy", project=source.name, output=str(destination)))
    assert snapshot(destination) == saved
    assert not list(output.glob(".dfm-mcp-*"))


def test_fix_apply_copy_all_unmappable_is_manual(session):
    client, root, output, _ = session
    source = make_mixed_project(root / "manual.eprj2", native_violations=False)
    original = snapshot(source)
    client.initialize()
    result = value(client.call("dfm_fix_apply_copy", project=source.name, output="manual.eprj2"))
    assert result["output"] is None and result["applied_actions"] == []
    assert result["manual_actions"]
    assert result["violations_before"] == result["violations_after"] > 0
    assert not (output / "manual.eprj2").exists()
    assert snapshot(source) == original


def test_fix_apply_copy_path_boundaries(session, tmp_path):
    client, root, output, board = session
    source = make_mixed_project(root / "input.eprj2")
    original = snapshot(source)
    client.initialize()
    rejected(client.call("dfm_fix_apply_copy", project=board.name, output="unsupported.json"))
    for target in (str(source), str(root / "nested/copy.eprj2"), "../escape.eprj2", "wrong.epro2"):
        rejected(client.call("dfm_fix_apply_copy", project=source.name, output=target))
    assert not output.exists()
    # Configure a broad output root so the input-directory guard is exercised.
    server = Server(root, tmp_path)
    for target in (source, root / "nested/copy.eprj2"):
        assert server.call("dfm_fix_apply_copy", {"project": str(source), "output": str(target)})["isError"]
    folder = make_eprj3_dfm_fixture(root / "input.eprj3")
    assert server.call("dfm_fix_apply_copy", {"project": str(folder), "output": str(folder / "nested/copy.eprj3")})[
        "isError"
    ]
    output.mkdir()
    os.link(source, output / "hard.eprj2")
    rejected(client.call("dfm_fix_apply_copy", project=source.name, output="hard.eprj2"))
    symlink(tmp_path / "absent", output / "dangling.eprj2")
    rejected(client.call("dfm_fix_apply_copy", project=source.name, output="dangling.eprj2"))
    assert snapshot(source) == original
    assert not (root / "nested").exists()


def test_fix_apply_copy_publish_race_preserves_existing(tmp_path, monkeypatch):
    import dfm_agent.mcp_server as mcp

    root = tmp_path / "inputs"
    root.mkdir()
    source = make_mixed_project(root / "input.eprj2")
    server = Server(root, tmp_path / "outputs")
    destination = server.output_dir / "copy.eprj2"
    writer = mcp.write_applied_actions

    def introduce_target(*args, **kwargs):
        result = writer(*args, **kwargs)
        destination.write_bytes(b"concurrent output")
        return result

    monkeypatch.setattr(mcp, "write_applied_actions", introduce_target)
    assert server.call("dfm_fix_apply_copy", {"project": str(source), "output": destination.name})["isError"]
    assert destination.read_bytes() == b"concurrent output"
    assert list(server.output_dir.iterdir()) == [destination]
