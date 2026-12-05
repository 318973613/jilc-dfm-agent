import json
import os
import urllib.error
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar

# OpenAI-compatible, non-streaming function tools; real vendor calls are unverified.
VENDORS = {
    "deepseek": {"base_url": "https://api.deepseek.com", "model": "deepseek-flash", "key_env": "DEEPSEEK_API_KEY"},
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen4-max",
        "key_env": "DASHSCOPE_API_KEY",
    },
    "glm": {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-5.3-flash", "key_env": "ZHIPU_API_KEY"},
    "kimi": {"base_url": "https://api.moonshot.cn/v1", "model": "kimi-k3.1-pro", "key_env": "MOONSHOT_API_KEY"},
}
VENDOR_CHOICES = ("openai", *VENDORS)
_vendor_context = ContextVar("dfm_vendor", default=None)


@contextmanager
def vendor_context(vendor):
    """Pass CLI selection to report-created clients without changing environment."""
    token = _vendor_context.set(vendor)
    try:
        yield
    finally:
        _vendor_context.reset(token)


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "stats",
            "description": "工程对象统计",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check",
            "description": "执行确定性 DFM 规则检查，包含钻孔/过孔孔壁至板边间距（钻孔至板边）筛查",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "bom_check",
            "description": "根据本地库存快照检查BOM可采购性",
            "parameters": {
                "type": "object",
                "properties": {"source": {"type": "string"}},
                "required": ["source"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fix_dry_run",
            "description": "生成并验证修复试算计划；钻孔至板边违规仅标记人工处理，不自动移动孔位或修改板框",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "explain_rule",
            "description": "解释规则阈值及来源",
            "parameters": {
                "type": "object",
                "properties": {"rule_id": {"type": "string"}},
                "required": ["rule_id"],
                "additionalProperties": False,
            },
        },
    },
]


class OpenAIClient:
    def __init__(self, base_url=None, api_key=None, model=None, api="chat", vendor=None):
        self.vendor = vendor or _vendor_context.get() or os.getenv("DFM_VENDOR") or None
        if self.vendor is not None and self.vendor not in VENDOR_CHOICES:
            raise ValueError(f"未知厂商 (Unknown vendor): {self.vendor}；请选择 {', '.join(VENDOR_CHOICES)}")
        if self.vendor in VENDORS and api != "chat":
            raise ValueError("厂商预设仅支持 chat.completions，请使用 --api chat")
        preset = VENDORS.get(self.vendor, {})
        # A vendor selection must not inherit another provider's generic base/key.
        self.base = (
            base_url or preset.get("base_url") or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        if self.vendor == "dashscope" and os.getenv("DASHSCOPE_WORKSPACE_ID"):
            if base_url is None:
                self.base = "https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
            self.base = self.base.replace("{WorkspaceId}", os.environ["DASHSCOPE_WORKSPACE_ID"])
        key_env = os.getenv("DFM_API_KEY_ENV", preset.get("key_env", "OPENAI_API_KEY"))
        self.key = api_key if api_key is not None else os.getenv(key_env, "")
        self.model = model or os.getenv("DFM_MODEL") or preset.get("model", "gpt-4o-mini")
        self.api = api

    def post(self, payload):
        if "{WorkspaceId}" in self.base:
            raise ValueError("Set DASHSCOPE_WORKSPACE_ID or supply an explicit base_url for DashScope")
        endpoint = "/responses" if self.api == "responses" else "/chat/completions"
        user_agent = os.getenv("DFM_USER_AGENT", "dfm-agent/0.1")
        req = urllib.request.Request(
            self.base + endpoint,
            json.dumps(payload).encode(),
            {"Authorization": "Bearer " + self.key, "Content-Type": "application/json", "User-Agent": user_agent},
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            # Preserve structured gateway errors without logging credentials or requests.
            try:
                detail = json.loads(e.read()).get("error", {})
                message = f"HTTP {e.code}: {detail.get('code', '')}: {detail.get('message', '')}"
            except (ValueError, AttributeError):
                message = f"HTTP {e.code}: {e.reason}"
            if self.key:
                message = message.replace(self.key, "[REDACTED]")
            raise RuntimeError(message) from None
