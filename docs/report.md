# 单文件 HTML DFM 报告

`report` 对工程或 Board JSON 执行现有规则检查与修复试算，生成可离线打开的单文件中文 HTML。报告内联 CSS、JavaScript 和 SVG 板图，仅依赖 Python 标准库；离线可打开，手机屏幕可纵向浏览。

```bash
dfm-agent report tests/fixtures/bad_board.json -o /tmp/bad-board.html
dfm-agent report /path/to/board.eprj2 --profile 4layer --edge vcut -o /tmp/board.html
# 对比原工程和已写回的修复副本（两者使用相同检查参数）
dfm-agent report /path/to/board.eprj2 --fixed /path/to/board_fixed.eprj2 -o /tmp/comparison.html
# 可选 Agent 解读；没有配置 API 密钥时明确标为离线模板，不访问模型
OPENAI_API_KEY='' dfm-agent report tests/fixtures/bad_board.json --agent -o /tmp/bad-board-agent.html
```

报告包括板框包围盒尺寸、所选铜层数、走线/焊盘/过孔数，以及红色“低于加工极限”和黄色“低于推荐”计数卡。违规清单按严重度分组，逐条显示 tier 徽章、测量值、推荐值、加工极限、后果说明、已收录的官方原话与来源链接；规则数据未收录原话或没有独立官方来源时会明确标示。纯前端筛选按钮可选全部、仅极限或仅推荐，并可与规则筛选组合。筛选在无 JavaScript 时默认展示全部记录，不依赖外部脚本；手机屏幕将违规表转换为逐项信息卡片。修复部分显示自动建议、人工复核或验证闸门回退状态。BOM 数据可从工程提取，或从输入旁的 `bom.json` / 同名 `.bom.json` 读取，并使用仓库本地快照检查；数据或快照不可用时会明确说明未执行。

传入 `--fixed 写回副本路径` 后增加“修复前后对比”：按规则列出前后违规数、差值和合计；
列出实际写回对象、尺寸字段、前值 → 后值（mm），并显示从副本独立复检的剩余违规和错误数。
动作表比较两份已解析文件的实际尺寸，不把修复计划中的内存试算当成写回；无变化时明确说明。
原板与副本使用相同的 `--profile`、`--edge`、`--process` 参数分别检查。
板图复用 render 并排内联，橙色光晕高亮修改对象，窄屏上下排列，无外部图片或脚本依赖。
多 PCB 按稳定 PCB ID 匹配，各板单独对比；对象数量、身份或位置变化时拒绝不可靠对比。
`dfm-agent try -o /tmp/dfm-demo` 自动传入原始演示工程及写回副本，生成的 `report.html` 包含该节。

自动修复候选默认不限量；需要时间保护时显式使用 `--max-auto-fix N`，0 表示
不试算自动候选。每块 PCB 独立计数，失败候选也占名额；达到用户上限时显示上限
和转人工数量，违规清单始终完整。API 对应 `max_auto_fix=None`（默认不限），
`create_report` 和 `create_multi_report` 均支持。候选使用目标包络扩展邻域复检，
补齐邻近短走线的连通依赖；应用结束另做一次独立全板审计。详见 [修复说明](fix.md)。

```bash
dfm-agent report /path/to/board.eprj2 --max-auto-fix 20 -o /tmp/board.html
```

2026-12-04 对 `01-OpenEMG_v0.01_DualBoard.epro2` 复测，未启用 Agent。
修改前的“每板4项、逐候选全板复检”路径在隔离 `/tmp` 包副本重建运行；
修改后为当前默认不限量路径，计时均包含 CLI 解析、检查、修复验证、BOM 和 HTML 输出。
本轮串行实测：前 **36.54 秒 / 4 项通过**，后 **19.91 秒 / 234 项通过**，
约快 **45.5%**。两次均完成，原始秒数与动作数见 `/tmp/dfm-report-timing.json`，
报告为 `/tmp/report-capped_before.html`、`/tmp/report-unlimited_after.html`。
隔离副本复用同一解析器/规则快照，仅恢复前版修复与报告调用路径及每板4项上限；
没有在工作树回退或修改并行任务文件。历史上限版曾记录的36.5秒不代替本轮前测。

