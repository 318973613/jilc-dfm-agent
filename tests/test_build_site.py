"""Checks for the static, reproducible GitHub Pages artifact."""

import json
import re
import subprocess
import sys
from html import escape

from scripts import build_site as builder
from scripts.build_site import build_site


def test_field_fix_card_accepts_measured_actions_resolving_multiple_findings(tmp_path):
    report = tmp_path / "field-fix.md"
    report.write_text(
        "本次 1 个工程违规总数：修前 406 → 修后 48。\n"
        "成功写回并经副本复检确认消除目标违规的动作共 357 项。\n"
        "原文件 SHA-256 不变：1/1，原文件全部不变。\n"
        "主要剩余人工类别：`min_clearance`。\n",
        encoding="utf-8",
    )
    card = builder._field_fix_card(report)
    assert 'id="field-fix"' in card
    assert "406 → 48" in card
    assert "<strong>357</strong> 项自动修复" in card


def test_build_site_contains_expected_artifacts(tmp_path):
    site = build_site(tmp_path / "site")
    expected = {
        "index.html",
        "board_before.svg",
        "board_after.svg",
        "report.html",
        "guide.html",
        "diff.md",
        "diff.json",
        "results.json",
        "results.sarif",
        "check_before.json",
        "check_after.json",
        "README.md",
        "docs/judging.md",
        "docs/mcp.md",
    }
    assert all((site / name).is_file() and (site / name).stat().st_size for name in expected)


def test_index_has_real_counts_and_only_local_resources(tmp_path):
    site = build_site(tmp_path / "site")
    index = (site / "index.html").read_text(encoding="utf-8")
    summary = json.loads((site / "summary.json").read_text(encoding="utf-8"))
    before, after = summary["violations_before"], summary["violations_after"]
    assert f"<strong>{before}</strong>" in index
    assert f"<strong>{after}</strong>" in index
    assert f"一眼看懂 {before} → {after}" in index
    assert '<nav class="links" aria-label="演示导航">' in index
    for section in ("manual-guide", "version-diff"):
        assert f'href="#{section}"' in index
        assert f'id="{section}"' in index
    assert 'href="guide.html"' in index
    assert 'src="guide.html"' in index
    assert 'href="diff.md"' in index
    # External documentation links are intentionally avoided in the published
    # page; every resource needed for the experience is in the artifact.
    assert not re.search(r"(?:src|href)\s*=\s*[\"']https?://", index, re.IGNORECASE)


def test_build_site_is_repeatable(tmp_path):
    site = tmp_path / "site"
    build_site(site)
    first = {path.relative_to(site): path.read_bytes() for path in site.rglob("*") if path.is_file()}
    build_site(site)
    second = {path.relative_to(site): path.read_bytes() for path in site.rglob("*") if path.is_file()}
    assert first == second


def test_publishes_actual_guide_and_try_diff(tmp_path, monkeypatch):
    expected = {}
    quickstart = builder.run_quickstart

    def capture_quickstart(work, **kwargs):
        summary = quickstart(work, **kwargs)
        # Independently run the public CLI on the repaired project, before the
        # builder's temporary directory disappears. Compare the complete page.
        expected["guide"] = subprocess.run(
            [sys.executable, "-m", "dfm_agent", "guide", str(work / "demo_fixed.eprj3"), "--format", "html"],
            check=True, capture_output=True, text=True, encoding="utf-8",
        ).stdout
        for name in ("diff.md", "diff.json"):
            expected[name] = (work / name).read_text(encoding="utf-8").replace(str(work), "demo")
        return summary

    monkeypatch.setattr(builder, "run_quickstart", capture_quickstart)
    site = build_site(tmp_path / "site")
    assert (site / "guide.html").read_text(encoding="utf-8") == expected["guide"]
    assert 'class="finding"' in expected["guide"]
    for name in ("diff.md", "diff.json"):
        assert (site / name).read_text(encoding="utf-8") == expected[name]
    diff = json.loads(expected["diff.json"])
    assert diff["counts"] == {key: len(diff[key]) for key in ("resolved", "added", "persisting")}
    assert diff["counts"] == {"resolved": 2, "added": 0, "persisting": 2}
    index = (site / "index.html").read_text(encoding="utf-8")
    assert escape(expected["diff.md"]) in index
    for key, label in (("resolved", "已解决"), ("added", "新增"), ("persisting", "仍存在")):
        assert f"{label} <strong>{diff['counts'][key]}</strong>" in index


def test_page_uses_supplied_counts_and_escapes_diff():
    index = builder._page_html(
        {"violations_before": 17, "violations_after": 13},
        {"resolved": 7, "added": 3, "persisting": 10},
        '<script>alert("diff")</script> & evidence',
    )
    assert "一眼看懂 17 → 13" in index
    assert "已解决 <strong>7</strong> / 新增 <strong>3</strong> / 仍存在 <strong>10</strong>" in index
    assert '<script>alert("diff")</script>' not in index
    assert escape('<script>alert("diff")</script> & evidence') in index
