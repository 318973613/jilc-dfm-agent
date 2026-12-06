# ruff: noqa: E501
"""Build the dependency-free GitHub Pages review site.

The page is assembled from the same offline quickstart used by the project
documentation.  The generated files are deliberately kept in ``site/`` so
GitHub Pages can publish the directory as-is.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from dfm_agent.parser import parse
from dfm_agent.quickstart import run_quickstart
from dfm_agent.render import render
from dfm_agent.rules.engine import check
from dfm_agent.sarif import to_sarif

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _field_fix_card(report: Path) -> str:
    """Render only a complete, consistent opening summary; never invent counts."""
    try:
        opening = report.read_text(encoding="utf-8").split("\n## ", 1)[0]
    except (OSError, UnicodeError):
        return ""
    totals = re.search(r"本次\s*(\d+)\s*个工程违规总数：修前\s*(\d+)\s*→\s*修后\s*(\d+)。", opening)
    written = re.search(r"成功写回并经副本复检确认消除目标违规的动作共\s*(\d+)\s*项。", opening)
    hashes = re.search(r"原文件 SHA-256 不变：\s*(\d+)\s*/\s*(\d+)，原文件全部不变。", opening)
    remaining = re.search(r"^主要剩余人工类别：(.+)。\s*$", opening, re.MULTILINE)
    if not all((totals, written, hashes, remaining)):
        return ""
    projects, before, after = map(int, totals.groups())
    applied = int(written[1])
    unchanged, checked = map(int, hashes.groups())
    # A single written action can resolve multiple findings.
    if not (projects > 0 and unchanged == checked == projects and before >= after):
        return ""
    categories = escape(remaining[1])
    return f"""<section class="card" id="field-fix"><h2>真实板端到端离线结果</h2>
    <p>{projects} 个公开开源工程：离线检查 <strong>{before} → {after}</strong> 条违规；
      <strong>{applied}</strong> 项自动修复写回副本，并经副本复检确认消除目标违规；原文件 SHA-256 <strong>{unchanged}/{checked}</strong> 不变。</p>
    <p class="muted">主要剩余人工类别：{categories}。间距类需重新布线或移动焊盘并复核网络，其他未通过安全闸门的动作保留人工处理。</p>
    <p><strong>离线已验证，桌面DRC待验证</strong>；离线复检不等同于原生 DRC 或制造验收。无安全可写动作且未生成副本时，修后计数沿用原工程检查结果。</p>
    <div class="links"><a class="button" href="docs/field-fix.md">逐工程结果与原文件散列</a><a class="button" href="docs/fix.md">修复安全闸门与写回边界</a></div>
  </section>"""


def _page_html(summary: dict, diff_counts: dict, diff_markdown: str, field_fix_card: str = "") -> str:
    before = summary["violations_before"]
    after = summary["violations_after"]
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>dfm-agent · 在线体验</title>
  <style>
    :root {{ --ink:#eaf2f2; --muted:#9eb5b5; --bg:#071116; --panel:#102127; --line:#244149;
      --cyan:#4ce5ed; --green:#49e2a0; --orange:#ffae57; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; color:var(--ink); background:radial-gradient(circle at 12% 0%,#14333a,var(--bg) 42%);
      font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; }}
    main {{ max-width:1160px; margin:auto; padding:clamp(24px,5vw,72px) 20px; }}
    header {{ padding-bottom:28px; }}
    .eyebrow {{ color:var(--cyan); letter-spacing:.14em; text-transform:uppercase; font-size:12px; }}
    h1 {{ max-width:800px; margin:12px 0; font-size:clamp(34px,6vw,68px); line-height:1.08; letter-spacing:-.04em; }}
    .lead {{ max-width:720px; color:var(--muted); font-size:clamp(18px,2.4vw,24px); margin:0; }}
    .metrics {{ display:flex; align-items:center; gap:24px; margin:34px 0 0; flex-wrap:wrap; }}
    .metric {{ border-left:3px solid var(--orange); padding-left:14px; min-width:120px; }}
    .metric.after {{ border-color:var(--green); }}
    .metric strong {{ display:block; font-size:clamp(48px,7vw,76px); line-height:1; color:var(--orange); }}
    .metric.after strong {{ color:var(--green); }}
    .arrow {{ color:var(--muted); font-size:34px; }}
    .card {{ background:color-mix(in srgb,var(--panel) 90%,transparent); border:1px solid var(--line); border-radius:18px;
      padding:clamp(18px,3vw,32px); margin-top:24px; box-shadow:0 18px 60px #0003; }}
    h2 {{ margin:0 0 8px; font-size:clamp(22px,3vw,32px); }}
    .muted {{ color:var(--muted); margin-top:0; }}
    .boards {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:18px; margin-top:22px; }}
    figure {{ margin:0; min-width:0; }}
    figcaption {{ color:var(--muted); margin:0 0 8px; font-weight:600; }}
    figure img {{ display:block; width:100%; height:auto; background:#0b151a; border:1px solid var(--line); border-radius:10px; }}
    .links {{ display:flex; flex-wrap:wrap; gap:12px; margin-top:18px; }}
    a {{ color:var(--cyan); }}
    .button {{ display:inline-block; padding:9px 14px; border:1px solid #36727a; border-radius:999px; text-decoration:none; }}
    .button:hover {{ background:#18353b; }}
    iframe {{ display:block; width:100%; min-height:560px; margin-top:18px; border:1px solid var(--line); border-radius:10px; background:white; }}
    pre {{ overflow:auto; margin:16px 0 0; padding:18px; border-radius:10px; color:#d8ffff; background:#061014; border:1px solid var(--line); }}
    code {{ color:var(--cyan); }}
    .diff-content {{ white-space:pre-wrap; overflow-wrap:anywhere; }}
    .step code {{ overflow-wrap:anywhere; }}
    .steps {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; margin-top:18px; }}
    .step {{ padding:16px; border:1px solid var(--line); border-radius:12px; }}
    .step b {{ display:block; color:var(--green); margin-bottom:4px; }}
    footer {{ color:var(--muted); padding:32px 0 0; font-size:14px; }}
    @media (max-width:700px) {{ main {{ padding:28px 14px; }} .boards,.steps {{ grid-template-columns:1fr; }}
      .arrow {{ transform:rotate(90deg); }} iframe {{ min-height:460px; }} }}
  </style>
</head>
<body><main>
  <header>
    <div class="eyebrow">DFM AGENT · OFFLINE DEMO</div>
    <h1>把 PCB 制造风险变成可复核的修复副本。</h1>
    <p class="lead">无需安装 EDA 或模型密钥，打开本页即可查看同一套离线规则如何把演示板从 {before} 项违规带到 {after} 项，并保留报告、SARIF 与 JSON 证据。</p>
    <nav class="links" aria-label="演示导航"><a class="button" href="#manual-guide">人工修复清单</a><a class="button" href="#version-diff">版本对比</a></nav>
    <div class="metrics" aria-label="修复前后违规数量">
      <div class="metric"><span>修复前</span><strong>{before}</strong><span>项违规</span></div>
      <span class="arrow" aria-hidden="true">→</span>
      <div class="metric after"><span>修复后</span><strong>{after}</strong><span>项违规，剩余项人工复核</span></div>
    </div>
  </header>

  {field_fix_card}

  <section class="card"><h2>一眼看懂 {before} → {after}</h2><p class="muted">板图由现有解析器与 PCB 主题渲染器生成；橙色标记对应检查结果。</p>
    <div class="boards">
      <figure><figcaption>修复前 · {before} 项</figcaption><img src="board_before.svg" alt="修复前 PCB 板图"></figure>
      <figure><figcaption>修复后 · {after} 项</figcaption><img src="board_after.svg" alt="修复后 PCB 板图"></figure>
    </div>
  </section>

  <section class="card"><h2>报告与机器可读结果</h2><p class="muted">报告保留违规明细、修复计划和前后对比；SARIF 可用于 CI，JSON 便于继续处理。</p>
    <div class="links"><a class="button" href="report.html">打开完整 HTML 报告</a><a class="button" href="results.json">查看汇总 JSON</a><a class="button" href="results.sarif">查看 SARIF</a></div>
    <iframe src="report.html" title="DFM HTML 报告预览"></iframe>
  </section>

  <section class="card" id="manual-guide"><h2>人工修复清单</h2>
    <p class="muted">对演示修复副本实际运行 guide --format html，查看剩余违规的定位、操作建议和复核步骤。</p>
    <div class="links"><a class="button" href="guide.html">打开完整人工修复清单</a></div>
    <iframe src="guide.html" title="人工修复清单预览" loading="lazy"></iframe>
  </section>

  <section class="card" id="version-diff"><h2>版本对比</h2>
    <p>已解决 <strong>{diff_counts['resolved']}</strong> / 新增 <strong>{diff_counts['added']}</strong> / 仍存在 <strong>{diff_counts['persisting']}</strong></p>
    <p class="muted">以下为本次 try 流程生成的 diff.md 内容，工程路径已转换为演示相对路径。</p>
    <div class="links"><a class="button" href="diff.md">查看 diff.md</a><a class="button" href="diff.json">查看对比 JSON</a></div>
    <pre class="diff-content">{escape(diff_markdown)}</pre>
  </section>

  <section class="card"><h2>三步本地运行</h2>
    <div class="steps"><div class="step"><b>01 · 安装</b><code>git clone https://github.com/318973613/jilc-dfm-agent<br>cd jilc-dfm-agent<br>python -m pip install -e .</code></div>
      <div class="step"><b>02 · 体验</b><code>python -m dfm_agent try --format eprj3 -o out</code></div>
      <div class="step"><b>03 · 查看</b><code>打开 out/report.html</code></div></div>
    <div class="links"><a href="README.md">README</a><a href="docs/judging.md">验收表与评审说明</a><a href="docs/mcp.md">MCP 文档</a></div>
  </section>
  <footer>本页是仓库内置演示的静态快照。规则结果受解析覆盖范围限制，不等同于原生 DRC 或制造验收。</footer>
</main></body></html>
"""


