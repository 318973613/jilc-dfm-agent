import json
from pathlib import Path
import pytest
from dfm_agent.parser.eprj2 import parse

ROOT=Path('/home/sandbox/LCEDA-Pro/example-projects')
EXAMPLES={
 '3d-shell':('示例工程_3D外壳设计.eprj2',None),
 'fpc-reinforcement':('示例工程_FPC补强设计.eprj2',{'tracks':16,'vias':0,'pads':0,'texts':7}),
 'color-silkscreen':('示例工程_彩色丝印设计.eprj2',{'tracks':22,'vias':4,'pads':0,'texts':6}),
 'quickstart':('示例工程_快速入门.eprj2',{'tracks':98,'vias':0,'pads':1,'texts':19}),
 'panel-print':('示例工程_面板打印设计.eprj2',None),
}
@pytest.mark.parametrize('name',EXAMPLES)
def test_example_stats(name):
 filename,expected=EXAMPLES[name]; source=ROOT/filename
 if not source.exists(): pytest.skip(f'missing example: {source}')
 if expected is None:
  with pytest.raises(ValueError,match='no PCB document'): parse(source)
  return
 board=parse(source)
 actual={k:len(getattr(board,k)) for k in expected}
 assert actual==expected
 artifact=json.loads((Path(__file__).parents[1]/'samples'/name/'stats.json').read_text())
 assert all(artifact[k]==v for k,v in expected.items())
