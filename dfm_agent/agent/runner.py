import json
from pathlib import Path
from dfm_agent.cli import stats
from dfm_agent.rules.engine import check
from dfm_agent.fix import plan, apply_plan
from dfm_agent.agent.client import OpenAIClient, TOOLS
from dfm_agent.rules.engine import __file__ as rules_file
import urllib.error

SYSTEM='你是DFM报告助手。规则引擎结论为准，LLM只能规划与解释，不得改判。用中文Markdown报告。'
def run(board, request, project, client=None, output_dir='reports'):
 client=client or OpenAIClient(); report=check(board); fix=plan(board); _, verified=apply_plan(board,fix)
 data={'stats':stats(board),'check':report,'fix_dry_run':{'plan':fix,'verification':verified}}
 def tool(name,args):
  if name=='stats':return data['stats']
  if name=='check':return data['check']
  if name=='bom_check':
   from dfm_agent.bom import check as bom_check
   return bom_check(args.get('source'), 'data/jlc_parts_snapshot.csv')
  if name=='fix_dry_run':return data['fix_dry_run']
  rules=json.loads((Path(rules_file).parent/'jlc_default.json').read_text()); return next((r for r in rules['rules'] if r['id']==args.get('rule_id')),{'error':'unknown rule'})
 text=None
 if client.key:
  try:
   if client.api=='responses':
    inputs=[{'role':'system','content':SYSTEM},{'role':'user','content':request+' 项目：'+str(project)}]
    for _ in range(5):
     resp=client.post({'model':client.model,'input':inputs,'tools':[{'type':'function','name':x['function']['name'],'description':x['function']['description'],'parameters':x['function']['parameters']} for x in TOOLS]})
     calls=[x for x in resp.get('output',[]) if x.get('type')=='function_call']
     if not calls:
      text='\n'.join(x.get('text','') for x in resp.get('output',[]) if x.get('type')=='message' for x in x.get('content',[]));break
     inputs += resp['output']
     for c in calls: inputs.append({'type':'function_call_output','call_id':c['call_id'],'output':json.dumps(tool(c['name'],json.loads(c.get('arguments','{}'))),ensure_ascii=False)})
   else:
    msgs=[{'role':'system','content':SYSTEM},{'role':'user','content':request+' 项目：'+str(project)}]
    for _ in range(5):
     resp=client.post({'model':client.model,'messages':msgs,'tools':TOOLS,'tool_choice':'auto'}); msg=resp['choices'][0]['message']; msgs.append(msg)
     if not msg.get('tool_calls'):text=msg.get('content','');break
     for c in msg['tool_calls']:
      result=tool(c['function']['name'],json.loads(c['function'].get('arguments') or '{}'));msgs.append({'role':'tool','tool_call_id':c['id'],'content':json.dumps(result,ensure_ascii=False)})
  except Exception as e: text=f'模型调用失败（{type(e).__name__}: {e}），以下采用离线模板。\n\n'
 if not text or '以下采用离线模板' in text:
  prefix=text or ''
  count=len(report['violations']); actions=fix['actions']; summary='；'.join(a.get('reason','需人工复核') for a in actions) or '当前无修复动作。'
  text=prefix+f'# DFM 检查报告\n\n项目：`{project}`\n\n需求：{request}\n\n规则引擎发现 **{count} 条违规**。\n\n修复计划摘要：{summary}\n\n规则引擎结果为准，所有修复仅为 dry-run。'
 Path(output_dir).mkdir(parents=True,exist_ok=True); dest=Path(output_dir)/(Path(project).stem+'_agent_report.md');dest.write_text(text+'\n',encoding='utf-8');return dest,text
