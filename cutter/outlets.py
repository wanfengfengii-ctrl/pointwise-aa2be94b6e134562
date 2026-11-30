from dataclasses import dataclass

from desk_common import DeskError, piece_kind


@dataclass(frozen=True)
class OutletPosition:
    kind: str
    tray: str
    sequence: int


class OutletController:
    def __init__(self, journal, retirements=None):
        self.journal = journal
        self.retirements = retirements

    def eject(self, connection, action, kind):
        piece_kind(kind)
        if not action.cut_done:
            raise DeskError('cut_not_committed')
        if kind == 'card' and self.retirements is not None \
                and self.retirements.for_action(connection, action.action_id) is not None:
            raise DeskError('card_outlet_retired')
        if action.opened(kind):
            for event in self.journal.read_occurrences(connection, sheet_id=action.sheet_id):
                if event.kind == kind:
                    return event
            raise DeskError('output_not_confirmed')

        outlet = OutletPosition(kind, f'{kind}-tray', self.journal.next_sequence(connection, kind))
        return self.journal.commit_output(connection, action, outlet.kind, outlet.tray, outlet.sequence)
