import json

from dfm_agent.parser import parse_all


def _record(kind, ident, body, ticket=1):
    return json.dumps({"type": kind, "ticket": ticket, "id": ident}) + "||" + json.dumps(body) + "|"


def test_realistic_epcb2_container_is_decoded(tmp_path):
    root = tmp_path / "demo.eprj3"
    (root / "pcb").mkdir(parents=True)
    pcb_uuid = "0123456789abcdef"
    (root / "demo.eprj3").write_text(
        json.dumps(
            {
                "format": "folder",
                "profile": {"pcbs": {pcb_uuid: {"uuid": pcb_uuid, "title": "主板"}}},
            }
        ),
        encoding="utf-8",
    )
    (root / "pcb" / "主板.epcb2").write_text(
        "\n".join(
            [
                _record("DOCHEAD", "ignored", {"docType": "PCB", "uuid": pcb_uuid}),
                _record("META", "META", {"title": "container-title"}, 2),
                _record(
                    "POLY",
                    "outline",
                    {"layerId": 11, "width": 10, "path": ["R", 0, 500, 1000, 500, 0, 0]},
                    3,
                ),
                _record(
                    "LINE",
                    "track",
                    {
                        "netName": "N1",
                        "layerId": 1,
                        "startX": 100,
                        "startY": 100,
                        "endX": 300,
                        "endY": 100,
                        "width": 10,
                    },
                    4,
                ),
            ]
        ),
        encoding="utf-8",
    )

    boards = parse_all(root)

    assert len(boards) == 1
    assert boards[0].pcb_name == "主板"
    assert len(boards[0].tracks) == 1
    assert boards[0].tracks[0].net == "N1"
    assert len(boards[0].board_outline) == 1
    assert max(x for x, _ in boards[0].board_outline[0]) == 25.4
    assert parse_all(root / "demo.eprj3")[0].pcb_name == "主板"
    assert parse_all(root / "pcb" / "主板.epcb2")[0].pcb_id == pcb_uuid
