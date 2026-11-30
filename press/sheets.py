from dataclasses import dataclass

from desk_common import DeskError


@dataclass(frozen=True)
class SheetRegistration:
    sheet_id: str
    job_id: str
    release_id: str
    feed_index: int


class SheetRegistry:
    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS sheets (
                sheet_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES print_jobs(job_id),
                feed_index INTEGER NOT NULL CHECK (feed_index >= 1),
                UNIQUE (job_id, feed_index)
            )
        ''')

    def register_batch(self, connection, job, sheet_ids):
        if not sheet_ids:
            raise DeskError('empty_job', 422)
        if len(set(sheet_ids)) != len(sheet_ids):
            raise DeskError('duplicate_sheet_in_job')
        for sheet_id in sheet_ids:
            if self.find(connection, sheet_id) is not None:
                raise DeskError('sheet_already_registered', details={'sheet_id': sheet_id})
        connection.executemany(
            'INSERT INTO sheets (sheet_id, job_id, feed_index) VALUES (?, ?, ?)',
            ((sheet_id, job.job_id, index) for index, sheet_id in enumerate(sheet_ids, 1)),
        )

    def find(self, connection, sheet_id):
        row = connection.execute('''
            SELECT s.sheet_id, s.job_id, j.release_id, s.feed_index
            FROM sheets AS s JOIN print_jobs AS j USING (job_id)
            WHERE s.sheet_id = ?
        ''', (sheet_id,)).fetchone()
        return SheetRegistration(**dict(row)) if row else None

    def for_job(self, connection, job_id):
        rows = connection.execute('''
            SELECT s.sheet_id, s.job_id, j.release_id, s.feed_index
            FROM sheets AS s JOIN print_jobs AS j USING (job_id)
            WHERE s.job_id = ? ORDER BY s.feed_index
        ''', (job_id,))
        return tuple(SheetRegistration(**dict(row)) for row in rows)
