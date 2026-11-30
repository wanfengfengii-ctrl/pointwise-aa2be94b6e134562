from dataclasses import dataclass

from desk_common import PIECES
from proof.geometry import CutLine, MillimetreRect, PaperBounds, is_within_paper, signed_side


@dataclass(frozen=True)
class PieceMeasurement:
    rect: MillimetreRect
    area_mm2: int
    within_paper: bool
    nearest_side: int
    farthest_side: int


@dataclass(frozen=True)
class ProofLayout:
    paper: PaperBounds
    cut: CutLine
    measurements: dict[str, PieceMeasurement]


def calculate_layout(draft):
    paper = PaperBounds(draft.width, draft.height)
    cut = CutLine(draft.axis, draft.position)
    measurements = {}
    for kind in PIECES:
        piece = draft.piece(kind)
        if piece is None or piece.rect is None:
            continue
        rect = MillimetreRect(*piece.rect)
        sides = [signed_side(cut, x, y) for x, y in rect.corners()]
        measurements[kind] = PieceMeasurement(
            rect, rect.area, is_within_paper(rect, paper), min(sides), max(sides)
        )
    return ProofLayout(paper, cut, measurements)
