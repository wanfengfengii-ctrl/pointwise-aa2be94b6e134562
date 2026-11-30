from dataclasses import dataclass

from desk_common import PIECES


@dataclass(frozen=True)
class ProofError:
    piece: str
    code: str


def validate_proof(draft, layout):
    errors = []
    for kind in PIECES:
        piece = draft.piece(kind)
        if piece is None:
            errors.append(ProofError(kind, 'missing_piece'))
            continue
        if piece.text is None:
            errors.append(ProofError(kind, 'missing_text'))
        elif not piece.text.strip():
            errors.append(ProofError(kind, 'empty_text'))

        measurement = layout.measurements.get(kind)
        if measurement is None:
            errors.append(ProofError(kind, 'missing_rectangle'))
        elif measurement.area_mm2 == 0:
            errors.append(ProofError(kind, 'empty_rectangle'))
        elif not measurement.within_paper:
            errors.append(ProofError(kind, 'outside_paper'))
        elif (kind == 'art' and measurement.farthest_side > 0
              or kind == 'card' and measurement.nearest_side < 0):
            errors.append(ProofError(kind, 'crosses_cut_line'))
    return tuple(errors)
