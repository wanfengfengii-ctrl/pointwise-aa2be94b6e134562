from dataclasses import dataclass

from desk_common import DeskError, piece_kind


@dataclass(frozen=True)
class OutletPosition:
    kind: str
    tray: str
    sequence: int


class OutletController:
    def __init__(self, journal):
        self.journal = journal

    def eject(self, connection, action, kind):
        piece_kind(kind)
        if not action.cut_done:
            raise DeskError('cut_not_committed')
        if action.opened(kind):
            for event in self.journal.read_occurrences(connection, sheet_id=action.sheet_id):
                if event.kind == kind:
                    return event
            raise DeskError('output_not_confirmed')

        outlet = OutletPosition(kind, f'{kind}-tray', self.journal.next_sequence(connection, kind))
        return self.journal.commit_output(connection, action, outlet.kind, outlet.tray, outlet.sequence)
