from dataclasses import asdict, dataclass

from desk_common import PIECES
from proof.geometry import CutLine


@dataclass(frozen=True)
class PieceEvidence:
    occurrence_id: str
    job_id: str
    kind: str
    position: str
    sequence: int
    sheet_id: str
    action_id: str

    @classmethod
    def from_occurrence(cls, occurrence):
        return cls(**asdict(occurrence))


@dataclass(frozen=True)
class OutletOutcome:
    state: str
    evidence: PieceEvidence | None


@dataclass(frozen=True)
class CutStatus:
    action_id: str
    job_id: str
    sheet_id: str
    slot: str
    cut: CutLine
    state: str
    pieces: dict[str, OutletOutcome]


def read_cut_status(connection, journal, action_id, retirements=None):
    action = journal.read_action(connection, action_id)
    if action is None:
        return None
    evidence = {
        row.kind: PieceEvidence.from_occurrence(row)
        for row in journal.read_occurrences(connection, sheet_id=action.sheet_id)
    }
    retirement = None
    if retirements is not None:
        retirement = retirements.for_action(connection, action_id)
    pieces = {}
    for kind in PIECES:
        piece = evidence.get(kind)
        if piece is not None:
            pieces[kind] = OutletOutcome('ejected', piece)
        elif kind == 'card' and retirement is not None:
            pieces[kind] = OutletOutcome('retired', None)
        else:
            pieces[kind] = OutletOutcome('pending', None)
    return CutStatus(
        action.action_id, action.job_id, action.sheet_id, action.slot,
        CutLine(action.axis, action.position), 'split' if action.cut_done else 'prepared', pieces,
    )


def resolve_output(connection, journal, occurrence_id):
    occurrences = journal.read_occurrences(connection, occurrence_id=occurrence_id)
    return PieceEvidence.from_occurrence(occurrences[0]) if occurrences else None