def build_site(destination: Path = SITE) -> Path:
    """Generate all publishable assets and return the site directory."""
    destination = Path(destination).resolve()
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="dfm-agent-site-") as temp_name:
        work = Path(temp_name) / "demo"
        summary = run_quickstart(work, project_format="eprj3")
        source = work / "demo.eprj3"
        fixed = work / "demo_fixed.eprj3"
        subprocess.run(
            [sys.executable, "-m", "dfm_agent", "guide", str(fixed), "--format", "html", "-o", str(destination / "guide.html")],
            check=True,
            cwd=ROOT,
        )
        before_board = parse(source)
        after_board = parse(fixed)
        before = check(before_board, profile="auto")
        after = check(after_board, profile="auto")
        render(before_board, destination / "board_before.svg", before, theme="pcb")
        render(after_board, destination / "board_after.svg", after, theme="pcb")
        for name in ("report.html", "check_before.json", "check_after.json", "fix_apply.json", "fix_dry_run.json", "stats.json", "summary.json", "diff.json", "diff.md"):
            source_file = work / name
            if name in ("fix_apply.json", "diff.json", "diff.md"):
                # The CLI records its temporary writeback path.  Keep the
                # evidence useful while making repeated site builds byte stable.
                normalized = source_file.read_text(encoding="utf-8").replace(str(work), "demo")
                (destination / name).write_text(normalized, encoding="utf-8")
            else:
                shutil.copy2(source_file, destination / name)
        (destination / "docs").mkdir()
        shutil.copy2(ROOT / "README.md", destination / "README.md")
        for name in ("judging.md", "mcp.md", "field-fix.md", "fix.md"):
            source_doc = ROOT / "docs" / name
            if source_doc.is_file():
                shutil.copy2(source_doc, destination / "docs" / name)
        _write_json(destination / "results.json", {"summary": summary, "before": before, "after": after})
        _write_json(destination / "results.sarif", to_sarif(before, Path("demo.eprj3")))
        diff_counts = json.loads((destination / "diff.json").read_text(encoding="utf-8"))["counts"]
        diff_markdown = (destination / "diff.md").read_text(encoding="utf-8")
        (destination / "index.html").write_text(
            _page_html(summary, diff_counts, diff_markdown, _field_fix_card(ROOT / "docs" / "field-fix.md")),
            encoding="utf-8",
        )
    return destination


if __name__ == "__main__":
    build_site()
    print(f"已生成静态体验页：{SITE}")
