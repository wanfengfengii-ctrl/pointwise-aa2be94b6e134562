from dataclasses import dataclass


@dataclass(frozen=True)
class Rejection:
    sequence: int
    receipt_id: str
    occurrence_id: str
    sheet_id: str
    kind: str
    reason: str


def record_rejection(connection, ledger, request, reason):
    sequence = ledger.save_rejection(
        connection, request.receipt_id, request.occurrence_id, request.sheet_id, request.kind, reason
    )
    return Rejection(sequence, request.receipt_id, request.occurrence_id, request.sheet_id, request.kind, reason)


def list_rejections(connection, ledger):
    return tuple(Rejection(**row) for row in ledger.read_rejections(connection))
