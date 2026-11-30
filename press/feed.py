from dataclasses import dataclass

from desk_common import DeskError
from proof.geometry import CutLine


@dataclass(frozen=True)
class FeedPlan:
    job_id: str
    release_id: str
    cut: CutLine
    sheets: tuple[str, ...]


def plan_feed(connection, jobs, job_id):
    job = jobs.find(connection, job_id)
    if job is None:
        raise DeskError('unknown_job', 404)
    release = jobs.releases.find(connection, job.release_id)
    registrations = jobs.sheets.for_job(connection, job_id)
    return FeedPlan(job_id, job.release_id, release.cut, tuple(item.sheet_id for item in registrations))


def check_feed(connection, jobs, job_id, sheet_id):
    registration = jobs.sheets.find(connection, sheet_id)
    if registration is None:
        raise DeskError('unknown_sheet', 404)
    if registration.job_id != job_id:
        raise DeskError('sheet_belongs_to_another_job')
    release = jobs.releases.find(connection, registration.release_id)
    return registration, release.cut
