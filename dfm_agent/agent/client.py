import json, os, urllib.request, urllib.error

TOOLS = [
 {"type":"function","function":{"name":"stats","description":"工程对象统计","parameters":{"type":"object","properties":{},"additionalProperties":False}}},
 {"type":"function","function":{"name":"check","description":"执行确定性 DFM 规则检查","parameters":{"type":"object","properties":{},"additionalProperties":False}}},
 {"type":"function","function":{"name":"bom_check","description":"根据本地库存快照检查BOM可采购性","parameters":{"type":"object","properties":{"source":{"type":"string"}},"required":["source"],"additionalProperties":False}}},
 {"type":"function","function":{"name":"fix_dry_run","description":"生成并验证修复试算计划","parameters":{"type":"object","properties":{},"additionalProperties":False}}},
 {"type":"function","function":{"name":"explain_rule","description":"解释规则阈值及来源","parameters":{"type":"object","properties":{"rule_id":{"type":"string"}},"required":["rule_id"],"additionalProperties":False}}}
]
class OpenAIClient:
 def __init__(self, base_url=None, api_key=None, model=None, api="chat"):
  self.base=os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1').rstrip('/')
  if base_url:self.base=base_url.rstrip('/')
  self.key=api_key if api_key is not None else os.getenv(os.getenv('DFM_API_KEY_ENV', 'OPENAI_API_KEY'),'')
  self.model=model or os.getenv('DFM_MODEL','gpt-4o-mini'); self.api=api
 def post(self,payload):
  endpoint='/responses' if self.api=='responses' else '/chat/completions'
  user_agent=os.getenv('DFM_USER_AGENT','dfm-agent/0.1')
  req=urllib.request.Request(self.base+endpoint,json.dumps(payload).encode(),{'Authorization':'Bearer '+self.key,'Content-Type':'application/json','User-Agent':user_agent})
  try:
   with urllib.request.urlopen(req,timeout=90) as r:return json.loads(r.read())
  except urllib.error.HTTPError as e:
   # Preserve structured gateway errors without logging credentials or requests.
   try:
    detail=json.loads(e.read()).get('error', {})
    message=f"HTTP {e.code}: {detail.get('code', '')}: {detail.get('message', '')}"
   except (ValueError, AttributeError):
    message=f"HTTP {e.code}: {e.reason}"
   if self.key: message=message.replace(self.key, '[REDACTED]')
   raise RuntimeError(message) from None
