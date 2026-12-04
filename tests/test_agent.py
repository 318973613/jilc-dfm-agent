import json
from dfm_agent.models import Board
from dfm_agent.agent.runner import run
from dfm_agent.agent.client import OpenAIClient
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
