from dataclasses import dataclass

from desk_common import PIECES
from receiving.ledger import ReceivedPiece


@dataclass(frozen=True)
class ReceivedSet:
    sheet_id: str
    pieces: dict[str, ReceivedPiece]
    missing: tuple[str, ...]
    state: str


def compute_set_state(sheet_id, receipts):
    pieces = {piece.kind: piece for piece in receipts if piece.sheet_id == sheet_id}
    missing = tuple(kind for kind in PIECES if kind not in pieces)
    return ReceivedSet(sheet_id, pieces, missing, 'waiting' if missing else 'ready')


def read_received_set(connection, ledger, sheet_id):
    return compute_set_state(sheet_id, ledger.pieces_for_sheet(connection, sheet_id))
