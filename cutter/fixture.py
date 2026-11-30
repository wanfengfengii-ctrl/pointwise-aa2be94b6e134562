from cutter.journal import ClampRecord
from cutter.outlets import OutletController
from desk_common import DeskError
from proof.geometry import CutLine


class PaperFixture:
    def __init__(self, journal):
        self.journal = journal
        self.outlets = OutletController(journal)

    def clamp(self, connection, registration, slot, actual_cut):
        clamp = ClampRecord(registration.sheet_id, slot, actual_cut.axis, actual_cut.position)
        return self.journal.save_clamp(connection, clamp)

    def verify_clamp(self, connection, registration, frozen_cut):
        clamp = self.journal.read_clamp(connection, registration.sheet_id)
        if clamp is None:
            raise DeskError('sheet_not_clamped')
        if CutLine(clamp.axis, clamp.position) != frozen_cut:
            raise DeskError('clamp_line_mismatch')
        return clamp

    def split(self, connection, action):
        clamp = self.journal.read_clamp(connection, action.sheet_id)
        if clamp != ClampRecord(action.sheet_id, action.slot, action.axis, action.position):
            raise DeskError('clamp_changed')
        self.journal.commit_cut(connection, action)

    def advance(self, connection, action_id, kind):
        action = self.journal.read_action(connection, action_id)
        if action is None:
            raise DeskError('unknown_cut', 404)
        return self.outlets.eject(connection, action, kind)
