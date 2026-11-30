from dataclasses import dataclass

from desk_common import DeskError


@dataclass(frozen=True)
class PrintJob:
    job_id: str
    release_id: str


class JobStore:
    def __init__(self, releases, sheets):
        self.releases = releases
        self.sheets = sheets

    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS print_jobs (
                job_id TEXT PRIMARY KEY,
                release_id TEXT NOT NULL REFERENCES releases(release_id)
            )
        ''')
        self.sheets.initialize(connection)

    def load(self, connection, job_id, release_id, sheet_ids):
        if self.find(connection, job_id) is not None:
            raise DeskError('job_exists')
        if self.releases.find(connection, release_id) is None:
            raise DeskError('unknown_release', 404)
        job = PrintJob(job_id, release_id)
        connection.execute(
            'INSERT INTO print_jobs (job_id, release_id) VALUES (?, ?)', (job_id, release_id)
        )
        self.sheets.register_batch(connection, job, sheet_ids)
        return job

    def find(self, connection, job_id):
        row = connection.execute(
            'SELECT job_id, release_id FROM print_jobs WHERE job_id = ?', (job_id,)
        ).fetchone()
        return PrintJob(**dict(row)) if row else None
