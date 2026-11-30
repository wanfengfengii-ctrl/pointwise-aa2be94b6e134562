from dataclasses import asdict, dataclass

from desk_common import DeskError
from receiving.ledger import ReceivedPiece
from receiving.rejections import Rejection, record_rejection
from receiving.sets import read_received_set


@dataclass(frozen=True)
class IntakeRequest:
    receipt_id: str
    occurrence_id: str
    sheet_id: str
    kind: str

    def matches(self, piece):
        return (self.occurrence_id, self.sheet_id, self.kind) == (piece.occurrence_id, piece.sheet_id, piece.kind)


@dataclass(frozen=True)
class IntakeResult:
    receipt_id: str
    state: str
    receipt: ReceivedPiece | None
    rejection: Rejection | None = None


def _result(connection, ledger, receipt_id, piece):
    received = read_received_set(connection, ledger, piece.sheet_id)
    return IntakeResult(receipt_id, received.state, piece)


def _rejected(connection, ledger, request, reason):
    rejection = record_rejection(connection, ledger, request, reason)
    return IntakeResult(request.receipt_id, 'rejected', None, rejection)


def accept_piece(connection, ledger, request, lookup_output):
    recorded = ledger.read_request(connection, request.receipt_id)
    if recorded is not None:
        if not request.matches(recorded):
            return _rejected(connection, ledger, request, 'receipt_id_conflict')
        return _result(connection, ledger, request.receipt_id, recorded)

    evidence = lookup_output(request.occurrence_id)
    if evidence is None:
        return _rejected(connection, ledger, request, 'unknown_occurrence')
    if evidence.kind != request.kind:
        return _rejected(connection, ledger, request, 'wrong_piece_kind')
    if evidence.sheet_id != request.sheet_id:
        return _rejected(connection, ledger, request, 'wrong_sheet_origin')

    piece = ledger.save_receipt(connection, ReceivedPiece(request.receipt_id, **asdict(evidence)))
    return _result(connection, ledger, request.receipt_id, piece)


def read_intake(connection, ledger, receipt_id):
    piece = ledger.read_request(connection, receipt_id)
    if piece is None:
        raise DeskError('unknown_receipt', 404)
    return _result(connection, ledger, receipt_id, piece)
