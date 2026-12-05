import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from dfm_agent.agent.client import TOOLS, OpenAIClient
from dfm_agent.cli import stats
from dfm_agent.fix import apply_plan, plan
from dfm_agent.fix.suggestions import suggestion_text
from dfm_agent.rules.engine import check, load_rules

SYSTEM = (
    "人工项必须转述 fix_dry_run.plan.manual_suggestions 建议文本，仅供用户人工处理，禁止自动移动。"
    "你是DFM报告助手。规则引擎结论为准，LLM只能规划与解释，不得改判。用中文Markdown报告。"
    "优先处理 below_limit。below_recommended 表示可生产但非常规/可能加费，应说明风险并建议评估，不能称为违规必改。"
    "对 drill_to_board_edge 违规，需用中文说明孔边距不足可能导致板边材料不足、钻孔或分板时崩边并影响制造良率；"
    "建议人工移动孔位或评估调整板框，安全闸门标为人工处理，禁止自动移动孔位或修改板框。"
)


def _offline_drill_findings(report, fix):
    actions = {action.get("target"): action for action in fix["actions"]}
    findings = []
    for violation in report["violations"]:
        if violation.get("rule_id") != "drill_to_board_edge":
            continue
        object_id = violation.get("object_id", violation.get("object", "未知孔"))
        hole_kind = "过孔" if object_id.startswith("via:") else "通孔焊盘"
        action = actions.get(object_id, {})
        gate = "人工处理" if action.get("action") == "manual_review" else "需人工复核"
        findings.append(
            f"- **规则中文名：钻孔/过孔孔壁至板边间距**（drill_to_board_edge）：{hole_kind} "
            f"孔壁距板边 {violation['measured_mm']} mm，筛查阈值 {violation['threshold_mm']} mm。\n"
            "  制造影响：板边剩余材料过薄可能造成钻孔加工或分板时崩边，降低板边强度和制造良率；"
            "该孔壁间距是近似筛查值，专用制造限值仍需向厂家确认。\n"
            f"  建议人工移动孔位，或经设计评估后调整板框并重新检查。安全闸门：{gate}"
            "（不自动移动孔位或修改板框）。"
        )
    return "\n\n钻孔至板边违规说明：\n\n" + "\n\n".join(findings) if findings else ""


