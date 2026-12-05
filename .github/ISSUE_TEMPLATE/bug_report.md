---
name: 缺陷报告
about: 报告可复现的解析、检查、修复或报告问题
title: "[缺陷] "
labels: ''
assignees: ''
---

## 问题描述

请说明问题及影响；规则误报或漏检请填写规则 ID、对象和判断依据。

## 运行环境

- 操作系统：
- Python 版本（`python --version`）：
- 仓库版本或提交号：
- 输入格式及 PCB 名称/序号：
- 实际使用的工艺参数（如 `--profile`、`--edge`、`--process`、`--copper`）：
- 如涉及桌面或模型：客户端版本、模型厂商与模型名（不要提供密钥）：

## 最小复现步骤

1. 准备脱敏工程或最小 Board JSON，说明文件来源。
2. 在仓库根目录执行以下命令（请替换成实际命令）：

```bash
python -m dfm_agent check tests/fixtures/bad_board.json --profile 2layer --edge cnc
```

3. 说明触发问题所需的其他步骤。

## 预期行为

请说明预期结果；涉及制造阈值时附官方来源，未核实的判断请标记 `unverified`。

## 实际行为与证据

粘贴实际输出、退出码、异常堆栈及相关 JSON 字段；如有截图或报告请附上。检查命令成功返回 0 不代表无违规，请同时提供 `violations`。涉及修复时说明输入、副本、动作状态及复检差异。

```text
在此粘贴脱敏日志
```

## 测试与补充信息

如已运行，请填写以下检查的结果和跳过原因；未运行请注明：

```bash
python -m ruff check .
bash scripts/ci_local.sh
```

- 是否使用外部工程样本、是否仅在某种格式或某块 PCB 出现：
- 最小复现附件或链接（请移除密钥、个人信息及无权公开的工程内容）：
- 如涉及桌面 DRC 或 Gerber，提供实际验证记录：
