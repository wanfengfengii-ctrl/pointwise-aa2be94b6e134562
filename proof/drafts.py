from dataclasses import dataclass, replace

from desk_common import DeskError, PIECES, fields, integer_mm, piece_kind


@dataclass(frozen=True)
class DraftPiece:
    text: str | None
    rect: tuple[int, int, int, int] | None


@dataclass(frozen=True)
class Draft:
    width: int
    height: int
    axis: str
    position: int
    art: DraftPiece | None = None
    card: DraftPiece | None = None

    def replace_piece(self, kind, text, rect):
        piece_kind(kind)
        if text is not None and not isinstance(text, str):
            raise DeskError('invalid_text', 400, details={'piece': kind})
        if rect is not None:
            if not isinstance(rect, (list, tuple)) or len(rect) != 4:
                raise DeskError('invalid_rectangle', 400, details={'piece': kind})
            rect = tuple(integer_mm(edge, f'{kind}.rect') for edge in rect)
        return replace(self, **{kind: DraftPiece(text, rect)})

    def piece(self, kind):
        return getattr(self, piece_kind(kind))


def register_draft(data):
    data = fields(data, ('paper', 'cut'), ('pieces',))
    paper = fields(data['paper'], ('width', 'height'))
    width = integer_mm(paper['width'], 'paper.width')
    height = integer_mm(paper['height'], 'paper.height')
    if min(width, height) <= 0:
        raise DeskError('invalid_paper', 422)

    cut = fields(data['cut'], ('axis', 'position'))
    position = integer_mm(cut['position'], 'cut.position')
    axis = cut['axis']
    if axis not in ('x', 'y') or not 0 < position < (width if axis == 'x' else height):
        raise DeskError('invalid_cut_line', 422)

    draft = Draft(width, height, axis, position)
    for kind, piece in fields(data.get('pieces', {}), (), PIECES).items():
        if piece is not None:
            piece = fields(piece, (), ('text', 'rect'))
            draft = draft.replace_piece(kind, piece.get('text'), piece.get('rect'))
    return draft