板图由现有 `render` 模块从已解析的 `Board` 绘制，不会推测缺失的原生几何。板框尺寸只是解析数据的包围盒。`--agent` 使用已有 Agent 接口；无密钥时输出标注清楚的离线说明，模型不可用时也会回退。HTML 中的中文模型/模板文字按纯文本呈现。

Python API：

```python
from dfm_agent.models import Board
from dfm_agent.report_html import create_report

board = Board.from_json("tests/fixtures/bad_board.json")
create_report(board, "tests/fixtures/bad_board.json", "report.html")
# create_report(board, "original.json", "comparison.html", fixed="fixed.json")
```

验证：`python -m pytest tests/test_report_html.py tests/test_cli_smoke.py -q`。样例报告位于 [quickstart](../samples/quickstart/report.html) 与 [bad_board](../samples/bad_board/report.html)。

人工处理项会在 `fix --dry-run` JSON 的新增 `manual_suggestions` 字段及文本、HTML 人工处理小节中给出最小平移向量、目标坐标（mm / 原生 mil）和走线越界点距离；无法可靠计算时说明原因，所有移动建议仅供人工操作，移动后须复核网络及其他间距。

## 修复结果视图（fix --apply JSON）

`--fixed` 除了工程副本，也接受 `fix --apply --format json` 保存的结果文件。
此时报告顶部展示 JSON 中的修前 → 修后违规数、写回项数和原文件 SHA-256 信息，
并在板图前增加“修复结果”。不会重新运行修复试算，不会把新的试算覆盖已记录的处置结果。
原始工程应与生成 JSON 时一致，检查的 `--profile`、`--edge`、`--process`、规则配置也应一致；
未显式指定 profile 时使用结果 JSON 的 profile。结果 JSON 是报告输入证据，不验证副本当前是否仍存在或被修改。

```bash
python -m dfm_agent fix /path/to/original.eprj2 --apply -o /path/to/fixed.eprj2 --format json > /tmp/fix_apply.json
python -m dfm_agent report /path/to/original.eprj2 --fixed /tmp/fix_apply.json -o /tmp/fix_result.html
```

每条原始违规按规则与 `below_limit` / `below_recommended` 分组，显示以下状态及具体原因：

- **已写回并复检确认**：对应 verification action 为 `applied`，存在 `writeback.output`，
  且 `remaining_violations` 明细中已无本条规则/对象。
- **回滚**：verification action 为 `rolled_back`，显示该 action 的复检回退原因。
- **转人工**：人工 action、写回阶段拒绝，或缺少逐项确认依据。写回拒绝原因优先显示，
  不会将 `applied` 内存试算状态直接当作写回成功。缺少 action 的原始违规仍完整列出。

状态、规则、档位三个下拉框可组合筛选，每块 PCB 独立生效；关闭 JavaScript 时显示全部，
打印也包含全部记录。沿用报告的暗色配色与响应式表格，无 CDN、外部字体或联网请求。
“写回项数”统计已确认 action 数，“确认消除原违规”统计对应原违规数，两者含义不同。
所有确认均明确标注 **“离线结果，桌面 DRC 待验证”**。

结果 JSON 含 `manual_suggestions` 时，“修复结果”末尾增加建议位移卡片，沿用现有暗色
仪表盘样式。每条显示规则、违规对象、实际移动对象（若不同）、测量值 / 阈值、
建议 Δx / Δy（mm 与 mil），以及 `computed` 或“不可计算”和原因。
优先读取顶层 `manual_suggestions`，缺失时读取 `plan.manual_suggestions`；显式空列表不展示卡片。
测量值和阈值优先取建议自身字段，否则按规则及对象关联本次原板检查 JSON；缺失值显示 `—`。
位移的两种单位分别读取 `move.delta_mm` / `move.delta_mil`，不推测缺失数据。

