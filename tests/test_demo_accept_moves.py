"""Small evidence fixtures: parsing must never need Pillow or render a movie."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/demo"))
from accept_moves_scene import load_evidence, narration, parse_evidence  # noqa: E402


@pytest.fixture
def documents():
    findings, suggestions, actions = [], [], []
    for rule, target, measured, delta, source in (
        ("copper_to_board_edge", "track:8", 0.091, [0, 0.254], [[10, 0.2], [20, 0.2]]),
        ("drill_to_board_edge", "via:9", -0.8, [-1.27, 0], [[80.8, 30]]),
    ):
        destination = [[p[i] + delta[i] for i in range(2)] for p in source]
        findings.append(dict(rule_id=rule, object=target, measured_mm=measured, threshold_mm=0.4))
        suggestions.append(
            dict(
                rule_id=rule,
                object=target,
                status="computed",
                move=dict(
                    target=target,
                    delta_mm=delta,
                    delta_mil=[v / 0.0254 for v in delta],
                    from_mm=source,
                    target_mm=destination,
                ),
            )
        )
        actions.append(
            dict(
                rule_id=rule,
                target=target,
                status="applied",
                action="move",
                reason="用户确认，闸门通过",
                after={target: destination},
            )
        )
    default = dict(
        manual_suggestions=suggestions,
        verification=dict(
            violations_before=7, violations_after=len(findings), network_unchanged=True, remaining_violations=findings
        ),
        writeback=dict(output="fixed.eprj3", manual_actions=[], note="副本已复检"),
    )
    accepted = copy.deepcopy(default)
    accepted["verification"].update(violations_after=0, remaining_violations=[], actions=actions)
    summary = dict(
        violations_before=7,
        violations_after=len(findings),
        original_unchanged=True,
        original_sha256="a" * 64,
        format="eprj3",
        profile="test",
    )
    moves_summary = dict(summary, violations_after=0)
    return default, summary, accepted, moves_summary


def test_counts_measurements_vectors_and_narration_come_from_json(documents):
    e = parse_evidence(*documents)
    assert (e.before, e.default_after, e.accepted_after) == (7, 2, 0)
    assert e.moves[0].measured == 0.091
    assert e.moves[0].threshold == 0.4
    assert e.moves[0].delta == (0, 0.254)
    assert e.moves[1].delta_mil == (-50, 0)
    assert e.moves[1].target == "via:9"
    assert "从7到2" in narration(e) and "降至0" in narration(e)
    assert len(narration(e)) <= 60


def test_load_requires_all_four_files(tmp_path, documents):
    paths = [tmp_path / folder / name for folder in ("out", "out_moves") for name in ("fix_apply.json", "summary.json")]
    for path, doc in zip(paths, documents, strict=True):
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    assert load_evidence(tmp_path) == parse_evidence(*documents)
    for path in paths:
        saved = path.read_text()
        path.unlink()
        with pytest.raises(FileNotFoundError):
            load_evidence(tmp_path)
        path.write_text(saved)


@pytest.mark.parametrize(
    "index,path,value",
    [
        (1, ("violations_before",), 4),
        (1, ("violations_before",), True),
        (1, ("original_unchanged",), False),
        (1, ("original_sha256",), "invalid"),
        (3, ("original_sha256",), "b" * 64),
        (2, ("verification", "network_unchanged"), False),
        (2, ("verification", "violations_after"), 1),
        (2, ("writeback", "note"), "未验证"),
        (2, ("writeback", "manual_actions"), [{}]),
        (2, ("verification", "actions", 0, "status"), "manual_review"),
        (2, ("verification", "actions", 0, "reason"), "未知"),
        (2, ("verification", "actions", 0, "after", "track:8"), [[1, 1]]),
        (0, ("manual_suggestions", 0, "status"), "unavailable"),
        (0, ("manual_suggestions", 0, "move", "delta_mm"), [float("nan"), 0]),
        (0, ("manual_suggestions", 0, "move", "delta_mil"), [1, 1]),
        (0, ("manual_suggestions", 0, "move", "target_mm"), [[1, 1], [2, 2]]),
        (0, ("verification", "remaining_violations", 0, "measured_mm"), float("inf")),
        (0, ("verification", "remaining_violations", 1, "measured_mm"), 0.1),
    ],
)
def test_inconsistent_evidence_is_rejected(documents, index, path, value):
    node = documents[index]
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError):
        parse_evidence(*documents)


@pytest.mark.parametrize(
    "index,key",
    [(0, "verification"), (0, "manual_suggestions"), (1, "original_sha256"), (2, "writeback"), (3, "violations_after")],
)
def test_missing_fields_fail_closed(documents, index, key):
    del documents[index][key]
    with pytest.raises(ValueError):
        parse_evidence(*documents)


def test_independently_rounded_mm_and_mil_advice_is_valid(documents):
    # A micrometre difference is valid: each unit has its own safe rounding.
    documents[0]["manual_suggestions"][1]["move"]["delta_mil"][0] += 0.00003
    assert parse_evidence(*documents).moves[1].delta == (-1.27, 0)
