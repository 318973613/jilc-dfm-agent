from dfm_agent.agent.client import TOOLS, OpenAIClient
from dfm_agent.agent.runner import run
from dfm_agent.models import Board, Pad, Via


def test_offline_drill_edge_report_marks_vias_and_holes_manual(tmp_path):
    board = Board(
        board_outline=[[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
        vias=[Via(0.2, 0.6, "", (0.35, 5))],
        pads=[Pad("", 12, (0.35, 6), hole=0.2)],
    )

    _, report = run(board, "检查钻孔", "drill_board.json", OpenAIClient(api_key=""), tmp_path)

    assert report.count("**规则中文名：钻孔/过孔孔壁至板边间距**") == 2
    assert "过孔" in report and "通孔焊盘" in report
    assert report.count("建议人工移动孔位") == 2
    assert report.count("安全闸门：人工处理") == 2
    assert "制造影响：" in report and "制造良率" in report
    assert "不自动移动孔位或修改板框" in report
    assert "status=offline" in report


def test_check_tool_description_lists_drill_edge_rule():
    check_tool = next(tool for tool in TOOLS if tool["function"]["name"] == "check")
    assert "钻孔/过孔孔壁至板边间距" in check_tool["function"]["description"]
