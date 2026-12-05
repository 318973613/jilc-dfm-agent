"""Checks for the static, reproducible GitHub Pages artifact."""

import re

from scripts.build_site import build_site


def test_build_site_contains_expected_artifacts(tmp_path):
    site = build_site(tmp_path / "site")
    expected = {
        "index.html",
        "board_before.svg",
        "board_after.svg",
        "report.html",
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
    index = (build_site(tmp_path / "site") / "index.html").read_text(encoding="utf-8")
    assert re.search(r">\s*4\s*<", index)
    assert re.search(r">\s*2\s*<", index)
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
