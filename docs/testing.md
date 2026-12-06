# 测试与覆盖率

路径约定：`${FIELDTEST_DIR}` 为外部实测样本目录。运行命令前请设置为本机实际路径；外部样本、安装文件及本地日志未随仓库发布。

安装开发依赖并运行检查：

```bash
python -m pip install -e '.[dev]'
python -m ruff check .
OPENAI_API_KEY='' python -m pytest -q -rs --cov=dfm_agent --cov-report=term-missing --cov-report=xml
bash scripts/ci_local.sh
```

覆盖率统计 `dfm_agent` 的语句行，终端显示未覆盖行，同时生成 `coverage.xml`。
当前不设置覆盖率失败门槛；测试失败仍会使 CI 失败。
GitHub Actions 在 Python 3.10、3.11、3.12 上运行，分别上传
`coverage-python-3.10`、`coverage-python-3.11`、`coverage-python-3.12` artifact，
其中包含 `coverage.xml`；即使测试失败也会尝试上传已有报告。

## 本地实测

实测日期：2026-12-05（UTC）。环境为 Linux aarch64、Python 3.12.16、
pytest 9.2.0、pytest-cov 7.1.0、coverage.py 7.18.0、ruff 0.17.6。
本地含 `~/LCEDA-Pro/example-projects` 的五个官方 example 工程样本，
也存在 `${FIELDTEST_DIR}` 样本目录，测试使用默认路径。
可通过 `DFM_EXAMPLE_PROJECTS` 和 `DFM_FIELDTEST` 指向其他样本位置。
CI 没有这些本地样本，对应测试会跳过，因此 CI 环境覆盖率会略低。
`bash scripts/ci_local.sh` 会将上述两个变量指向不存在的目录，模拟 CI 的样本缺失环境。

本地全量实测 **总覆盖率 82.72%**（3,782 / 4,572 条语句行，终端取整显示 83%），
625 passed、无跳过、20 warnings，耗时 139.92 秒。
警告包括现有的 `slow` 标记、兼容合并多 PCB 视图和未支持图元提示。

按实测行覆盖率升序，最低的五个模块如下（包含可执行入口；空模块不参与排序）：

| 模块 | 覆盖率 | 未覆盖 / 总语句行 | 原因 |
| --- | ---: | ---: | --- |
| `dfm_agent/__main__.py` | 0.00% | 2 / 2 | `python -m dfm_agent` 在测试子进程中执行；本次统计未收集子进程入口的覆盖数据。 |
| `dfm_agent/parser/__main__.py` | 0.00% | 36 / 36 | 多 PCB 命令行入口通过子进程测试，入口、参数解析及错误输出未计入本次统计。 |
| `dfm_agent/quickstart.py` | 33.01% | 69 / 103 | `try` 的演示生成、哈希及完整流程主要在子进程中运行；主测试进程直接调用了部分生成逻辑。 |
| `dfm_agent/mcp_server.py` | 51.76% | 137 / 284 | stdio 协议集成测试启动独立服务进程，消息分发、服务循环和部分异常分支未计入覆盖数据。 |
| `dfm_agent/cli.py` | 54.12% | 156 / 340 | 大量 CLI 集成测试使用子进程；规则目录输出、部分命令分支和错误处理未计入或未触发。 |

这些百分比描述本次命令收集到的语句行执行情况；入口的 0% 不表示缺少端到端测试。
本次没有配置子进程覆盖率收集，也没有排除这些低覆盖率模块。

验证：`python -m ruff check .` 通过；`bash scripts/ci_local.sh` 通过，
602 passed、23 skipped、1 warning（现有未注册的 `slow` 标记），耗时 51.74 秒。
