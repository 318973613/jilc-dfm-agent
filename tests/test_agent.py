import json
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from dfm_agent.agent.client import TOOLS, VENDORS, OpenAIClient
from dfm_agent.agent.runner import run
from dfm_agent.models import Board


class Fake:
    key = "x"
    api = "chat"
    model = "fake"

    def __init__(self):
        self.n = 0

    def post(self, p):
        self.n += 1
        if self.n == 1:
            return {
                "choices": [
                    {"message": {"tool_calls": [{"id": "1", "function": {"name": "check", "arguments": "{}"}}]}}
                ]
            }
        return {"choices": [{"message": {"content": "# 模型报告\n规则结果来自工具。"}}]}


def test_tool_cycle(tmp_path):
    b = Board.from_json("tests/fixtures/bad_board.json")
    c = Fake()
    path, text = run(b, "检查", "bad_board.json", c, tmp_path)
    assert c.n == 2 and "模型报告" in text and path.exists()


def test_offline_template(tmp_path):
    b = Board.from_json("tests/fixtures/bad_board.json")
    c = OpenAIClient(api_key="")
    _, t = run(b, "检查", "bad_board.json", c, tmp_path)
    assert "违规" in t and "修复计划摘要" in t


def test_client_sends_configurable_user_agent(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self):
            return b'{"ok":true}'

    def fake_urlopen(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        seen["timeout"] = timeout
        return Response()

    monkeypatch.setenv("DFM_USER_AGENT", "test-agent/9")
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert OpenAIClient(api_key="x").post({}) == {"ok": True}
    assert seen["ua"] == "test-agent/9"


def test_responses_function_call_output_cycle(tmp_path):
    class ResponsesFake:
        key = "x"
        api = "responses"
        model = "fake"

        def __init__(self):
            self.inputs = []

        def post(self, p):
            self.inputs.append(p["input"])
            if len(self.inputs) == 1:
                return {"output": [{"type": "function_call", "name": "check", "call_id": "call_1", "arguments": "{}"}]}
            return {
                "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": "# 报告\n违规结果已核对。"}]}
                ]
            }

    c = ResponsesFake()
    b = Board.from_json("tests/fixtures/bad_board.json")
    _, text = run(b, "检查", "bad_board.json", c, tmp_path)
    followup = c.inputs[1]
    assert any(x.get("type") == "function_call" and x.get("call_id") == "call_1" for x in followup)
    assert any(x.get("type") == "function_call_output" and x.get("call_id") == "call_1" for x in followup)
    assert "报告" in text


