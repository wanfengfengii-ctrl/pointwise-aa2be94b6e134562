from dataclasses import dataclass

from cutter.outcomes import read_cut_status
from desk_common import PIECES


@dataclass(frozen=True)
class SheetProgress:
    sheet_id: str
    feed_index: int
    state: str
    ejected: tuple[str, ...]


@dataclass(frozen=True)
class JobProgress:
    registered: int
    waiting: int
    in_cut: int
    complete: int
    outlet_counts: dict[str, int]
    sheets: tuple[SheetProgress, ...]


def summarize_job_progress(connection, registry, journal, job_id):
    progress = []
    outlet_counts = dict.fromkeys(PIECES, 0)
    counts = dict.fromkeys(('registered', 'in_cut', 'complete'), 0)
    for sheet in registry.for_job(connection, job_id):
        action = journal.read_sheet_action(connection, sheet.sheet_id)
        if action is None:
            ejected = ()
            state = 'registered'
        else:
            status = read_cut_status(connection, journal, action.action_id)
            ejected = tuple(kind for kind in PIECES if status.pieces[kind].evidence is not None)
            state = 'complete' if len(ejected) == len(PIECES) else 'in_cut'
            for kind in ejected:
                outlet_counts[kind] += 1
        counts[state] += 1
        progress.append(SheetProgress(sheet.sheet_id, sheet.feed_index, state, ejected))
    return JobProgress(
        len(progress), counts['registered'], counts['in_cut'], counts['complete'],
        outlet_counts, tuple(progress),
    )
