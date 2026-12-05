from collections import Counter

from benchmarks.mutate import RULES
from scripts.accuracy_bench import build_cases, evaluate, main, markdown


def test_accuracy_fixtures_cover_configured_positive_and_boundary_cases():
    board, labels, rules = build_cases()

    assert len(labels) == 2 * len(RULES)
    assert Counter(label["rule_id"] for label in labels) == Counter({rule: 2 for rule in RULES})
    for rule in RULES:
        cases = [label for label in labels if label["rule_id"] == rule]
        positive, control = next(case for case in cases if case["defective"]), next(
            case for case in cases if not case["defective"]
        )
        assert positive["measured_mm"] < rules[rule]["threshold"]
        if rule == "keepout_violation":
            assert 0 < control["measured_mm"] == 2e-9
        else:
            assert control["measured_mm"] == rules[rule]["threshold"]
        assert control["boundary_control"] is True
    assert len(board.board_outline) == 1


def test_accuracy_bench_scores_boundary_controls_without_false_alarms():
    result = evaluate()

    for counts in result["metrics"].values():
        assert counts["tp"] == 1
        assert counts["fp"] == 0
        assert counts["fn"] == 0
        assert counts["tn"] == 1
        assert counts["precision"] == counts["recall"] == 1


def test_accuracy_markdown_includes_threshold_sources_and_confusion_counts():
    result = evaluate()
    doc = markdown({**result, "seed": 20261205})

    assert "| 规则 | 阈值来源 | 正例数 | 反例数 | TP | FP | FN | 精确率 | 召回率 |" in doc
    assert "dfm_agent/rules/jlc_default.json#min_track_width.profile_thresholds_mm[2layer]" in doc
    assert "| min_track_width |" in doc
    assert "| 1 | 1 | 1 | 0 | 0 | 100.0% | 100.0% |" in doc


def test_accuracy_cli_writes_reproducible_document(tmp_path):
    output = tmp_path / "accuracy.md"

    assert main(["--output", str(output)]) == 0
    assert output.read_text(encoding="utf-8") == markdown({**evaluate(), "seed": 20261205})