def test_client_key_from_named_env(monkeypatch):
    monkeypatch.setenv("DFM_API_KEY_ENV", "TEST_DFM_SECRET")
    monkeypatch.setenv("TEST_DFM_SECRET", "named-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "other-secret")
    assert OpenAIClient().key == "named-secret"
    assert OpenAIClient(api_key="explicit").key == "explicit"
    assert OpenAIClient(api_key="").key == ""
    monkeypatch.delenv("TEST_DFM_SECRET")
    assert OpenAIClient().key == ""


def test_agent_tools_share_profile_and_edge(tmp_path):
    from dfm_agent.models import Track

    class ProfileFake:
        key = "x"
        api = "responses"
        model = "fake"

        def __init__(self):
            self.n = 0
            self.result = None

        def post(self, payload):
            self.n += 1
            if self.n == 1:
                return {
                    "output": [
                        {"type": "function_call", "name": name, "call_id": name, "arguments": "{}"}
                        for name in ("check", "fix_dry_run")
                    ]
                }
            self.result = {
                x["call_id"]: json.loads(x["output"])
                for x in payload["input"]
                if x.get("type") == "function_call_output"
            }
            return {"output": [{"type": "message", "content": [{"type": "output_text", "text": "模型报告"}]}]}

    b = Board(
        tracks=[Track(0.1, 1, "N", [(0.40, 2), (0.40, 4)])],
        board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
    )
    c = ProfileFake()
    _, text = run(b, "检查", "test.json", c, tmp_path, profile="6layer", edge="vcut")
    assert [v["rule_id"] for v in c.result["check"]["violations"]] == ["copper_to_board_edge"]
    assert c.result["fix_dry_run"]["verification"]["violations_before"] == 1
    assert "status=live" in text and "工具调用=2" in text


def test_http_error_preserves_gateway_reason_and_redacts_key(monkeypatch):
    import io
    import urllib.error

    import pytest

    def denied(*args, **kwargs):
        body = json.dumps({"error": {"code": "client_not_allowed", "message": "restricted secret-key"}}).encode()
        raise urllib.error.HTTPError("https://example.invalid", 403, "Forbidden", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", denied)
    with pytest.raises(RuntimeError, match="HTTP 403: client_not_allowed") as error:
        OpenAIClient(api_key="secret-key").post({})
    assert "secret-key" not in str(error.value)


@pytest.mark.parametrize("vendor", VENDORS)
def test_vendor_configuration(vendor, monkeypatch):
    preset = VENDORS[vendor]
    for env in ("DFM_VENDOR", "DFM_MODEL", "DFM_API_KEY_ENV"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unrelated.invalid/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated-key")
    monkeypatch.delenv(preset["key_env"], raising=False)
    assert OpenAIClient(vendor=vendor).key == ""
    monkeypatch.setenv(preset["key_env"], "vendor-secret")
    c = OpenAIClient(vendor=vendor)
    assert (c.base, c.model, c.key, c.api) == (preset["base_url"], preset["model"], "vendor-secret", "chat")


def test_vendor_overrides(monkeypatch):
    monkeypatch.setenv("DFM_VENDOR", "deepseek")
    monkeypatch.setenv("DFM_MODEL", "configured-model")
    monkeypatch.setenv("DFM_API_KEY_ENV", "MY_VENDOR_KEY")
    monkeypatch.setenv("MY_VENDOR_KEY", "configured-key")
    c = OpenAIClient()
    assert c.vendor == "deepseek" and c.model == "configured-model" and c.key == "configured-key"
    c = OpenAIClient(vendor="glm", base_url="http://localhost:1234/v1/", model="explicit", api_key="")
    assert c.base == "http://localhost:1234/v1" and c.model == "explicit" and c.key == ""
    monkeypatch.delenv("MY_VENDOR_KEY")
    assert OpenAIClient().key == ""


def test_vendor_rejects_invalid_configuration():
    with pytest.raises(ValueError, match="Unknown vendor"):
        OpenAIClient(vendor="unknown")
    with pytest.raises(ValueError, match="chat.completions"):
        OpenAIClient(vendor="deepseek", api="responses")


@contextmanager
def mock_chat_server():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), payload))
            if len(requests) == 1:
                # Multiple tools in one reply, followed by another tool round.
                message = {
                    "role": "assistant",
                    "content": None,
                    "reasoning_content": "mock reasoning",
                    "tool_calls": [
                        {"id": f"call_{name}", "type": "function", "function": {"name": name, "arguments": "{}"}}
                        for name in ("stats", "check")
                    ],
                }
            elif len(requests) == 2:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": "call_fix", "type": "function", "function": {"name": "fix_dry_run", "arguments": "{}"}}
                    ],
                }
            else:
                message = {"role": "assistant", "content": "# HTTP 模型报告\n已核对本地规则。"}
            body = json.dumps({"choices": [{"message": message}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.parametrize("vendor", VENDORS)
def test_vendor_http_tool_loop(vendor, tmp_path, monkeypatch):
    monkeypatch.delenv("DFM_MODEL", raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with mock_chat_server() as (base, requests):
        client = OpenAIClient(vendor=vendor, base_url=base, api_key="local-only-key")
        board = Board.from_json("tests/fixtures/bad_board.json")
        path, report = run(board, "检查", "bad_board.json", client, tmp_path)
    assert len(requests) == 3
    assert all(url == "/v1/chat/completions" and auth == "Bearer local-only-key" for url, auth, _ in requests)
    assert all(
        p["model"] == VENDORS[vendor]["model"] and p["tools"] == TOOLS and p["tool_choice"] == "auto"
        for _, _, p in requests
    )
    second = requests[1][2]["messages"]
    assert second[2]["reasoning_content"] == "mock reasoning"
    outputs = {m["tool_call_id"]: json.loads(m["content"]) for m in second if m["role"] == "tool"}
    assert outputs["call_stats"]["counts"]["tracks"] == 3
    assert outputs["call_check"]["violations"]
    final = requests[2][2]["messages"]
    assert final[-1]["role"] == "tool" and final[-1]["tool_call_id"] == "call_fix"
    assert "verification" in json.loads(final[-1]["content"])
    assert "HTTP 模型报告" in report and "status=live" in report and "工具调用=3" in report
    assert path.read_text() == report + "\n"


def test_dashscope_workspace(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_WORKSPACE_ID", "workspace-test")
    assert (
        OpenAIClient(vendor="dashscope").base
        == "https://workspace-test.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    )
    assert OpenAIClient(vendor="dashscope", base_url="http://127.0.0.1/v1").base == "http://127.0.0.1/v1"
    monkeypatch.delenv("DASHSCOPE_WORKSPACE_ID")
    c = OpenAIClient(vendor="dashscope")
    assert c.base == "https://dashscope.aliyuncs.com/compatible-mode/v1"


def test_openai_selection_overrides_vendor_environment(monkeypatch):
    from dfm_agent.agent.client import vendor_context

    monkeypatch.setenv("DFM_VENDOR", "deepseek")
    monkeypatch.delenv("DFM_API_KEY_ENV", raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai-compatible.invalid/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    c = OpenAIClient(vendor="openai", api="responses")
    assert c.vendor == "openai" and c.api == "responses"
    assert c.base == "https://openai-compatible.invalid/v1" and c.key == "openai-key"
    with vendor_context("kimi"):
        assert OpenAIClient().vendor == "kimi"
        assert OpenAIClient(vendor="openai").vendor == "openai"
    assert OpenAIClient().vendor == "deepseek"


@pytest.mark.parametrize("vendor", ["openai", *VENDORS])
@pytest.mark.parametrize("command", ["agent", "report"])
def test_cli_vendor_reaches_client_without_network(vendor, command, monkeypatch, tmp_path):
    import sys

    from dfm_agent.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DFM_VENDOR", "invalid-env-overridden-by-cli")
    monkeypatch.delenv("DFM_API_KEY_ENV", raising=False)
    for key in ("OPENAI_API_KEY", *(v["key_env"] for v in VENDORS.values())):
        monkeypatch.setenv(key, "")

    def forbidden(*args, **kwargs):
        pytest.fail("无密钥时不应联网")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    seen = []
    original = OpenAIClient.__init__

    def capture(self, *args, **kwargs):
        original(self, *args, **kwargs)
        seen.append(self.vendor)

    monkeypatch.setattr(OpenAIClient, "__init__", capture)
    board = str(Path(__file__).resolve().parent / "fixtures/bad_board.json")
    args = (
        ["agent", board, "检查"]
        if command == "agent"
        else ["report", board, "--agent", "-o", str(tmp_path / "report.html")]
    )
    monkeypatch.setattr(sys, "argv", ["dfm-agent", *args, "--vendor", vendor])
    main()
    assert seen == [vendor]
    output = tmp_path / ("reports/bad_board_agent_report.md" if command == "agent" else "report.html")
    assert "离线模板" in output.read_text(encoding="utf-8")
    # CLI context must be restored even though DFM_VENDOR contains an invalid value.
    with pytest.raises(ValueError, match="Unknown vendor"):
        OpenAIClient()


@pytest.mark.parametrize("live", [False, True])
def test_manual_items_include_suggestion_text(tmp_path, live):
    from dfm_agent.fix import plan
    from dfm_agent.fix.suggestions import suggestion_text
    from dfm_agent.models import Track

    board = Board(tracks=[Track(.2, 1, 'A', [(0, 0), (3, 0)]),
                          Track(.2, 1, 'B', [(0, .25), (3, .25)])])
    client = Fake() if live else OpenAIClient(api_key="")
    path, report = run(board, "检查", "manual.json", client, tmp_path)
    assert '人工处理建议' in report and '不自动移动' in report
    for item in plan(board)['manual_suggestions']:
        assert suggestion_text(item) in report
    assert path.read_text().strip() == report.strip()
