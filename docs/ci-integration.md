# 在硬件仓库中接入 SARIF

以下是供硬件仓库采用的 GitHub Actions 示例，未在其他仓库验证。
本仓库另有 `.github/workflows/dfm-sarif.yml`，在 push/PR 到 main 时生成演示工程并上传 SARIF。
将工作流保存为硬件仓库的 `.github/workflows/dfm.yml`，并把 `hardware/board.eprj3`
替换为该仓库中的实际工程相对路径。示例从本项目 Git 仓库安装；需要可复现构建时，
可在安装 URL 后追加 `@<提交 SHA>` 固定版本。

```yaml
name: PCB DFM
on:
  push:
  pull_request:

permissions:
  contents: read
  security-events: write

jobs:
  dfm:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Install dfm-agent
        run: python -m pip install 'git+https://github.com/318973613/jilc-dfm-agent.git'
      - name: Check PCB
        run: |
          dfm-agent check hardware/board.eprj3 --format sarif > dfm.sarif
      - name: Upload SARIF to code scanning
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: dfm.sarif
          category: pcb-dfm
```

目标仓库须支持并启用 GitHub code scanning，上传需要 `security-events: write`；
来自 fork 的拉取请求可能受到令牌写权限限制，应按仓库策略配置触发条件。

也可在硬件仓库根目录手工生成文件：

```bash
python -m pip install 'git+https://github.com/318973613/jilc-dfm-agent.git'
dfm-agent check hardware/board.eprj3 --format sarif > dfm.sarif
```

输出为 SARIF 2.1.0，每条违规对应一个 result，`error` 映射为错误，其余规则严重级别
映射为 `warning`。消息为中文，`tool.driver.rules` 记录实际工艺配置的阈值和来源，
`observed_thresholds` 补充按图元计算的实际阈值。启用 `--heuristics` 后，启发式结果也以
warning 输出，角度阈值保留度数单位。

每个 PCB 对应一个 run。工程文件 URI 相对于运行命令时的工作目录，并进行 URI 编码；
请在硬件仓库根目录执行命令以便上传后正确关联工程。逻辑位置保存图元 ID，完整名称包含
PCB 名称，坐标以毫米存入 location 的 `properties.coordinates_mm`，不伪造源代码行号。
图元 ID 沿用解析后模型的索引标识，工程修改后可能变化。Code scanning 的具体展示以 GitHub
对硬件文件和逻辑位置的支持为准。

发现违规时命令仍按现有行为退出 0；读取或检查失败退出 2。此工作流上传检查结果，
不会自动把违规数作为构建失败门槛。SARIF 序列化与本地测试均无需下载 schema。