`--accept-moves` 的建议按规则与原始对象关联 `verification.actions`（支持 `source_object`）：
`move/applied` 且存在写回路径、剩余违规明细并确认本条已消除时标注“已确认并应用”；
验证回退或 `writeback.manual_actions` 拒绝时标注“被闸门拒绝”及 JSON 中的原因。
旧版拒绝记录保留 `manual_review` 动作类型，通过其原因相对 `plan.actions` 的变化识别闸门尝试。
缺少写回或复检证据时显示“应用待确认”，未确认的普通建议不标成已应用。
无建议时沿用原有报告输出；多 PCB 的建议随各板结果分别展示，不参与违规清单的筛选和计数。

多 PCB 输入使用 CLI 的 `pcbs[].name/check` 结构按唯一板名匹配（重名时带 PCB 序号），
无法唯一匹配会报错，避免将某一板的成功状态套给其他板。

现有 fix JSON 不含修前文件哈希，单靠修后的原文件不能证明修复过程中未改变。
因此默认显示“无法确认”；Python API 可以传入运行 fix **之前**记录的 `source_sha256`，
报告再与当前原文件计算的 SHA-256 比较，显示“是”或“否”。也支持输入
`writeback.source_sha256_before` 基准字段。目录工程不作文件 SHA-256 比较，显示无法确认。

```python
import hashlib
import subprocess
import sys
from pathlib import Path

from dfm_agent.parser import parse
from dfm_agent.report_html import create_report

source = Path("original.eprj2")
before_sha = hashlib.sha256(source.read_bytes()).hexdigest()
completed = subprocess.run(
    [sys.executable, "-m", "dfm_agent", "fix", str(source),
     "--apply", "-o", "fixed.eprj2", "--format", "json"],
    check=True, capture_output=True, text=True,
)
Path("fix_apply.json").write_text(completed.stdout, encoding="utf-8")
create_report(parse(source), source, "fix_result.html",
              fix_result="fix_apply.json", source_sha256=before_sha)
# fix_result 也接受已解析的 dict；create_multi_report 支持相同的新增参数。
```

相关测试：`python -m pytest tests/test_report_html*.py -q`。
`tests/test_report_html_fix.py` 夹具调用仓库 `quickstart.generate_demo` 合成原创 EPRJ2，
实际执行 `python -m dfm_agent fix --apply` 并将 stdout 保存为 JSON 后传入报告。
额外基于该结果模拟回滚、写回转人工和证据缺失，确保不会误报成功。

## 检查覆盖完整性

`check` JSON 的 `coverage` 包含 `complete`（布尔值）、`unsupported`（未覆盖图元类型到数量的映射）与 `affected_rules`（可能受影响的规则 ID）。多 PCB 在 `pcbs[].check.coverage` 逐板返回，顶层 `coverage` 汇总计数、规则并集及完整性（所有板完整才为 true）；`--pcb` 仅统计选中的板。

来源是解析器的 `unknown_primitives`，以及仅计数、未建模的传统丝印 `IMAGE`；已忽略的元数据不计入。未知图元缺少可靠的层与几何用途信息，因此保守列出所选工艺档位与规则文件中的启用规则（板边规则启用时包括运行时 `outside_board`；锐角仅在启用 heuristics 时列出），并不表示这些规则已发现违规。`--tier limit` 不改变覆盖状态。`complete=true` 仅表示没有记录到这些遗漏，不代表字形、槽孔等近似模型具有完整精度，也不是制造通过结论。

HTML 在报告顶部以醒目“覆盖不完整”提示展示计数与规则；多板同时显示总提示与对应板提示。SARIF 在顶层 `properties.coverage` 保留汇总，每个 run 的 `properties.coverage` 保留逐板状态；不完整的 run 在 `invocations[].toolExecutionNotifications` 输出 warning（descriptor ID `incomplete-coverage`），并在 notification properties 中带同一 coverage；未覆盖不伪造制造违规，results 可仍为空。

默认 `check` 成功完成时仍返回 0。CI 可执行 `dfm-agent check <工程> --strict-coverage --format json`：任意选中 PCB 覆盖不完整时返回 1，且仍完整输出所选格式的结果；完整覆盖时退出行为不变。