def run(board, request, project, client=None, output_dir="reports", profile=None, edge="cnc"):
    client = client or OpenAIClient()
    started = datetime.now(timezone.utc).isoformat()
    layers, selected = load_rules(profile=profile, edge=edge)
    report = check(board, profile=profile, edge=edge)
    report["tier_counts"] = {
        tier: sum(v.get("tier") == tier for v in report["violations"])
        for tier in ("below_limit", "below_recommended")
    }
    # Resolve overrides once so all fix tools use the same thresholds as check.
    with TemporaryDirectory(prefix="dfm-agent-rules-") as temp:
        path = Path(temp) / "rules.json"
        resolved = [
            {
                k: v
                for k, v in r.items()
                if k
                not in (
                    "profile_thresholds_mm",
                    "copper_thresholds_mm",
                    "edge_thresholds_mm",
                    "profile_min_diameters_mm",
                )
            }
            for r in selected
        ]
        path.write_text(json.dumps({"rules": resolved}), encoding="utf-8")
        fix = plan(board, path, layers)
        _, verified = apply_plan(board, fix, path, layers)
    tool_calls = []
    api_requests = 0
    live = False
    data = {"stats": stats(board), "check": report, "fix_dry_run": {"plan": fix, "verification": verified}}

    def tool(name, args):
        tool_calls.append(name)
        if name == "stats":
            return data["stats"]
        if name == "check":
            return data["check"]
        if name == "bom_check":
            from dfm_agent.bom import check as bom_check

            return bom_check(args.get("source"), "data/jlc_parts_snapshot.csv")
        if name == "fix_dry_run":
            return data["fix_dry_run"]
        if name == "explain_rule":
            return next((r for r in selected if r["id"] == args.get("rule_id")), {"error": "unknown rule"})
        return {"error": "unknown tool"}

    text = None
    if client.key:
        try:
            if client.api == "responses":
                inputs = [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": request + " 项目：" + str(project)},
                ]
                for _ in range(5):
                    api_requests += 1
                    resp = client.post(
                        {
                            "model": client.model,
                            "input": inputs,
                            "tools": [
                                {
                                    "type": "function",
                                    "name": x["function"]["name"],
                                    "description": x["function"]["description"],
                                    "parameters": x["function"]["parameters"],
                                }
                                for x in TOOLS
                            ],
                        }
                    )
                    calls = [x for x in resp.get("output", []) if x.get("type") == "function_call"]
                    if not calls:
                        text = "\n".join(
                            x.get("text", "")
                            for x in resp.get("output", [])
                            if x.get("type") == "message"
                            for x in x.get("content", [])
                        )
                        live = bool(text)
                        break
                    inputs += resp["output"]
                    for c in calls:
                        inputs.append(
                            {
                                "type": "function_call_output",
                                "call_id": c["call_id"],
                                "output": json.dumps(
                                    tool(c["name"], json.loads(c.get("arguments", "{}"))), ensure_ascii=False
                                ),
                            }
                        )
            else:
                msgs = [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": request + " 项目：" + str(project)},
                ]
                for _ in range(5):
                    api_requests += 1
                    resp = client.post({"model": client.model, "messages": msgs, "tools": TOOLS, "tool_choice": "auto"})
                    msg = resp["choices"][0]["message"]
                    msgs.append(msg)
                    if not msg.get("tool_calls"):
                        text = msg.get("content", "")
                        live = bool(text)
                        break
                    for c in msg["tool_calls"]:
                        result = tool(c["function"]["name"], json.loads(c["function"].get("arguments") or "{}"))
                        msgs.append(
                            {"role": "tool", "tool_call_id": c["id"], "content": json.dumps(result, ensure_ascii=False)}
                        )
        except Exception as e:
            text = f"模型调用失败（{type(e).__name__}: {e}），以下采用离线模板。\n\n"
    if not text or "以下采用离线模板" in text:
        prefix = text or (
            "离线模板（模型未返回正文）。\n\n" if client.key else "离线模板（未调用模型；当前未配置 API 密钥）。\n\n"
        )
        count = len(report["violations"])
        tier_counts = report["tier_counts"]
        actions = fix["actions"]
        summary = "；".join(a.get("reason", "需人工复核") for a in actions) or "当前无修复动作。"
        text = prefix + (
            f"# DFM 检查报告\n\n项目：`{project}`\n\n需求："
            f"{request}\n\n规则引擎发现 **{count} 条违规/检查项**"
            f"（低于极限 {tier_counts['below_limit']} 条，低于推荐 {tier_counts['below_recommended']} 条）。"
            f"\n\n修复计划摘要：{summary}\n\n规则引擎结果为准，所有修复仅为 "
            f"dry-run。"
        ) + _offline_drill_findings(report, fix)
    if fix["manual_suggestions"]:
        text += "\n\n人工处理建议（仅供人工参考，不自动移动；移动后需复检）：\n\n" + "\n".join(
            "- " + suggestion_text(item) for item in fix["manual_suggestions"]
        )
    completed = datetime.now(timezone.utc).isoformat()
    text += (
        f"\n\n---\n\n调用记录：model=`{client.model}`；wire=`{client.api}`；"
        f"status={'live' if live else 'offline'}；开始 UTC={started}；完成 UTC={completed}；"
        f"HTTP 请求={api_requests}；工具调用={len(tool_calls)}（{', '.join(tool_calls) or '无'}）；"
        f"profile={layers}layer；edge={edge}；确定性 check 违规数={len(report['violations'])}。"
    )
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    dest = Path(output_dir) / (Path(project).stem + "_agent_report.md")
    dest.write_text(text + "\n", encoding="utf-8")
    return dest, text
