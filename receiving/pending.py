from dataclasses import dataclass

from cutter.outcomes import PieceEvidence


@dataclass(frozen=True)
class PendingPiece:
    kind: str
    state: str
    evidence: PieceEvidence | None


def list_pending_pieces(received, cut_status):
    pending = []
    for kind in received.missing:
        outlet = cut_status.pieces[kind] if cut_status is not None else None
        if outlet is not None and outlet.state == 'retired':
            pending.append(PendingPiece(kind, 'retired', None))
            continue
        evidence = outlet.evidence if outlet is not None else None
        state = 'awaiting_intake' if evidence is not None else 'awaiting_output'
        pending.append(PendingPiece(kind, state, evidence))
    return tuple(pending)
