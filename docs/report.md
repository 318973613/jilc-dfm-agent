# 单文件 HTML DFM 报告

`report` 对工程或 Board JSON 执行现有规则检查与修复试算，生成可离线打开的单文件中文 HTML。报告内联 CSS 和 SVG 板图，仅依赖 Python 标准库；手机屏幕可纵向浏览，表格支持横向滚动。

```bash
dfm-agent report tests/fixtures/bad_board.json -o /tmp/bad-board.html
dfm-agent report /path/to/board.eprj2 --profile 4layer --edge vcut -o /tmp/board.html
# 可选 Agent 解读；没有配置 API 密钥时明确标为离线模板，不访问模型
OPENAI_API_KEY='' dfm-agent report tests/fixtures/bad_board.json --agent -o /tmp/bad-board-agent.html
```

报告包括板框包围盒尺寸、所选铜层数、走线/焊盘/过孔数、按严重度分组的违规表、规则中文名、测量值和阈值、对象位置及规则来源链接。板图编号与表格同号；点击编号可在板图与表格之间跳转。修复部分显示自动建议、人工复核或验证闸门回退状态。BOM 数据可从工程提取，或从输入旁的 `bom.json` / 同名 `.bom.json` 读取，并使用仓库本地快照检查；数据或快照不可用时会明确说明未执行。

板图由现有 `render` 模块从已解析的 `Board` 绘制，不会推测缺失的原生几何。板框尺寸只是解析数据的包围盒。`--agent` 使用已有 Agent 接口；无密钥时输出标注清楚的离线说明，模型不可用时也会回退。HTML 中的中文模型/模板文字按纯文本呈现。

Python API：

```python
from dfm_agent.models import Board
from dfm_agent.report_html import create_report

board = Board.from_json("tests/fixtures/bad_board.json")
create_report(board, "tests/fixtures/bad_board.json", "report.html")
```

验证：`python -m pytest tests/test_report_html.py tests/test_cli_smoke.py -q`。样例报告位于 [quickstart](../samples/quickstart/report.html) 与 [bad_board](../samples/bad_board/report.html)。
