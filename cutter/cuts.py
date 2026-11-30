from dataclasses import dataclass

from cutter.journal import CutAction
from cutter.outcomes import read_cut_status
from desk_common import DeskError
from press.feed import check_feed


@dataclass(frozen=True)
class CutRequest:
    action_id: str
    job_id: str
    sheet_id: str


class CutService:
    def __init__(self, jobs, fixture, journal):
        self.jobs = jobs
        self.fixture = fixture
        self.journal = journal

    def request_cut(self, connection, request):
        action = self.journal.read_action(connection, request.action_id)
        if action is not None:
            if (action.job_id, action.sheet_id) != (request.job_id, request.sheet_id):
                raise DeskError('cut_id_conflict')
            return read_cut_status(connection, self.journal, request.action_id, self.fixture.retirements)

        sheet, cut = check_feed(connection, self.jobs, request.job_id, request.sheet_id)
        if self.journal.read_sheet_action(connection, sheet.sheet_id) is not None:
            raise DeskError('sheet_already_cut')
        clamp = self.fixture.verify_clamp(connection, sheet, cut)
        action = CutAction(request.action_id, sheet.job_id, sheet.sheet_id, clamp.slot, cut.axis, cut.position)
        self.journal.record_action(connection, action)
        self.fixture.split(connection, action)
        return read_cut_status(connection, self.journal, action.action_id)
