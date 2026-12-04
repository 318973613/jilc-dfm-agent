模型调用失败（RuntimeError: HTTP 403: client_not_allowed: 本站仅支持编程客户端使用：Codex、Claude Code、OpenCode、ZCode、DeepSeek Harness、Hermes Agent、Minis、WorkBuddy、Cursor、pi/omp、Qoder、Kilo、Cline、Roo、Trae、GitHub Copilot、Grok CLI。脚本、SDK 直连和第三方聊天客户端暂不支持），以下采用离线模板。

# DFM 检查报告

项目：`/home/sandbox/LCEDA-Pro/example-projects/示例工程_快速入门.eprj2`

需求：请调用stats、check和fix_dry_run工具，用中文生成简明DFM报告，明确原始check违规总数并按规则列数量，与修复后数量分开。不要修改板。

规则引擎发现 **6 条违规**。

修复计划摘要：该违规不在安全自动修复范围；该违规不在安全自动修复范围；该违规不在安全自动修复范围；该违规不在安全自动修复范围；该违规不在安全自动修复范围；该违规不在安全自动修复范围

规则引擎结果为准，所有修复仅为 dry-run。

---

调用记录：model=`gpt-6.1-sol`；wire=`responses`；status=offline；开始 UTC=2026-12-04T16:55:34.370785+00:00；完成 UTC=2026-12-04T16:55:35.669716+00:00；HTTP 请求=1；工具调用=0（无）；profile=2layer；edge=cnc；确定性 check 违规数=6。
