# 嘉立创EDA专业版 CLI 环境安装记录

## OpenAI 兼容网关 User-Agent 修复

真实模型调用曾返回 HTTP 403。根因已确认是 Python `urllib` 默认发送的 `User-Agent: Python-urllib` 被 apikey.casa 前置 Cloudflare 网关拦截；同一 `/v1/responses` 请求添加 `User-Agent: dfm-agent/0.1` 后实测返回 HTTP 200。客户端现默认发送该 UA，也支持用 `DFM_USER_AGENT` 覆盖。用 `OPENAI_BASE_URL=https://apikey.casa/v1`、`DFM_MODEL=gpt-6-astra` 和 `--api responses` 对 `tests/fixtures/bad_board.json` 实际运行成功，Responses 返回 3 次工具调用（2+1），最终报告与规则引擎均为 9 项违规；报告保存在 `samples/bad_board/agent_report.md`。旧的 403 离线降级记录已覆盖。

## PCB 坐标单位修正

PCB 源数据的几何数值以 mil 为单位，换算为毫米应乘 `0.0254`；格式章节注明 `CANVAS.unit` 仅是显示单位，不改变文件数据单位。依据：[PCB 通用格式](https://prodocs.lceda.cn/cn/format/pcb/common/)及[CLI 坐标系与单位](https://prodocs.lceda.cn/cn/api/guide/cli.html)。本示例板框原始跨度约 3149.606 × 2362.205 mil，换算后约 80 × 60 mm；线宽 15/25 mil 分别约 0.381/0.635 mm。解析器已采用该换算。

## 环境与文件

- 系统：Debian GNU/Linux 13 (trixie)，aarch64；内核 `6.12.110+`；无可用图形桌面。
- 客户端输入：`/workspace/work/eda/lceda.zip`（任务提供，标注为 lceda-pro Linux ARM64 4.1.126）。
- 解压目录：`/workspace/work/eda/client`；可执行文件：`/workspace/work/eda/client/lceda-pro/lceda-pro`。
- CLI 技能仓库：`/workspace/work/eda/easyeda-cli-skill`，Git 提交 `0b00b83`；已复制到 `~/.codex/skills/easyeda-cli`。

## 执行过程和结果

1. 解包并确认二进制架构：

   ```sh
   mkdir -p /workspace/work/eda/client /workspace/work/eda/easyeda-cli-skill "$HOME/.codex/skills" docs
   unzip -q /workspace/work/eda/lceda.zip -d /workspace/work/eda/client
   file /workspace/work/eda/client/lceda-pro/lceda-pro
   chmod +x /workspace/work/eda/client/lceda-pro/lceda-pro
   ```

   `file` 报告：`ELF 64-bit LSB pie executable, ARM aarch64`。已设置可执行权限。

2. 获取并安装技能文件：

   ```sh
   git clone --depth 1 https://github.com/easyeda/easyeda-cli-skill /workspace/work/eda/easyeda-cli-skill
   cp -a /workspace/work/eda/easyeda-cli-skill "$HOME/.codex/skills/easyeda-cli"
   chmod +x /workspace/work/eda/easyeda-cli-skill/scripts/detect-easyeda-cli.sh
   chmod +x "$HOME/.codex/skills/easyeda-cli/scripts/detect-easyeda-cli.sh"
   ```

   首次执行脚本时因仓库脚本没有执行位而得到 `Permission denied`，加执行位后正常。

3. 依赖检查：

   ```sh
   ldd /workspace/work/eda/client/lceda-pro/lceda-pro
   ```

   初次发现缺少 `libatk-1.0.so.0`、`libatk-bridge-2.0.so.0`、`libgtk-3.so.0`、`libXcomposite.so.1`、`libXdamage.so.1`、`libatspi.so.0`。系统已有 `libnss3`、`libgbm`、`libasound` 等。`sudo -n apt-get update` 成功（有 `sudo: unable to resolve host (none)` 主机名告警）；随后以下安装成功：

   ```sh
   sudo -n apt-get install -y libatk1.0-0t64 libatk-bridge2.0-0t64 libgtk-3-0t64 libxcomposite1 libxdamage1 libatspi2.0-0 xvfb
   ```

   APT 安装了上述缺库和 Xvfb（以及系统依赖）；未使用本地 `.deb` 解包方案。再次 `ldd` 并筛选 `not found` 无输出。

4. 检测与 CLI 验证：

   ```sh
   export PATH="/workspace/work/eda/client/lceda-pro:$PATH"
   /workspace/work/eda/easyeda-cli-skill/scripts/detect-easyeda-cli.sh --text
   xvfb-run -a lceda-pro --help
   xvfb-run -a lceda-pro doctor
   xvfb-run -a lceda-pro open --headless true
   xvfb-run -a lceda-pro doc api --search PCB_
   ```

   检测器找到 1 个安装，`on PATH: true`，显示 `buildId: 36.3.1`；其版本字段为 `unknown`（检测器解析值），CLI 自身 `--help` 明确输出 **JLCEDA Pro 4.1.126.e878aa07**，以客户端输出为准。必须将安装目录加入 `PATH`。

   `xvfb-run -a lceda-pro --help` 退出码 0，成功输出帮助和上述版本。启动时有 D-Bus 缺少系统总线及 GPU 初始化错误日志，但不阻止帮助/CLI操作。

   `xvfb-run -a lceda-pro doctor` 退出码 0，原样返回：

   ```json
   {"ok":true,"value":{"endpoint":"JLCEDAPro65e51dd2","connected":false,"bridgeVersion":null,"versionMatch":null,"resultChannel":null},"logs":[],"durationMs":3}
   ```

   `doctor` 命令能运行，但由于当时没有连接中的编辑器桥接会话，`connected` 为 `false`，不代表桥接已连通。

   尝试 `xvfb-run -a lceda-pro --no-sandbox doctor` 时退出码 2，返回 `UNKNOWN_COMMAND: Unknown command: --no-sandbox`。本版本不接受这种位置上的 Electron 参数；正确方式无需 `--no-sandbox`，以 `xvfb-run` 提供虚拟显示即可。

   `xvfb-run -a lceda-pro open --headless true` 成功并返回：`{"ok":true,"value":{"sessionId":"cfcb4801-11d9-461b-b7b0-b498327ac273","renderId":1,"path":"","headless":true},...}`。这打开了空白编辑器会话，没有示例工程可供使用；后续独立 CLI 进程执行 `session list` 返回空列表。此运行可确认 headless `open` 子命令正常，但本次未建立持续会话来验证桥接操作。

5. API 文档查询：

   ```sh
   xvfb-run -a lceda-pro doc api --search PCB_
   ```

   命令退出码 0，结果 `total: 185`。它是按“PCB_”关键词匹配的前 50 条结果（并非全量列出 185 个名称）。返回示例：`EPCB_AutoRoutingCornerStyle`（自动布线拐角风格）、`EPCB_LayerId`（图层 ID）、`EPCB_PrimitivePadShapeType`（焊盘外形种类）、`IPCB_BBox`（包围盒）、`IPCB_DfmCheckOptions`（DFM 检查入参）。

## 结论

CLI 二进制可运行，版本 **4.1.126.e878aa07**；已安装缺少的系统库和 Xvfb。`--help`、`open --headless true` 与 `doc api` 查询成功。主要限制是无 D-Bus 系统总线，`doctor` 虽返回成功但桥接未连接；未进行真实工程操作。每次无桌面运行可用 `xvfb-run -a`，并将客户端目录加入 `PATH`。

## CLI闭环验证

本次继续验证使用已解压客户端 `/workspace/work/eda/client/lceda-pro/lceda-pro`（JLCEDA Pro 4.1.126.e878aa07）。全程 CLI 调用需通过 Xvfb；`dbus-run-session` 可用，不需要安装 `dbus-x11`。`scripts/start-session.sh` 用 `xvfb-run -a dbus-run-session` 启动 `open --headless true`，并保持包装进程存活。该脚本启动后，独立 CLI 命令曾真实返回 session `875cd3af-d86f-43fd-b7f6-87673ae87df4`（origin=cli、alive、headless=true），`doctor` 返回 `connected:true`、bridgeVersion `4.1.126.e878aa07`、`versionMatch:true`；`mode query` 为 `HALF_OFFLINE`。

后续尝试调用该 session 时返回 `SESSION_NOT_FOUND`，说明该后台会话没有跨越当前命令执行环境持续存活，尽管此前 `session list`/`doctor` 已短暂确认连接。因无法获得可持续可调用的会话，本次没有实际创建或保存工程；`/workspace/work/eda/samples` 中没有生成 `.eprj3` 工程，`/workspace/work/eda/out` 没有 Gerber。`scripts/make-sample.js` 记录了工程创建调用探针，但当前运行方式下 invoke 未能执行。

本地 `doc api` 查询确认存在 `PCB_Drc`，其 `checkDetailed(options?)` 返回 DRC 明细；`PCB_PrimitivePolyline.create(net, layer, polygon, lineWidth?, primitiveLock?)`、`PCB_PrimitiveVia.create(net, x, y, holeDiameter, diameter, ...)` 可查到签名。`DMT_Project.createProject` 文档说明创建工程不会初始化任何文档，需显式创建 schematic/pcb/board；DMT_SourcePcb/Board 方法虽存在但被标记 alpha，help 不提供签名。板框、文字及 Source wait 栅栏的完整调用未能在本次执行环境中验证，因此没有声称完成 DRC 或导出。

复现脚本：`scripts/start-session.sh`、`scripts/make-sample.js`。Xvfb 期间客户端有 GPU 初始化错误日志，但启动时 session list 和 doctor 均成功；独立 invoke 失败码为 `SESSION_NOT_FOUND`。下一步需让 Xvfb/dbus 包装进程在同一持久 shell/service 中常驻，再运行 invoke；确认 session 稳定后再补建板、Source 等待、DRC 和 Gerber 导出。

### 第二次尝试

按评审要求新增 `scripts/with-session.sh`，在一个 `xvfb-run -a dbus-run-session` 前台进程内启动 headless 客户端、轮询 session、执行传入 JS 并在退出时关闭会话。该封装当前仍未完成闭环：第一次实际运行发现会话 `f73f70e2-cb9b-4f80-832c-1f64f990017a`，但 invoke 返回 `CONNECTION_CLOSED`；原因是首版封装的每个 CLI 命令各自启动了 Xvfb/D-Bus。改为单一外层环境后，第二次输出会话 `a56446f6-4979-420d-bc8e-af431a14a512` 并关闭成功，但没有出现 `STEP=` 或 invoke 结果，因此不能认定工程脚本已运行。

本轮真实文档查询确认 `DMT_Project.createProject` 参数及“不初始化任何文档”的说明；`DMT_Board.createBoard()` 无参可自动创建关联原理图/PCB，`PCB_PrimitivePolyline.create(net, layer, polygon, lineWidth?, primitiveLock?)` 可用于走线，`PCB_Drc` 提供 `checkDetailed`。尝试通过 `scripts/second-attempt.js` 在会话中建工程并创建板，但没有得到该 JS 的执行结果，因此未确认工程/PCB创建，更没有板框、两条不同网络走线（0.08mm/0.2mm）、过孔、丝印、Source/持久化屏障、保存或 DRC JSON。Gerber 导出也未实际执行；`/workspace/work/eda/out` 和工程输出均未被本轮验证。无真实产物结果可报告，后续需先修正单进程包装的参数传递/执行流程，再继续设计步骤。

### 第三次尝试

修复 `scripts/with-session.sh`：删除 `bash -s -- "$@"` 后、循环前的 `shift`，否则首个脚本路径被移除。用 `scripts/probe.js` 实测包装器现会打印 `STEP=scripts/probe.js`，invoke 返回 `{"ok":true,"value":{"version":"4.1.126"}}`；JS 校验版本为非空字符串。开始查询时误用 `sys_Environment` 作为文档类型，CLI 返回 `DOC_QUERY_FAILED` 并提示 `SYS_Environment`；改查正确类型后确认 `getEditorCurrentVersion()` 确实存在。另以 `scripts/roots.js` 读取到允许工程目录为 `/home/sandbox/LCEDA-Pro/projects` 和 `/home/sandbox/LCEDA-Pro/example-projects`。

工程创建探针 `scripts/create-project.js` 使用已查到的 `DMT_Project.createProject` 签名创建 `DFM-Agent-Third-Attempt`，但整体 invoke 在 120 秒后返回 `REQUEST_TIMEOUT`（`executionState: UNKNOWN_OR_STILL_RUNNING`，结果被丢弃）。随后 `scripts/check-project.js` 回读工程列表，未找到该名称。因此工程创建没有得到成功确认，后续建板、板框、两条不同网络走线（0.08mm/0.2mm）、过孔、丝印、保存、`PCB_Drc.checkDetailed` JSON 与 Gerber 导出均未执行，也没有声称产生这些结果。

本次只读 API 调用和包装器参数传递验证成功。目标 `/workspace/work/eda/out` 不属于上述允许工程根目录；依照 CLI 技能“Write only inside the allowed project roots”的要求，没有向该目录导出。当前未确认任何工程或 Gerber 产物；未执行 git commit。

## 第四次尝试：示例工程

检测器未找到 CLI，但从前次记录的 `/workspace/work/eda/client/lceda-pro/lceda-pro` 找到 JLCEDA Pro 4.1.126.e878aa07。其 `--help` 明确支持 `open --path <project>`，且路径格式包含 `.eprj2`；`mode query` 起始结果为 `HALF_OFFLINE`，按要求执行 `mode switch --target offline` 后返回 `previous=HALF_OFFLINE, mode=OFFLINE, changed=true`。

通过修改 `scripts/with-session.sh` 支持 `PROJECT_PATH`，将 `/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2` 直接传给 `open --headless true --path ...`。该会话成功返回 session `f424e9e8-3fcd-46eb-8ff4-5cc6e734c468`，同一会话的 invoke 返回运行时版本 `4.1.126`，随后包装脚本关闭会话成功。此验证确认工程可由 CLI 直接打开，无需转换为 `.eprj3`。

本轮未能完成 PCB 文档图元统计、线宽/孔径分布、`PCB_Drc.checkDetailed` 或 Gerber 导出；没有调用这些操作，也没有相应真实结果。CLI 文档搜索确认存在 `PCB_Drc` 类及 `checkDetailed` 选项类型，`PCB_ManufactureData.getGerberFile` 也出现在 Gerber 搜索结果中，但仅凭名称不能据此声称已执行。结构化记录见 `/home/sandbox/LCEDA-Pro/projects/out/quick-start-attempt.json`；其中未取得的数据标为 `null`，DRC 与 Gerber 标为未执行。

### 第五次尝试：读取PCB与DRC

按要求通过 `PROJECT_PATH=/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2 scripts/with-session.sh ...` 打开示例工程，并在单个会话中按序执行多份 JS。CLI 为 JLCEDA Pro 4.1.126.e878aa07。先用客户端 `doc api` 核实：工程 PCB 列表为 `DMT_Pcb.getAllPcbsInfo()`，打开和激活为 `DMT_EditorControl.openDocument(uuid)` / `activateDocument(tabId)`；图元类为 `PCB_PrimitiveLine/Via/Pad/String`，均提供 `getAll`；DRC 为 `PCB_Drc.checkDetailed(options?)`；Gerber 为 `PCB_ManufactureData.getGerberFile(...)`，签名返回 `File | undefined`。文档也指出画布遍历、DRC 仅对已打开且激活的文档有效。

实际执行结果没有拿到 PCB 数据。`getAllPcbsInfo()` 在工程会话中返回 `undefined`，而 `DMT_Project.waitForReady(undefined, 120000)` 返回 `false`；故没有可打开的首个 PCB UUID。图元读取调用出现 `Cannot read properties of null (reading 'map')`。DRC 调用返回 `UNSUPPORTED`，具体为“指定的主题消息在对应的画布内没有相关订阅”。Gerber API 实际返回 `undefined`，没有生成文件。额外探测当前工程属性/ready state 的 invoke 在约 3 分钟内没有返回，手动中断会话，终端出现 D-Bus 断连/X 连接错误；该次没有有效 JSON 结果。

每个已完成 invoke 的原始输出保存在 `/home/sandbox/LCEDA-Pro/projects/out/step-1.json` 至 `step-4.json`，均小于 1 MB，副本在 `samples/quickstart/step-1.json` 至 `step-4.json`。这些 JSON 记录未包装/改写的 CLI invoke 响应。完整执行脚本为 `scripts/pcb-step1.js` 至 `scripts/pcb-step4.js`，`scripts/with-session.sh` 负责同会话顺序执行与输出存档。此次真实调用了 PCB 相关 API，但项目树就绪失败导致无法继续到图元/DRC/Gerber 的有效数据；未编造统计，也未 git commit。
### 第六次尝试：离线解析

将 `/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2` 复制到 `/tmp/quickstart.eprj2` 并用 Python `sqlite3` 检查。数据库含 `documents`、`boards`、`project_structures`；本例 `boards` 为空，PCB 位于 `documents` 中 `docType=3` 的 `dataStr`，内容为逐行 JSON 数组，无需解压或 base64 解码。PCB 文档首行为 `DOCTYPE PCB 1.7`。`LINE` 记录字段为 id/net/layer/起终点/宽度；`PAD` 含 net、layer、中心坐标及形状；`STRING` 含 layer、坐标、文字；板框可由 OUTLINE 层 `POLY` 路径提取。格式章节说明通用 PCB 坐标长度单位为 0.01 inch，但该样本的 `LINE` 宽度 15、25 按 0.01 mm 解释为 0.15、0.25 mm，与板图尺度相符；因此当前实现按样本记录采用 0.01 mm 缩放，须视为经过样例验证的假设，遇到不同版本应继续核验。官方格式：[PCB 通用格式](https://prodocs.lceda.cn/cn/format/pcb/common/)、[基础图元](https://prodocs.lceda.cn/cn/format/pcb/primitive/)、[焊盘与过孔](https://prodocs.lceda.cn/cn/format/pcb/pad-via/)、[文字体系](https://prodocs.lceda.cn/cn/format/pcb/text/)。

离线统计命令：`python -m dfm_agent stats <工程.eprj2>`。当前验证样本统计为 98 条 LINE、1 个显式 PAD、19 条 STRING 和 1 个 OUTLINE 多边形，最小线宽 0.15 mm；未发现显式 VIA 记录。无头客户端画布/DRC仍走 GUI 客户端 CLI 路径复验。

### Quickstart DFM clearance 回归排查

复查官方快速入门板的 21 条 `min_clearance` 后，逐项打印了原始 `LINE` 记录。示例格式为 `['LINE', id, lock, net, layer, x1, y1, x2, y2, width, ...]`，net 是索引 3、layer 是索引 4；代码原先取的索引正确，示例线网值如 `VCC`、`$1N10436` 均与原记录相符。prodocs 的基础图元章节亦给出 `LINE` 记录含 net 字段的样例（PAD/VIA 记录），通用格式说明画布 unit 仅供显示；参考 [PCB 通用格式](https://prodocs.lceda.cn/cn/format/pcb/common/) 与 [基础图元](https://prodocs.lceda.cn/cn/format/pcb/primitive/)。

根因是线段相交检测将共线但不相交的线段误认为相交（叉乘全为零），21 条记录对都是不同 net 的分离/相邻段；按线宽扣减后产生了 -0.381/-0.508 mm。已修正共线区间判定；net 为 null 时保留为空串，并对共享端点且一端 net 为空的情况不报异网间距。重跑官方样例 `python -m dfm_agent check ...` 后为 0 条违规，更新结果保存在 `samples/quickstart/check.json`。回归由 `python -m pytest -q` 验证，7 项通过。

### API 签名及 `.eprj3` 导出核验（2026-12-04）

本轮使用带 Xvfb/D-Bus 的 `doc api --class-name ... --method-name ...` 取到方法详情：线宽修改 `PCB_PrimitiveLine.modify(primitiveId, property)`，其中 `property.lineWidth`；过孔修改 `PCB_PrimitiveVia.modify(primitiveId, property)`，其中 `property.diameter`；`PCB_Drc.checkDetailed(options?)` 返回 `IPCB_DrcResult`；`PCB_ManufactureData.getGerberFile(...)` 返回 `File | undefined`；`SYS_FileSystem.saveFile(fileData, fileName?)` 会打开保存对话框，文档明确不推荐 CLI 使用。`DMT_Project.waitForReady(projectUuid?, timeoutMs?)` 返回 boolean；PCB 列表、打开文档和激活标签方法的签名及返回类型列于 [desktop-verify.md](desktop-verify.md) 附录。

完整检查 `DMT_Project` 与 `SYS_FileSystem` 方法表未发现工程导出/另存为 `.eprj3` API。没有可据实调用的导出方法，故未向 `/home/sandbox/LCEDA-Pro/projects/out/` 生成工程，也无真实 `.eprj3` 可与 `.eprj2` 对比；不把文件流下载接口冒称工程保存。桌面 API 修改和 Gerber 保存仍未实机成功验证。
