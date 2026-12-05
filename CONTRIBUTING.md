# 贡献指南

开始前请阅读 [README](README.md)、[测试说明](docs/testing.md)；涉及规则时同时阅读[规则说明](docs/rules.md)和[变异基准](docs/benchmark.md)。提交问题可使用中文缺陷报告或规则需求模板。

## 开发环境

要求 Python 3.10+，CI 配置覆盖 Python 3.10、3.11、3.12。运行时只依赖标准库，开发依赖包含 pytest、pytest-cov 与固定版本的 ruff，以 [pyproject.toml](pyproject.toml) 为准。

在仓库根目录执行（Bash）：

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m dfm_agent --help
```

Windows PowerShell 使用 `.venv\Scripts\Activate.ps1` 激活虚拟环境；以下 Bash 脚本需在 Bash 环境运行。离线夹具测试无需 EDA 客户端或模型密钥。

## 运行测试与静态检查

在仓库根目录执行：

```bash
python -m ruff check .
bash scripts/ci_local.sh
```

ruff 使用仓库中的 Python 3.10 目标、120 列和现有规则配置。`ci_local.sh` 运行 `python -m pytest -q -rs`，将 `DFM_EXAMPLE_PROJECTS`、`DFM_FIELDTEST` 指向不存在的目录，以复现 CI 缺少外部工程的场景；它不运行 ruff，也不自动收集覆盖率。脚本支持追加 pytest 参数，例如：

```bash
bash scripts/ci_local.sh tests/test_rules.py
```

需要本地完整样本或覆盖率时，按[测试说明](docs/testing.md)执行：

```bash
OPENAI_API_KEY='' python -m pytest -q -rs --cov=dfm_agent --cov-report=term-missing --cov-report=xml
```

此命令生成 `coverage.xml`。可用 `DFM_EXAMPLE_PROJECTS` 和 `DFM_FIELDTEST` 指定本地样本目录；外部样本缺失时相关测试会跳过，提交说明中应记录跳过原因，不能将跳过写成已验证。

## 新增规则

每条新增规则必须同时提供来源、测试与基准注入：

1. **来源与适用范围**：在 [jlc_default.json](dfm_agent/rules/jlc_default.json) 与[规则说明](docs/rules.md)记录规则 ID、单位、阈值、严重级别、层数、铜厚、工艺及几何近似。提供支持该阈值的官方来源链接、原文摘句和核对日期；只有实际核实后才能标记 `verified: true`。没有可核实官方依据时，明确使用 `source_url: "unverified"`、`verified: false`，说明经验值、启发式或近似的依据与局限，不得表述为官方制造限值。
2. **测试**：在 `tests/` 增加独立可运行的规则测试，覆盖违规、合格对照、阈值边界与适用档位；涉及解析、报告或修复时增加对应回归用例。自动修复还需证明目标告警消失、连接关系保持、全板无新增或恶化告警，以及失败时拒绝或回滚。
3. **基准注入**：在 [benchmarks/mutate.py](benchmarks/mutate.py) 的规则集合和变异逻辑中加入新规则，构造固定种子下可复现的缺陷与配对合格对照，并在 [tests/test_benchmark.py](tests/test_benchmark.py) 增加验证。标签应由注入尺寸和阈值独立生成，不从检查器输出反推；保留原工程，对未标注交互告警单列。必要时同步 [benchmarks/run.py](benchmarks/run.py) 的评价与报告逻辑。

有官方示例时，在仓库根目录复现基准（先将示例目录替换为实际路径）：

```bash
python -m benchmarks.run --examples-root /absolute/example-projects --seed 20261204 --n 3 --repeats 5 --output /tmp/dfm-benchmark-results.json --doc /tmp/dfm-benchmark.md
```

基准命令缺少示例会报错，相应 pytest 用例会跳过。缺样本时仍需提交基准注入与无需外部样本的测试，并明确记录基准未运行；不得伪造指标。基准标签范围内的结果不能代表全板准确率或制造验收。

## 提交变更说明

说明触发问题、修改后的行为、验证命令及结果、未验证范围。规则变更附上来源、正反例和基准结果或未运行原因。工程与报告样本应脱敏，不包含密钥；软件测试、格式校验与桌面原生 DRC 的验证结论应分别说明。
