import json
from dfm_agent.models import Board
from dfm_agent.agent.runner import run
from dfm_agent.agent.client import OpenAIClient
import json
import urllib.request
from pathlib import Path

class Fake:
 key='x'; api='chat'; model='fake'
 def __init__(self):self.n=0
 def post(self,p):
  self.n+=1
  if self.n==1:return {'choices':[{'message':{'tool_calls':[{'id':'1','function':{'name':'check','arguments':'{}'}}]}}]}
  return {'choices':[{'message':{'content':'# 模型报告\n规则结果来自工具。'}}]}
def test_tool_cycle(tmp_path):
 b=Board.from_json('tests/fixtures/bad_board.json'); c=Fake();path,text=run(b,'检查', 'bad_board.json',c,tmp_path)
 assert c.n==2 and '模型报告' in text and path.exists()
def test_offline_template(tmp_path):
 b=Board.from_json('tests/fixtures/bad_board.json');c=OpenAIClient(api_key='')
 _,t=run(b,'检查','bad_board.json',c,tmp_path)
 assert '违规' in t and '修复计划摘要' in t

def test_client_sends_configurable_user_agent(monkeypatch):
 seen={}
 class Response:
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def read(self):return b'{"ok":true}'
 def fake_urlopen(req,timeout):
  seen['ua']=req.get_header('User-agent');seen['timeout']=timeout
  return Response()
 monkeypatch.setenv('DFM_USER_AGENT','test-agent/9')
 monkeypatch.setattr(urllib.request,'urlopen',fake_urlopen)
 assert OpenAIClient(api_key='x').post({})=={'ok':True}
 assert seen['ua']=='test-agent/9'

def test_responses_function_call_output_cycle(tmp_path):
 class ResponsesFake:
  key='x';api='responses';model='fake'
  def __init__(self):self.inputs=[]
  def post(self,p):
   self.inputs.append(p['input'])
   if len(self.inputs)==1:
    return {'output':[{'type':'function_call','name':'check','call_id':'call_1','arguments':'{}'}]}
   return {'output':[{'type':'message','content':[{'type':'output_text','text':'# 报告\n违规结果已核对。'}]}]}
 c=ResponsesFake();b=Board.from_json('tests/fixtures/bad_board.json')
 _,text=run(b,'检查','bad_board.json',c,tmp_path)
 followup=c.inputs[1]
 assert any(x.get('type')=='function_call' and x.get('call_id')=='call_1' for x in followup)
 assert any(x.get('type')=='function_call_output' and x.get('call_id')=='call_1' for x in followup)
 assert '报告' in text
