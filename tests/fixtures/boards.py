from dfm_agent.models import Board, Track, Via


def width_board():
    return Board(tracks=[Track(0.126, 1, "A", [(0, 0), (1, 0)]), Track(0.127, 1, "B", [(0, 1), (1, 1)])])


def ring_board():
    return Board(vias=[Via(0.30, 0.48, "A", (2, 3))])


def clearance_board():
    return Board(
        tracks=[
            Track(0.2, 1, "A", [(0, 0), (2, 0)]),
            Track(0.2, 1, "B", [(0, 0.25), (2, 0.25)]),
            Track(0.2, 1, "A", [(0, 2), (2, 2)]),
        ]
    )
