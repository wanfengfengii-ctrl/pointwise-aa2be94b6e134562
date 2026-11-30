from cutter.journal import ClampRecord
from cutter.outlets import OutletController
from cutter.retirements import RetirementRecord
from desk_common import DeskError
from proof.geometry import CutLine


class PaperFixture:
    def __init__(self, journal, retirements):
        self.journal = journal
        self.retirements = retirements
        self.outlets = OutletController(journal, retirements)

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

    def retire_card(self, connection, request_id, action_id):
        action = self.journal.read_action(connection, action_id)
        if action is None:
            raise DeskError('unknown_cut', 404)
        if not action.cut_done:
            raise DeskError('cut_not_committed')
        existing = self.retirements.for_action(connection, action_id)
        if existing is not None:
            if existing.retirement_id != request_id:
                raise DeskError('card_already_retired')
            return existing
        if action.card_opened:
            raise DeskError('card_outlet_already_ejected')
        record = RetirementRecord(request_id, action.action_id, action.sheet_id, action.job_id)
        return self.retirements.save(connection, record)
